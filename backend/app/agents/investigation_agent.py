"""Agent 4 — Investigation Agent.

Queries real Supabase backend records through authorized investigation tools
and produces strictly evidence-based findings (never treats customer claims as proof).
"""

from typing import Any

from app.agents.tools import (
    tool_investigate_orders,
    tool_investigate_payments,
    tool_investigate_refunds,
    tool_investigate_system_events,
)
from app.db.supabase_client import SupabaseClient
from app.orchestrator.contracts import AgentStepResult, OrchestratorContext


class InvestigationAgent:
    """Investigates real payments, orders, deliveries, refunds, and system events."""

    agent_name = "investigation_agent"

    def run(self, db: SupabaseClient, ctx: OrchestratorContext) -> AgentStepResult:
        ticket = ctx.ticket
        understanding = ctx.understanding
        customer_id = ctx.customer_id

        payments, duplicate_siblings = tool_investigate_payments(
            db, customer_id, ticket, understanding
        )
        orders, deliveries = tool_investigate_orders(
            db, customer_id, ticket, understanding, payments
        )
        refunds = tool_investigate_refunds(db, payments, orders)
        system_events = tool_investigate_system_events(db, payments, orders)

        refs: list[str] = []
        refs.extend(p["payment_ref"] for p in payments)
        refs.extend(o["order_number"] for o in orders)
        refs.extend(d["tracking_number"] for d in deliveries)
        refs.extend(r["refund_ref"] for r in refunds)

        confirmed_issue = "insufficient_evidence"
        eligible_for_refund = False
        recovery_eligible = False
        recovery_block_reason: str | None = None
        target_payment: dict[str, Any] | None = None
        selected_addr_order: dict[str, Any] | None = None
        new_shipping_address: str | None = None
        recommended_refund_amount: float | None = None
        conflicts_detected = False
        evidence_sufficient = False
        summary_notes: list[str] = []

        from app.services.knowledge_assistant_service import (
            is_general_knowledge_query,
            is_transactional_claim_or_dispute,
        )

        combined_claim_text = f"{ticket.get('subject', '')} {ticket.get('description', '')}"
        cls_cat = str(ctx.classification.get("category") or "")

        # 0. Non-dispute catalog / store-environment / general NLP questions (without linked record disputes)
        has_submitted_proof = bool(
            understanding.get("extracted_refund_ref")
            or understanding.get("extracted_transaction_ref")
            or understanding.get("has_customer_screenshot")
        )
        if (
            not orders
            and not has_submitted_proof
            and cls_cat == "delivery"
            and not understanding.get("has_address_change_request")
        ):
            recent_cust_orders = db.select(
                "orders",
                filters={"customer_id": f"eq.{customer_id}"},
                order="created_at.desc",
                limit=5,
            )
            for ro in recent_cust_orders:
                if ro.get("id") and ro["id"] not in {o["id"] for o in orders}:
                    orders.append(ro)
                    if ro.get("order_number"):
                        refs.append(ro["order_number"])
            for ro in orders:
                if not any(d.get("order_id") == ro["id"] for d in deliveries):
                    d_row = db.select_one("deliveries", filters={"order_id": f"eq.{ro['id']}"})
                    if d_row:
                        deliveries.append(d_row)
                        if d_row.get("tracking_number"):
                            refs.append(d_row["tracking_number"])
        if (
            cls_cat in ("product_inquiry", "general_inquiry")
            and not ticket.get("order_id")
            and not ticket.get("payment_id")
            and not has_submitted_proof
            and not understanding.get("has_address_change_request")
            and not is_transactional_claim_or_dispute(combined_claim_text, understanding)
        ):
            confirmed_issue = "knowledge_inquiry_verified"
            evidence_sufficient = True
            summary_notes.append(
                "Verified customer message is a general product/environment inquiry with no conflicting financial dispute."
            )

        # 0b. Delivery Address Mistake / Update Request (change shipping address instead of refunding)
        elif understanding.get("has_address_change_request") and not any(
            w in combined_claim_text.lower()
            for w in ("refund", "charged twice", "paid twice", "deducted", "double charge")
        ):
            candidate_orders = list(orders)
            if not candidate_orders:
                candidate_orders = db.select(
                    "orders",
                    filters={"customer_id": f"eq.{customer_id}"},
                    order="created_at.desc",
                    limit=10,
                )
            pre_dispatch_orders = [
                o
                for o in candidate_orders
                if o.get("status") in ("pending", "created", "confirmed", "packed")
            ]
            target_order = (
                candidate_orders[0]
                if (ticket.get("order_id") or understanding.get("extracted_order_number")) and candidate_orders
                else (pre_dispatch_orders[0] if pre_dispatch_orders else None)
            )
            if not target_order and candidate_orders:
                in_flight = [
                    o for o in candidate_orders if o.get("status") in ("shipped", "out_for_delivery")
                ]
                if in_flight:
                    target_order = in_flight[0]
            if target_order and target_order["id"] not in {o["id"] for o in orders}:
                orders.append(target_order)
                refs.append(target_order["order_number"])

            selected_addr_order = target_order
            new_shipping_address = understanding.get("extracted_new_address")
            new_addr = new_shipping_address
            evidence_sufficient = True
            eligible_for_refund = False

            if target_order:
                ord_status = str(target_order.get("status") or "").lower()
                if ord_status in ("pending", "created", "confirmed", "packed"):
                    if new_addr:
                        confirmed_issue = "delivery_address_update_eligible"
                        summary_notes.append(
                            f"Pre-dispatch order {target_order['order_number']} is eligible for direct shipping_address update to '{new_addr}'."
                        )
                    else:
                        confirmed_issue = "delivery_address_needs_details"
                        summary_notes.append(
                            f"Pre-dispatch order {target_order['order_number']} can update its delivery address once customer provides the new address."
                        )
                elif ord_status in ("shipped", "out_for_delivery", "delayed"):
                    confirmed_issue = "delivery_address_already_dispatched"
                    summary_notes.append(
                        f"Order {target_order['order_number']} is already {ord_status}; rerouting needs delivery team handling instead of refund."
                    )
                else:
                    confirmed_issue = "delivery_address_already_delivered"
                    summary_notes.append(
                        f"Order {target_order['order_number']} has status={ord_status}; cannot modify past shipment address."
                    )
            else:
                confirmed_issue = "delivery_address_needs_details"
                summary_notes.append(
                    "Delivery address change requested without a matching pre-dispatch order; requesting order number and new address."
                )

        # 1. Check Duplicate Payment evidence (2+ succeeded payments for one checkout_ref)
        elif len(duplicate_siblings) >= 2:
            # Prefer refunding the unlinked duplicate payment, or the latest duplicate
            unlinked = [p for p in duplicate_siblings if not p.get("order_id")]
            target_payment = unlinked[0] if unlinked else duplicate_siblings[-1]
            existing_dup_refund = next(
                (r for r in refunds if r["payment_id"] == target_payment["id"]),
                None,
            )
            confirmed_issue = "duplicate_payment_verified"
            evidence_sufficient = True
            if existing_dup_refund:
                summary_notes.append(
                    f"Duplicate payment {target_payment['payment_ref']} already has refund {existing_dup_refund['refund_ref']} ({existing_dup_refund['status']})."
                )
            else:
                eligible_for_refund = True
                recommended_refund_amount = float(target_payment["amount"])
                summary_notes.append(
                    f"Verified duplicate succeeded payment {target_payment['payment_ref']} (INR {recommended_refund_amount:.2f}) sharing checkout_ref {target_payment['checkout_ref']}."
                )

        # 2. Check Payment Succeeded but Order Missing
        elif payments:
            orphan = next(
                (
                    p
                    for p in payments
                    if p.get("status") == "succeeded" and not p.get("order_id")
                ),
                None,
            )
            if orphan and not any(
                o.get("checkout_ref") == orphan.get("checkout_ref") for o in orders
            ):
                target_payment = orphan
                existing_refund = next(
                    (r for r in refunds if r["payment_id"] == orphan["id"]),
                    None,
                )
                matching_fail_evt = next(
                    (
                        e
                        for e in system_events
                        if e.get("payment_id") == orphan["id"]
                        and e.get("event_type") == "order_creation_failed"
                    ),
                    None,
                )
                if existing_refund:
                    confirmed_issue = "existing_refund_found"
                    evidence_sufficient = True
                    summary_notes.append(
                        f"Payment {orphan['payment_ref']} has existing refund {existing_refund['refund_ref']} with status={existing_refund['status']}."
                    )
                else:
                    from app.services.reconciliation_service import (
                        _extract_checkout_snapshot,
                        verify_recovery_eligibility,
                    )

                    confirmed_issue = "payment_captured_order_missing"
                    evidence_sufficient = True
                    eligible_for_refund = True
                    recommended_refund_amount = float(orphan["amount"])
                    rec_rows = []
                    try:
                        rec_rows = db.select(
                            "payment_reconciliation_cases",
                            filters={"payment_id": f"eq.{orphan['id']}"},
                            limit=1,
                        )
                    except Exception:
                        rec_rows = []
                    snap = _extract_checkout_snapshot(
                        system_events,
                        existing_case=rec_rows[0] if rec_rows else None,
                    )
                    if snap:
                        recovery_eligible, _, _, recovery_block_reason = verify_recovery_eligibility(
                            db, orphan, snapshot=snap, events=system_events
                        )
                    summary_notes.append(
                        f"Verified succeeded payment {orphan['payment_ref']} (INR {recommended_refund_amount:.2f}) has no linked order."
                    )
                    if recovery_eligible:
                        summary_notes.append(
                            "Checkout snapshot, stock, and pricing verified — eligible for idempotent order recovery."
                        )
                    elif recovery_block_reason:
                        summary_notes.append(
                            f"Direct auto-recovery blocked ({recovery_block_reason}); routing to policy refund fallback."
                        )
                    if matching_fail_evt:
                        summary_notes.append(
                            f"Corroborated by system event '{matching_fail_evt['event_type']}'."
                        )

            # 3. Check existing refund on linked payment/order (only when user asked about payment/refund or linked a record)
            elif refunds and (
                ticket.get("payment_id")
                or ticket.get("order_id")
                or understanding.get("extracted_refund_ref")
                or understanding.get("extracted_payment_ref")
                or understanding.get("extracted_checkout_ref")
                or cls_cat in ("refund", "payment", "order_creation", "duplicate_payment")
                or any(
                    w in combined_claim_text.lower()
                    for w in ("refund", "paid", "payment", "deduct", "debit", "charg", "missing")
                )
            ):
                latest_refund = refunds[0]
                confirmed_issue = "existing_refund_found"
                evidence_sufficient = True
                target_payment = payments[0]
                summary_notes.append(
                    f"Verified existing refund {latest_refund['refund_ref']} for INR {float(latest_refund['amount']):.2f} with status={latest_refund['status']}."
                )

            # 4. Check delivery delay
            elif deliveries and any(
                d.get("status") == "delayed" for d in deliveries
            ):
                delayed_del = next(d for d in deliveries if d.get("status") == "delayed")
                confirmed_issue = "delivery_delay_verified"
                evidence_sufficient = True
                target_payment = payments[0]
                summary_notes.append(
                    f"Verified shipment {delayed_del['tracking_number']} is delayed at {delayed_del.get('current_hub')}: {delayed_del.get('delay_reason') or 'transit delay'}."
                )

            # 5. Normal delivered/active order — check if claim conflicts with DB reality
            elif orders:
                linked_order = orders[0]
                extracted_amt = understanding.get("extracted_amount")
                if (
                    extracted_amt is not None
                    and abs(float(linked_order["total_amount"]) - float(extracted_amt)) > 0.01
                ):
                    conflicts_detected = True
                    confirmed_issue = "conflicting_amount_claim"
                    summary_notes.append(
                        f"Claimed amount INR {extracted_amt} conflicts with order total INR {linked_order['total_amount']}."
                    )
                else:
                    confirmed_issue = "order_verified_no_missing_order"
                    evidence_sufficient = True
                    target_payment = payments[0]
                    summary_notes.append(
                        f"Order {linked_order['order_number']} exists with status={linked_order['status']}."
                    )
            elif all(p.get("status") in ("initiated", "pending") for p in payments):
                confirmed_issue = "payment_pending_unconfirmed"
                evidence_sufficient = False
                target_payment = payments[0]
                summary_notes.append(
                    f"Payment {payments[0]['payment_ref']} is still '{payments[0].get('status')}' and not confirmed; cannot recover order or refund yet."
                )
            elif all(p.get("status") == "failed" for p in payments):
                confirmed_issue = "payment_failed_not_captured"
                evidence_sufficient = False
                target_payment = payments[0]
                summary_notes.append(
                    f"Payment {payments[0]['payment_ref']} failed and was never captured; no refund is eligible."
                )
        elif orders and deliveries and any(d.get("status") == "delayed" for d in deliveries):
            delayed_del = next(d for d in deliveries if d.get("status") == "delayed")
            confirmed_issue = "delivery_delay_verified"
            evidence_sufficient = True
            summary_notes.append(
                f"Verified shipment {delayed_del['tracking_number']} is delayed: {delayed_del.get('delay_reason') or 'transit delay'}."
            )
        elif orders and cls_cat == "delivery" and not has_submitted_proof:
            linked_order = orders[0]
            confirmed_issue = "order_verified_no_missing_order"
            evidence_sufficient = True
            summary_notes.append(
                f"Order {linked_order['order_number']} exists with status={linked_order.get('status')}."
            )
        else:
            if (
                not has_submitted_proof
                and not conflicts_detected
                and not ctx.classification.get("needs_low_confidence_review")
                and ctx.classification.get("issue_type") != "general_support"
                and is_general_knowledge_query(
                    combined_claim_text,
                    understanding,
                    {"confirmed_issue": confirmed_issue, "conflicts_detected": conflicts_detected},
                )
            ):
                confirmed_issue = "knowledge_inquiry_verified"
                evidence_sufficient = True
                summary_notes.append(
                    "No conflicting payment/order claim detected; handling as customer-safe knowledge inquiry."
                )
            else:
                if has_submitted_proof:
                    notes_parts: list[str] = []
                    if understanding.get("extracted_transaction_ref"):
                        notes_parts.append(
                            f"transaction ref {understanding['extracted_transaction_ref']}"
                        )
                    if understanding.get("has_customer_screenshot"):
                        notes_parts.append("uploaded screenshot proof")
                    summary_notes.append(
                        f"Customer submitted {' and '.join(notes_parts)}, which could not be matched to a verified internal payment/order record; flagging for human review."
                    )
                else:
                    summary_notes.append(
                        "No matching payment or order record found in backend for this customer claim."
                    )

        findings_payload: dict[str, Any] = {
            "confirmed_issue": confirmed_issue,
            "evidence_sufficient": evidence_sufficient,
            "conflicts_detected": conflicts_detected,
            "eligible_for_refund": eligible_for_refund,
            "recovery_eligible": recovery_eligible,
            "recovery_block_reason": recovery_block_reason,
            "recommended_refund_amount": recommended_refund_amount,
            "target_payment_id": target_payment["id"] if target_payment else None,
            "target_payment_ref": target_payment["payment_ref"] if target_payment else None,
            "target_order_id": (
                selected_addr_order["id"]
                if selected_addr_order
                else (orders[0]["id"] if orders else None)
            ),
            "target_order_number": (
                selected_addr_order["order_number"]
                if selected_addr_order
                else (orders[0]["order_number"] if orders else None)
            ),
            "target_order_status": (
                selected_addr_order.get("status")
                if selected_addr_order
                else (orders[0].get("status") if orders else None)
            ),
            "target_shipping_address": (
                selected_addr_order.get("shipping_address")
                if selected_addr_order
                else (orders[0].get("shipping_address") if orders else None)
            ),
            "new_shipping_address": new_shipping_address,
            "payments_checked": [p["payment_ref"] for p in payments],
            "orders_checked": [o["order_number"] for o in orders],
            "deliveries_checked": [
                {
                    "tracking_number": d["tracking_number"],
                    "status": d.get("status") or d.get("delivery_status"),
                    "current_hub": d.get("current_hub"),
                    "delay_reason": d.get("delay_reason"),
                }
                for d in deliveries
            ],
            "refunds_checked": [
                {
                    "id": r["id"],
                    "refund_ref": r["refund_ref"],
                    "status": r["status"],
                    "amount": r["amount"],
                    "validation_status": r.get("validation_status"),
                }
                for r in refunds
            ],
            "system_events_checked": [e["event_type"] for e in system_events],
            "notes": summary_notes,
        }

        return AgentStepResult(
            agent_name=self.agent_name,
            operation="investigate_backend_records",
            input_summary=f"Query records for customer {customer_id}",
            tool_invoked="tool_investigate_payments + tool_investigate_orders + tool_investigate_refunds + tool_investigate_system_events",
            retrieved_record_refs=refs,
            evidence=findings_payload,
            findings=" ".join(summary_notes),
            decision=f"issue:{confirmed_issue}|eligible_refund:{eligible_for_refund}",
            context_updates={"investigation_findings": findings_payload},
        )

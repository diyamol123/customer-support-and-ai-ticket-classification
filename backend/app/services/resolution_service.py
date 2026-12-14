"""Backend resolution execution, strict INR 500 enforcement, idempotency, and human approval workflow."""

from datetime import datetime, timezone
import secrets
from typing import Any
import uuid

from fastapi import HTTPException, status

from app.core.security import AuthenticatedActor
from app.db.supabase_client import SupabaseClient
from app.orchestrator.contracts import OrchestratorContext
from app.orchestrator.event_logger import log_ai_event
from app.orchestrator.workflow import transition_ticket_status


def _gen_refund_ref() -> str:
    stamp = datetime.now(timezone.utc).strftime("%y%m%d%H%M%S")
    suffix = secrets.token_hex(2).upper()
    return f"ZND-REF-{stamp}-{suffix}"


def _validation_status_from_outcome(outcome: str | None) -> str:
    mapping = {
        "VERIFIED": "verified",
        "FAILED": "failed",
        "PENDING": "pending",
        "INCONCLUSIVE": "inconclusive",
    }
    return mapping.get(outcome or "", "not_validated")


def execute_automatic_mock_refund(
    db: SupabaseClient,
    *,
    payment: dict[str, Any],
    ticket_id: str,
    customer_id: str,
    amount: float,
    reason: str,
) -> tuple[dict[str, Any], bool]:
    """Execute an idempotent simulated refund for an eligible payment strictly < limit.

    Returns (refund_row, created_new). If a refund already exists for this payment's
    idempotency key, refuses to create a duplicate and returns (existing_row, False).
    """
    idem_key = f"refund:{payment['id']}"
    existing = db.select_one(
        "refunds", filters={"idempotency_key": f"eq.{idem_key}"}
    )
    if existing:
        return existing, False

    existing_by_payment = db.select(
        "refunds", filters={"payment_id": f"eq.{payment['id']}"}
    )
    if existing_by_payment:
        return existing_by_payment[0], False

    now_iso = datetime.now(timezone.utc).isoformat()
    inserted = db.insert(
        "refunds",
        {
            "refund_ref": _gen_refund_ref(),
            "payment_id": payment["id"],
            "order_id": payment.get("order_id"),
            "customer_id": customer_id,
            "ticket_id": ticket_id,
            "amount": round(float(amount), 2),
            "currency": payment.get("currency", "INR"),
            "reason": reason,
            "refund_type": "automatic_ai",
            "status": "completed",
            "validation_status": "not_validated",
            "idempotency_key": idem_key,
            "is_mock": True,
            "completed_at": now_iso,
        },
    )
    refund = inserted[0]
    db.update(
        "payments",
        filters={"id": f"eq.{payment['id']}"},
        payload={"status": "refunded"},
    )
    return refund, True


def create_human_approval_request(
    db: SupabaseClient,
    *,
    ticket_id: str,
    payment: dict[str, Any],
    customer_id: str,
    amount: float,
    reason: str,
    ai_recommendation: str,
    evidence_snapshot: dict[str, Any],
    policy_references: list[str],
) -> tuple[dict[str, Any], dict[str, Any], bool]:
    """Create a pending_approval refund and human approval queue entry (>= INR 500).

    Prevents duplicate approval requests or duplicate refund records for the same payment.
    """
    idem_key = f"refund:{payment['id']}"
    existing_refund = db.select_one(
        "refunds", filters={"idempotency_key": f"eq.{idem_key}"}
    )
    existing_approval = db.select_one(
        "human_approval_requests",
        filters={"ticket_id": f"eq.{ticket_id}", "status": "eq.pending"},
    )
    if existing_refund and existing_approval:
        return existing_refund, existing_approval, False

    if not existing_refund:
        refund_rows = db.insert(
            "refunds",
            {
                "refund_ref": _gen_refund_ref(),
                "payment_id": payment["id"],
                "order_id": payment.get("order_id"),
                "customer_id": customer_id,
                "ticket_id": ticket_id,
                "amount": round(float(amount), 2),
                "currency": payment.get("currency", "INR"),
                "reason": reason,
                "refund_type": "human_approved",
                "status": "pending_approval",
                "validation_status": "not_validated",
                "idempotency_key": idem_key,
                "is_mock": True,
            },
        )
        refund = refund_rows[0]
    else:
        refund = existing_refund

    if existing_approval:
        return refund, existing_approval, False

    approval_rows = db.insert(
        "human_approval_requests",
        {
            "ticket_id": ticket_id,
            "refund_id": refund["id"],
            "payment_id": payment["id"],
            "customer_id": customer_id,
            "requested_amount": round(float(amount), 2),
            "reason": reason,
            "ai_recommendation": ai_recommendation,
            "evidence_snapshot": evidence_snapshot,
            "policy_references": policy_references,
            "status": "pending",
        },
    )
    return refund, approval_rows[0], True


def update_refund_validation_status(
    db: SupabaseClient, refund_id: str, validation_outcome: str | None
) -> dict[str, Any] | None:
    """Persist Validation Agent's outcome onto the refunds table."""
    val_status = _validation_status_from_outcome(validation_outcome)
    updated = db.update(
        "refunds",
        filters={"id": f"eq.{refund_id}"},
        payload={"validation_status": val_status},
    )
    return updated[0] if updated else None


def process_admin_approval_decision(
    db: SupabaseClient,
    *,
    approval_id: str,
    admin: AuthenticatedActor,
    decision: str,
    admin_notes: str = "",
) -> dict[str, Any]:
    """Handle human admin approval or rejection of a >= INR 500 refund request."""
    from app.agents.validation_agent import ValidationAgent

    approval = db.select_one(
        "human_approval_requests", filters={"id": f"eq.{approval_id}"}
    )
    if not approval:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Approval request not found.",
        )
    if approval["status"] != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Approval request has already been {approval['status']}.",
        )

    ticket = db.select_one("tickets", filters={"id": f"eq.{approval['ticket_id']}"})
    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Linked ticket not found.",
        )

    refund = (
        db.select_one("refunds", filters={"id": f"eq.{approval['refund_id']}"})
        if approval.get("refund_id")
        else None
    )
    run_id = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()

    if decision == "rejected":
        updated_approval = db.update(
            "human_approval_requests",
            filters={"id": f"eq.{approval_id}"},
            payload={
                "status": "rejected",
                "reviewed_by_admin_id": admin.id,
                "admin_notes": admin_notes.strip() or "Rejected after human review.",
                "reviewed_at": now_iso,
            },
        )[0]
        if refund:
            refund = db.update(
                "refunds",
                filters={"id": f"eq.{refund['id']}"},
                payload={
                    "status": "rejected",
                    "approved_by_admin_id": admin.id,
                    "validation_status": "not_validated",
                },
            )[0]

        safe_reply = (
            f"We reviewed your refund request under ticket {ticket['ticket_number']}. "
            "After careful verification, this refund request could not be approved."
        )
        updated_ticket = transition_ticket_status(
            db,
            ticket,
            "closed",
            customer_safe_status="Your request has been reviewed and closed.",
            customer_safe_reply=safe_reply,
            append_support_message=True,
        )
        log_ai_event(
            db,
            orchestrator_run_id=run_id,
            ticket_id=ticket["id"],
            agent_name="orchestrator",
            operation="human_approval_rejected",
            findings=f"Admin {admin.email} rejected refund request {approval_id}.",
            decision="rejected",
            action_attempted="reject_high_value_refund",
            action_result="rejected",
            human_handover=True,
        )
        return {
            "decision": "rejected",
            "approval": updated_approval,
            "refund": refund,
            "ticket": updated_ticket,
            "validation_outcome": None,
        }

    # decision == "approved": execute simulated refund, then independently validate!
    if not refund:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No pending_approval refund record linked to this request.",
        )
    if refund.get("status") == "completed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Refund {refund['refund_ref']} has already been completed.",
        )

    refund = db.update(
        "refunds",
        filters={"id": f"eq.{refund['id']}"},
        payload={
            "status": "completed",
            "approved_by_admin_id": admin.id,
            "completed_at": now_iso,
        },
    )[0]
    if refund.get("payment_id"):
        db.update(
            "payments",
            filters={"id": f"eq.{refund['payment_id']}"},
            payload={"status": "refunded"},
        )

    updated_approval = db.update(
        "human_approval_requests",
        filters={"id": f"eq.{approval_id}"},
        payload={
            "status": "approved",
            "reviewed_by_admin_id": admin.id,
            "admin_notes": admin_notes.strip() or "Approved after evidence review.",
            "reviewed_at": now_iso,
        },
    )[0]

    log_ai_event(
        db,
        orchestrator_run_id=run_id,
        ticket_id=ticket["id"],
        agent_name="resolution_agent",
        operation="execute_human_approved_refund",
        input_summary=f"Admin {admin.email} approved {refund['refund_ref']}",
        retrieved_record_refs=[refund["refund_ref"]],
        action_attempted="execute_approved_mock_refund",
        action_result="completed",
        human_handover=True,
    )

    # Independent Validation Agent verification after execution
    ctx = OrchestratorContext(
        orchestrator_run_id=run_id,
        ticket=ticket,
        customer_id=ticket["customer_id"],
        investigation_findings={
            "target_payment_id": refund.get("payment_id"),
            "target_order_id": refund.get("order_id"),
        },
        resolution_result={
            "plan": "human_approval_executed",
            "target_payment_id": refund.get("payment_id"),
            "refund_amount": float(refund["amount"]),
            "executed_refund_id": refund["id"],
        },
    )
    val_step = ValidationAgent().run(db, ctx)
    log_ai_event(
        db,
        orchestrator_run_id=run_id,
        ticket_id=ticket["id"],
        agent_name="validation_agent",
        operation=val_step.operation,
        tool_invoked=val_step.tool_invoked,
        retrieved_record_refs=val_step.retrieved_record_refs,
        evidence=val_step.evidence,
        findings=val_step.findings,
        decision=val_step.decision,
        validation_outcome=val_step.validation_outcome,
    )
    refund = update_refund_validation_status(
        db, refund["id"], val_step.validation_outcome
    ) or refund

    if val_step.validation_outcome == "VERIFIED":
        amt = float(refund["amount"])
        amt_str = f"₹{int(amt)}" if amt.is_integer() else f"₹{amt:.2f}"
        safe_status = f"Your issue has been resolved. Your eligible refund of {amt_str} has been verified."
        safe_reply = (
            f"Good news! Your refund of {amt_str} (Ref: {refund['refund_ref']}, simulated) "
            "has been approved and verified for ticket "
            f"{ticket['ticket_number']}."
        )
        updated_ticket = transition_ticket_status(
            db,
            ticket,
            "resolved",
            customer_safe_status=safe_status,
            customer_safe_reply=safe_reply,
            append_support_message=True,
        )
    else:
        updated_ticket = transition_ticket_status(
            db,
            ticket,
            "escalated",
            customer_safe_status="Your refund is under additional verification.",
            customer_safe_reply=(
                f"Your request under ticket {ticket['ticket_number']} is undergoing "
                "final verification by our specialist team."
            ),
            append_support_message=True,
        )

    return {
        "decision": "approved",
        "approval": updated_approval,
        "refund": refund,
        "ticket": updated_ticket,
        "validation_outcome": val_step.validation_outcome,
    }


def _resolve_products_for_orphan_payment(
    db: SupabaseClient,
    payment: dict[str, Any],
    events: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], str]:
    """Match captured orphan payment amount / event metadata to active catalog products."""
    active_products = [
        p for p in db.select("products") if p.get("is_active", True) is not False
    ]
    by_id = {p["id"]: p for p in active_products}
    by_sku = {str(p.get("sku") or "").strip(): p for p in active_products}

    shipping_address = "Confirmed Recovery Delivery Address — Kochi, Kerala"
    matched_items: list[dict[str, Any]] = []

    for evt in events:
        payload = evt.get("payload") or {}
        if isinstance(payload, dict):
            if payload.get("shipping_address"):
                shipping_address = str(payload["shipping_address"]).strip()
            raw_items = payload.get("items")
            if isinstance(raw_items, list) and raw_items:
                temp_items: list[dict[str, Any]] = []
                for entry in raw_items:
                    if not isinstance(entry, dict):
                        continue
                    prod = None
                    if entry.get("product_id") in by_id:
                        prod = by_id[entry["product_id"]]
                    elif entry.get("sku") and str(entry["sku"]).strip() in by_sku:
                        prod = by_sku[str(entry["sku"]).strip()]
                    elif entry.get("product_sku") and str(entry["product_sku"]).strip() in by_sku:
                        prod = by_sku[str(entry["product_sku"]).strip()]
                    qty = int(entry.get("quantity") or 1)
                    if prod and qty > 0:
                        temp_items.append({"product": prod, "quantity": qty})
                if temp_items:
                    matched_items = temp_items
                    break

            sku = payload.get("product_sku")
            if not matched_items and isinstance(sku, str) and sku.strip() in by_sku:
                prod = by_sku[sku.strip()]
                amt = float(payment["amount"])
                price = float(prod["price"])
                qty = max(1, int(round(amt / price))) if price > 0 and abs(amt % price) < 0.01 else 1
                matched_items = [{"product": prod, "quantity": qty}]
                break

    if not matched_items:
        amt = float(payment["amount"])
        exact_single = next(
            (p for p in active_products if abs(float(p["price"]) - amt) < 0.01),
            None,
        )
        if exact_single:
            matched_items = [{"product": exact_single, "quantity": 1}]
        else:
            # Check clean integer quantity of a single product or 2-product bundle matching exact total
            for p in active_products:
                price = float(p["price"])
                if price > 0:
                    qty = round(amt / price)
                    if 1 <= qty <= 10 and abs(qty * price - amt) < 0.01:
                        matched_items = [{"product": p, "quantity": int(qty)}]
                        break
            if not matched_items:
                for i, p1 in enumerate(active_products):
                    for p2 in active_products[i:]:
                        if abs(float(p1["price"]) + float(p2["price"]) - amt) < 0.01:
                            if p1["id"] == p2["id"]:
                                matched_items = [{"product": p1, "quantity": 2}]
                            else:
                                matched_items = [
                                    {"product": p1, "quantity": 1},
                                    {"product": p2, "quantity": 1},
                                ]
                            break
                    if matched_items:
                        break

    if not matched_items:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Cannot automatically reconstruct line items for this payment amount; "
                "please approve the simulated refund instead."
            ),
        )

    for item in matched_items:
        stock = int(item["product"].get("stock_quantity") or 0)
        if stock < item["quantity"]:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Insufficient inventory for {item['product']['name']} "
                    f"(needed {item['quantity']}, available {stock}). Refund should be approved instead."
                ),
            )

    if shipping_address.startswith("Confirmed Recovery"):
        prior_orders = db.select(
            "orders",
            columns="id,shipping_address",
            filters={"customer_id": f"eq.{payment['customer_id']}"},
            order="created_at.desc",
            limit=1,
        )
        if prior_orders and prior_orders[0].get("shipping_address"):
            shipping_address = str(prior_orders[0]["shipping_address"])

    return matched_items, shipping_address


def recover_missing_order_for_approval(
    db: SupabaseClient,
    *,
    approval_id: str,
    admin: Any,
    admin_notes: str = "",
) -> dict[str, Any]:
    """Save-Sale Recovery: fulfill the missing order instead of refunding a captured orphan payment."""
    from datetime import datetime, timedelta, timezone
    import secrets

    approval = db.select_one(
        "human_approval_requests", filters={"id": f"eq.{approval_id}"}
    )
    if not approval:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Approval request not found."
        )
    if approval.get("status") != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Approval request is already '{approval.get('status')}'.",
        )

    refund = db.select_one("refunds", filters={"id": f"eq.{approval['refund_id']}"})
    payment = db.select_one("payments", filters={"id": f"eq.{approval['payment_id']}"})
    ticket = db.select_one("tickets", filters={"id": f"eq.{approval['ticket_id']}"})
    if not refund or not payment or not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Linked refund, payment, or ticket record missing.",
        )

    if payment.get("status") != "succeeded" or payment.get("order_id"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Payment must be succeeded and unlinked to recover a missing order.",
        )

    checkout_ref = payment.get("checkout_ref")
    if checkout_ref:
        existing_order = db.select_one(
            "orders", filters={"checkout_ref": f"eq.{checkout_ref}"}
        )
        if existing_order:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Order {existing_order['order_number']} already exists for checkout {checkout_ref}.",
            )
        sibling_payments = db.select(
            "payments", filters={"checkout_ref": f"eq.{checkout_ref}"}
        )
        succeeded_siblings = [
            p for p in sibling_payments if p.get("status") == "succeeded"
        ]
        if len(succeeded_siblings) > 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Duplicate succeeded payments detected for this checkout reference; approve the refund instead.",
            )

    events = db.select("system_events", filters={"payment_id": f"eq.{payment['id']}"})
    items, shipping_address = _resolve_products_for_orphan_payment(db, payment, events)

    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    stamp = now.strftime("%y%m%d%H%M%S")
    order_number = f"ZND-ORD-{stamp}-{secrets.token_hex(2).upper()}"
    tracking_number = f"ZND-TRK-{stamp}-{secrets.token_hex(2).upper()}"

    created_order = db.insert(
        "orders",
        {
            "order_number": order_number,
            "customer_id": payment["customer_id"],
            "checkout_ref": checkout_ref or f"CHK-REC-{stamp}-{secrets.token_hex(2).upper()}",
            "total_amount": round(float(payment["amount"]), 2),
            "status": "confirmed",
            "shipping_address": shipping_address,
            "demo_scenario": payment.get("demo_scenario") or "scenario_b",
        },
    )[0]

    created_items: list[dict[str, Any]] = []
    for item in items:
        prod = item["product"]
        qty = int(item["quantity"])
        unit_price = float(prod["price"])
        subtotal = round(unit_price * qty, 2)
        created_items.append(
            db.insert(
                "order_items",
                {
                    "order_id": created_order["id"],
                    "product_id": prod["id"],
                    "product_name": prod["name"],
                    "unit_price": unit_price,
                    "quantity": qty,
                    "subtotal": subtotal,
                },
            )[0]
        )
        new_stock = max(0, int(prod.get("stock_quantity") or 0) - qty)
        db.update(
            "products",
            filters={"id": f"eq.{prod['id']}"},
            payload={"stock_quantity": new_stock},
        )

    created_delivery = db.insert(
        "deliveries",
        {
            "order_id": created_order["id"],
            "tracking_number": tracking_number,
            "carrier": "Zendora Express",
            "status": "dispatched",
            "estimated_delivery_at": (now + timedelta(days=3)).isoformat(),
            "current_hub": "Zendora Central Hub (Priority Recovery)",
        },
    )[0]

    db.update(
        "payments",
        filters={"id": f"eq.{payment['id']}"},
        payload={"order_id": created_order["id"]},
    )

    superseded_reason = (
        f"Superseded by recovered order {created_order['order_number']} (save-sale recovery)."
    )
    updated_refund = (
        db.update(
            "refunds",
            filters={"id": f"eq.{refund['id']}"},
            payload={"status": "rejected", "reason": superseded_reason},
        )
        or [refund]
    )[0]

    recovery_note = admin_notes.strip() or f"Recovered missing order {created_order['order_number']} (Save Sale)."
    updated_approval = (
        db.update(
            "human_approval_requests",
            filters={"id": f"eq.{approval_id}"},
            payload={
                "status": "approved",
                "reviewed_by_admin_id": admin.id,
                "admin_notes": recovery_note,
                "reviewed_at": now_iso,
            },
        )
        or [approval]
    )[0]

    ai_summary = ticket.get("ai_summary") if isinstance(ticket.get("ai_summary"), dict) else {}
    run_id = (
        ai_summary.get("orchestrator_run_id")
        or ticket.get("orchestrator_run_id")
        or str(ticket["id"])
    )
    log_ai_event(
        db,
        orchestrator_run_id=run_id,
        ticket_id=ticket["id"],
        agent_name="resolution_agent",
        operation="recover_missing_order",
        input_summary=f"Save-sale recovery by {admin.email} for payment {payment['payment_ref']}",
        tool_invoked="recover_missing_order_for_approval",
        retrieved_record_refs=[
            payment["payment_ref"],
            created_order["order_number"],
            created_delivery["tracking_number"],
            refund["refund_ref"],
        ],
        evidence={
            "approval_id": approval_id,
            "order_id": created_order["id"],
            "order_number": created_order["order_number"],
            "tracking_number": created_delivery["tracking_number"],
            "revenue_saved_inr": float(payment["amount"]),
        },
        findings=(
            f"Admin {admin.email} chose Save-Sale Order Recovery: created order "
            f"{created_order['order_number']} with tracking {created_delivery['tracking_number']} "
            f"and superseded refund {refund['refund_ref']}."
        ),
        decision="order_recovered_save_sale",
        action_attempted="recover_missing_order",
        action_result="order_confirmed_and_dispatched",
        human_handover=True,
    )

    from app.agents.validation_agent import ValidationAgent

    val_ctx = OrchestratorContext(
        orchestrator_run_id=run_id,
        ticket=ticket,
        customer_id=ticket["customer_id"],
        resolution_result={
            "plan": "order_recovered_save_sale",
            "target_payment_id": payment["id"],
            "recovered_order_id": created_order["id"],
            "executed_refund_id": refund["id"],
        },
    )
    val_step = ValidationAgent().run(db, val_ctx)
    log_ai_event(
        db,
        orchestrator_run_id=run_id,
        ticket_id=ticket["id"],
        agent_name="validation_agent",
        operation="post_recovery_validation",
        input_summary=f"Verify recovered order {created_order['order_number']} & tracking {created_delivery['tracking_number']}",
        tool_invoked=val_step.tool_invoked,
        retrieved_record_refs=val_step.retrieved_record_refs,
        evidence=val_step.evidence,
        findings=val_step.findings,
        decision=val_step.decision,
        validation_outcome=val_step.validation_outcome,
    )

    updated_refund = (
        db.select_one("refunds", filters={"id": f"eq.{refund['id']}"}) or updated_refund
    )

    amt = float(payment["amount"])
    amt_str = f"₹{int(amt)}" if amt.is_integer() else f"₹{amt:.2f}"
    if val_step.validation_outcome == "VERIFIED":
        safe_status = (
            f"Good news! Your order {created_order['order_number']} has been recovered and dispatched."
        )
        safe_reply = (
            f"Good news! Your payment ({payment['payment_ref']}, {amt_str}) is confirmed and "
            f"your order {created_order['order_number']} is now confirmed with Zendora Express "
            f"tracking {created_delivery['tracking_number']}. You can track it anytime on your Orders page "
            f"(Ticket {ticket['ticket_number']})."
        )
        updated_ticket = transition_ticket_status(
            db,
            ticket,
            "resolved",
            customer_safe_status=safe_status,
            customer_safe_reply=safe_reply,
            append_support_message=True,
        )
    else:
        updated_ticket = transition_ticket_status(
            db,
            ticket,
            "escalated",
            customer_safe_status="Your order recovery is undergoing final verification.",
            customer_safe_reply=(
                f"Our team is completing final confirmation for ticket {ticket['ticket_number']}."
            ),
            append_support_message=True,
        )

    return {
        "decision": "order_recovered",
        "approval": updated_approval,
        "order": created_order,
        "order_items": created_items,
        "delivery": created_delivery,
        "refund": updated_refund,
        "ticket": updated_ticket,
        "validation_outcome": val_step.validation_outcome,
        "revenue_saved_inr": round(amt, 2),
    }

"""Intelligent Payment-to-Order Failure Detection, Reconciliation & Idempotent Order Recovery (Module 3).

Detects payment/order mismatches across 8 failure modes (strictly treating initiated/pending
payments as non-captured), performs idempotent safe order recovery when a verified checkout
snapshot, ownership, stock, and pricing match, and falls back safely to policy-governed
simulated refunds or human review when recovery is unsafe or ineligible.
"""

from datetime import datetime, timedelta, timezone
import secrets
from typing import Any
import uuid

from app.core.security import AuthenticatedActor
from app.db.supabase_client import SupabaseClient
from app.orchestrator.contracts import OrchestratorContext
from app.orchestrator.event_logger import log_ai_event
from app.services.ecommerce_service import MOCK_PAYMENT_NOTICE, MOCK_REFUND_NOTICE

CAPTURED_STATUSES = {"succeeded"}
PENDING_STATUSES = {"initiated", "pending"}
FAILED_STATUSES = {"failed"}


def _safe_select(
    db: SupabaseClient,
    table: str,
    *,
    columns: str = "*",
    filters: dict[str, str] | None = None,
    order: str | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    try:
        return db.select(table, columns=columns, filters=filters, order=order, limit=limit)
    except Exception:
        return []


def _safe_select_one(
    db: SupabaseClient,
    table: str,
    *,
    filters: dict[str, str] | None = None,
) -> dict[str, Any] | None:
    rows = _safe_select(db, table, filters=filters, limit=1)
    return rows[0] if rows else None


def _safe_insert(
    db: SupabaseClient, table: str, payload: dict[str, Any]
) -> dict[str, Any] | None:
    try:
        rows = db.insert(table, payload)
        return rows[0] if rows else None
    except Exception:
        return None


def _safe_update(
    db: SupabaseClient,
    table: str,
    *,
    filters: dict[str, str],
    payload: dict[str, Any],
) -> dict[str, Any] | None:
    try:
        rows = db.update(table, filters=filters, payload=payload)
        return rows[0] if rows else None
    except Exception:
        return None


def _gen_code(prefix: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%y%m%d%H%M%S")
    suffix = secrets.token_hex(2).upper()
    return f"{prefix}-{stamp}-{suffix}"


def _extract_checkout_snapshot(
    events: list[dict[str, Any]],
    existing_case: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Retrieve structured checkout/cart snapshot without inventing missing fields."""
    if existing_case and isinstance(existing_case.get("checkout_snapshot"), dict):
        snap = existing_case["checkout_snapshot"]
        if snap.get("items") or snap.get("shipping_address"):
            return snap

    for evt in events:
        payload = evt.get("payload")
        if not isinstance(payload, dict):
            continue
        if isinstance(payload.get("checkout_snapshot"), dict):
            return payload["checkout_snapshot"]
        if payload.get("items"):
            return {
                "items": payload.get("items"),
                "shipping_address": payload.get("shipping_address"),
                "total_amount": payload.get("amount"),
            }
    return None


def verify_recovery_eligibility(
    db: SupabaseClient,
    payment: dict[str, Any],
    *,
    snapshot: dict[str, Any] | None = None,
    events: list[dict[str, Any]] | None = None,
) -> tuple[bool, list[dict[str, Any]], str | None, str | None]:
    """Validate payment capture, checkout snapshot, item prices, and stock availability.

    Returns (eligible, resolved_items, shipping_address, failure_reason).
    """
    if payment.get("status") not in CAPTURED_STATUSES:
        return False, [], None, f"Payment status is '{payment.get('status')}', not succeeded."

    snap = snapshot or _extract_checkout_snapshot(events or [])
    if not snap or not isinstance(snap.get("items"), list) or not snap["items"]:
        return False, [], None, "Original checkout/cart snapshot is missing."

    shipping_address = str(snap.get("shipping_address") or "").strip()
    if len(shipping_address) < 5:
        return False, [], None, "Verified shipping address is missing from checkout snapshot."

    active_products = [
        p for p in _safe_select(db, "products") if p.get("is_active", True) is not False
    ]
    by_id = {p["id"]: p for p in active_products}
    by_sku = {str(p.get("sku") or "").strip(): p for p in active_products}

    resolved_items: list[dict[str, Any]] = []
    computed_total = 0.0

    for entry in snap["items"]:
        if not isinstance(entry, dict):
            continue
        prod = None
        if entry.get("product_id") in by_id:
            prod = by_id[entry["product_id"]]
        elif entry.get("sku") and str(entry["sku"]).strip() in by_sku:
            prod = by_sku[str(entry["sku"]).strip()]
        if not prod:
            return False, [], None, "One or more checkout products are inactive or missing."

        qty = int(entry.get("quantity") or entry.get("qty") or 0)
        if qty <= 0:
            return False, [], None, f"Invalid item quantity for {prod['name']}."

        catalog_price = float(prod["price"])
        snap_unit_price = entry.get("unit_price")
        if isinstance(snap_unit_price, (int, float)) and abs(float(snap_unit_price) - catalog_price) >= 0.01:
            return (
                False,
                [],
                None,
                f"Price inconsistency for {prod['name']}: snapshot {snap_unit_price} vs catalog {catalog_price}.",
            )

        stock = int(prod.get("stock_quantity") or 0)
        if stock < qty:
            return (
                False,
                [],
                None,
                f"Insufficient stock for {prod['name']} (needed {qty}, available {stock}).",
            )

        computed_total = round(computed_total + catalog_price * qty, 2)
        resolved_items.append({"product": prod, "quantity": qty, "unit_price": catalog_price})

    if not resolved_items:
        return False, [], None, "No valid line items resolved from checkout snapshot."

    paid_amount = round(float(payment.get("amount") or 0), 2)
    if abs(computed_total - paid_amount) >= 0.01:
        return (
            False,
            [],
            None,
            f"Checkout total (INR {computed_total:.2f}) does not match captured payment (INR {paid_amount:.2f}).",
        )

    return True, resolved_items, shipping_address, None


def _classify_payment_record(
    db: SupabaseClient,
    payment: dict[str, Any],
    *,
    all_orders: list[dict[str, Any]],
    all_payments: list[dict[str, Any]],
    all_refunds: list[dict[str, Any]],
    all_events: list[dict[str, Any]],
    existing_case: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Inspect a payment across orders, events, refunds, and siblings into a canonical reconciliation record."""
    pay_id = payment["id"]
    cref = str(payment.get("checkout_ref") or "")
    p_status = str(payment.get("status") or "").lower()

    matching_order = next(
        (
            o
            for o in all_orders
            if o.get("id") == payment.get("order_id")
            or (cref and o.get("checkout_ref") == cref)
        ),
        None,
    )
    siblings = [p for p in all_payments if cref and p.get("checkout_ref") == cref]
    succeeded_siblings = [p for p in siblings if str(p.get("status") or "").lower() in CAPTURED_STATUSES]
    pay_events = [
        e
        for e in all_events
        if e.get("payment_id") == pay_id or (cref and e.get("checkout_ref") == cref)
    ]
    pay_refunds = [
        r
        for r in all_refunds
        if r.get("payment_id") == pay_id and r.get("status") != "rejected"
    ]
    snapshot = _extract_checkout_snapshot(pay_events, existing_case=existing_case)

    eligible_recovery = False
    failure_reason = payment.get("failure_reason")

    # 1. Duplicate succeeded payments for the same checkout_ref
    if len(succeeded_siblings) >= 2:
        is_dup_event = any(e.get("event_type") == "duplicate_payment_detected" for e in pay_events)
        failure_mode = (
            "duplicate_payment_callback"
            if (is_dup_event or "duplicate" in str(payment.get("failure_reason") or "").lower())
            else "multiple_succeeded_same_checkout"
        )
        if pay_refunds:
            rec_status = "refund_pending"
        elif payment.get("order_id") and matching_order and len(succeeded_siblings) >= 2:
            # Primary order-linked charge is verified; unlinked extra capture needs review/refund
            rec_status = "payment_verified"
        else:
            rec_status = "human_review_required"
        notes = f"{len(succeeded_siblings)} succeeded payments share checkout_ref {cref}."

    # 2. Payment pending/initiated (never treat as succeeded!)
    elif p_status in PENDING_STATUSES:
        if matching_order:
            failure_mode = "order_exists_payment_inconsistent"
            rec_status = "human_review_required"
            notes = (
                f"Order {matching_order['order_number']} exists while payment "
                f"{payment['payment_ref']} is still '{p_status}'."
            )
        else:
            failure_mode = "payment_pending_unconfirmed"
            rec_status = "human_review_required"
            notes = f"Payment {payment['payment_ref']} is '{p_status}' and not yet confirmed."

    # 3. Payment failed with or without order
    elif p_status in FAILED_STATUSES:
        if matching_order:
            failure_mode = "order_exists_payment_inconsistent"
            rec_status = "human_review_required"
            notes = (
                f"Order {matching_order['order_number']} exists despite failed payment "
                f"{payment['payment_ref']}."
            )
        else:
            failure_mode = "payment_failed_no_order"
            rec_status = "recovery_failed"
            notes = f"Payment {payment['payment_ref']} failed cleanly without order creation."

    # 4. Succeeded/refunded payment WITH matching order
    elif matching_order:
        if existing_case and existing_case.get("reconciliation_status") == "order_recovered":
            failure_mode = existing_case.get("failure_mode") or "payment_succeeded_order_missing"
            rec_status = "order_recovered"
            notes = f"Order {matching_order['order_number']} recovered and linked to {payment['payment_ref']}."
        elif any(e.get("event_type") == "order_recovered" for e in pay_events):
            failure_mode = "payment_succeeded_order_missing"
            rec_status = "order_recovered"
            notes = f"Order {matching_order['order_number']} recovered and linked cleanly."
        elif not payment.get("order_id"):
            failure_mode = "reconciled_ok"
            rec_status = "payment_verified"
            notes = (
                f"Existing order {matching_order['order_number']} matched checkout_ref {cref}; "
                "linking payment without creating duplicate order."
            )
        else:
            failure_mode = "reconciled_ok"
            rec_status = "payment_verified"
            notes = f"Payment {payment['payment_ref']} reconciled with order {matching_order['order_number']}."

    # 5. Succeeded payment with NO order -> evaluate failure mode & recovery eligibility
    elif p_status in CAPTURED_STATUSES:
        if any("timeout" in str(e.get("payload", {}).get("error") or "").lower() or "timeout" in str(payment.get("failure_reason") or "").lower() for e in pay_events):
            failure_mode = "payment_succeeded_order_timeout"
        elif any("db" in str(e.get("payload", {}).get("error") or "").lower() or "database" in str(payment.get("failure_reason") or "").lower() for e in pay_events):
            failure_mode = "payment_succeeded_order_db_failed"
        elif any(e.get("event_type") == "order_creation_failed" for e in pay_events):
            failure_mode = "payment_succeeded_order_creation_failed"
        else:
            failure_mode = "payment_succeeded_order_missing"

        if pay_refunds:
            rec_status = "refund_pending"
            notes = f"Refund {pay_refunds[0]['refund_ref']} ({pay_refunds[0]['status']}) recorded for orphan payment."
        elif existing_case and existing_case.get("reconciliation_status") in (
            "recovery_failed",
            "human_review_required",
            "refund_pending",
        ):
            rec_status = existing_case["reconciliation_status"]
            failure_reason = existing_case.get("failure_reason") or failure_reason
            notes = existing_case.get("verification_notes") or "Marked for fallback/human review."
        else:
            ok, _, _, block_reason = verify_recovery_eligibility(
                db, payment, snapshot=snapshot, events=pay_events
            )
            eligible_recovery = ok
            if ok:
                rec_status = "recovery_pending"
                notes = f"Verified captured payment {payment['payment_ref']} with valid checkout snapshot ready for idempotent recovery."
            else:
                rec_status = "order_missing"
                failure_reason = block_reason or failure_reason
                notes = block_reason or f"Payment {payment['payment_ref']} succeeded without an order."
    else:
        failure_mode = "reconciled_ok"
        rec_status = "payment_verified"
        notes = f"Payment status={p_status}."

    return {
        "payment_id": pay_id,
        "payment_ref": payment["payment_ref"],
        "customer_id": payment["customer_id"],
        "checkout_ref": cref,
        "amount": float(payment.get("amount") or 0),
        "payment_status": p_status,
        "order_id": matching_order["id"] if matching_order else None,
        "order_number": matching_order["order_number"] if matching_order else None,
        "refund_id": pay_refunds[0]["id"] if pay_refunds else None,
        "refund_ref": pay_refunds[0]["refund_ref"] if pay_refunds else None,
        "refund_status": pay_refunds[0]["status"] if pay_refunds else None,
        "failure_mode": failure_mode,
        "reconciliation_status": rec_status,
        "eligible_for_recovery": eligible_recovery,
        "checkout_snapshot": snapshot or {},
        "failure_reason": failure_reason,
        "verification_notes": notes,
        "case_code": (existing_case or {}).get("case_code") or f"REC-{payment['payment_ref']}",
        "case_id": (existing_case or {}).get("id"),
        "recovered_at": (existing_case or {}).get("recovered_at"),
        "created_at": payment.get("created_at"),
    }


def upsert_reconciliation_case_for_payment(
    db: SupabaseClient,
    payment: dict[str, Any],
    *,
    checkout_snapshot: dict[str, Any] | None = None,
    ticket_id: str | None = None,
    reconciliation_status: str | None = None,
    failure_mode: str | None = None,
    verification_notes: str | None = None,
    failure_reason: str | None = None,
    order_id: str | None = None,
    recovered_order_id: str | None = None,
    refund_id: str | None = None,
) -> dict[str, Any] | None:
    """Persist or update a payment_reconciliation_cases row safely (no-op if table absent)."""
    pay_id = payment["id"]
    existing = _safe_select_one(db, "payment_reconciliation_cases", filters={"payment_id": f"eq.{pay_id}"})
    now_iso = datetime.now(timezone.utc).isoformat()
    payload: dict[str, Any] = {
        "order_id": order_id if order_id is not None else payment.get("order_id"),
    }
    if checkout_snapshot is not None:
        payload["checkout_snapshot"] = checkout_snapshot
    if ticket_id is not None:
        payload["ticket_id"] = ticket_id
    if reconciliation_status is not None:
        payload["reconciliation_status"] = reconciliation_status
        if reconciliation_status == "order_recovered":
            payload["recovered_at"] = now_iso
    if failure_mode is not None:
        payload["failure_mode"] = failure_mode
    if verification_notes is not None:
        payload["verification_notes"] = verification_notes
    if failure_reason is not None:
        payload["failure_reason"] = failure_reason
    if recovered_order_id is not None:
        payload["recovered_order_id"] = recovered_order_id
    if refund_id is not None:
        payload["refund_id"] = refund_id

    if existing:
        return _safe_update(
            db,
            "payment_reconciliation_cases",
            filters={"id": f"eq.{existing['id']}"},
            payload=payload,
        ) or {**existing, **payload}

    insert_payload = {
        "case_code": _gen_code("ZND-REC"),
        "payment_id": pay_id,
        "customer_id": payment["customer_id"],
        "checkout_ref": payment.get("checkout_ref") or f"CHK-{pay_id[:8]}",
        "failure_mode": failure_mode or "payment_succeeded_order_missing",
        "reconciliation_status": reconciliation_status or "payment_verified",
        "idempotency_key": f"rec-case:{pay_id}",
        **payload,
    }
    return _safe_insert(db, "payment_reconciliation_cases", insert_payload)


def scan_and_list_reconciliation_cases(
    db: SupabaseClient,
    *,
    persist_scan: bool = False,
    status_filter: str | None = None,
) -> dict[str, Any]:
    """Reconcile all payments, orders, refunds, and system_events into real DB summary + cases."""
    payments = _safe_select(db, "payments", order="created_at.desc", limit=200)
    orders = _safe_select(db, "orders", order="created_at.desc", limit=200)
    refunds = _safe_select(db, "refunds", order="created_at.desc", limit=200)
    events = _safe_select(db, "system_events", order="created_at.desc", limit=250)
    customers = _safe_select(db, "customers", columns="id,full_name,email", limit=200)
    saved_cases = _safe_select(db, "payment_reconciliation_cases", limit=250)
    attempts = _safe_select(db, "recovery_attempts", order="created_at.desc", limit=250)

    cust_by_id = {c["id"]: c for c in customers if c.get("id")}
    case_by_pay = {c["payment_id"]: c for c in saved_cases if c.get("payment_id")}
    attempts_by_pay: dict[str, list[dict[str, Any]]] = {}
    for att in attempts:
        attempts_by_pay.setdefault(att["payment_id"], []).append(att)

    cases: list[dict[str, Any]] = []
    for p in payments:
        classified = _classify_payment_record(
            db,
            p,
            all_orders=orders,
            all_payments=payments,
            all_refunds=refunds,
            all_events=events,
            existing_case=case_by_pay.get(p["id"]),
        )
        cust = cust_by_id.get(p["customer_id"]) or {}
        classified["customer_name"] = cust.get("full_name") or f"Customer {p['customer_id'][:8]}"
        classified["customer_email"] = cust.get("email") or ""
        classified["recovery_attempts"] = attempts_by_pay.get(p["id"], [])

        # Safely reconcile unlinked captured payment that ALREADY has an existing order
        if (
            classified["failure_mode"] == "reconciled_ok"
            and classified["order_id"]
            and not p.get("order_id")
            and p.get("status") == "succeeded"
        ):
            _safe_update(
                db,
                "payments",
                filters={"id": f"eq.{p['id']}"},
                payload={"order_id": classified["order_id"]},
            )

        if persist_scan and (
            classified["reconciliation_status"] != "payment_verified"
            or p["id"] in case_by_pay
        ):
            stored = upsert_reconciliation_case_for_payment(
                db,
                p,
                checkout_snapshot=classified["checkout_snapshot"] or None,
                reconciliation_status=classified["reconciliation_status"],
                failure_mode=classified["failure_mode"],
                verification_notes=classified["verification_notes"],
                failure_reason=classified["failure_reason"],
                order_id=classified["order_id"],
                refund_id=classified["refund_id"],
            )
            if stored:
                classified["case_id"] = stored.get("id")
                classified["case_code"] = stored.get("case_code") or classified["case_code"]

        cases.append(classified)

    unmatched_succeeded = sum(
        1
        for c in cases
        if c["payment_status"] in CAPTURED_STATUSES and not c["order_id"]
    )
    orders_recovered = sum(1 for c in cases if c["reconciliation_status"] == "order_recovered")
    recovery_failures = sum(1 for c in cases if c["reconciliation_status"] == "recovery_failed")
    pending_reconciliation = sum(
        1 for c in cases if c["reconciliation_status"] in ("order_missing", "recovery_pending", "recovery_in_progress")
    )
    refund_fallbacks = sum(1 for c in cases if c["reconciliation_status"] == "refund_pending")
    human_review_required = sum(
        1 for c in cases if c["reconciliation_status"] == "human_review_required"
    )

    visible_cases = (
        [c for c in cases if c["reconciliation_status"] == status_filter]
        if status_filter and status_filter != "all"
        else cases
    )

    return {
        "cases": visible_cases,
        "summary": {
            "total_payments_scanned": len(cases),
            "unmatched_succeeded_payments": unmatched_succeeded,
            "orders_recovered": orders_recovered,
            "recovery_failures": recovery_failures,
            "pending_reconciliation": pending_reconciliation,
            "refund_fallback_cases": refund_fallbacks,
            "human_review_required": human_review_required,
        },
    }


def _record_recovery_attempt(
    db: SupabaseClient,
    *,
    case_id: str | None,
    payment: dict[str, Any],
    order_id: str | None,
    initiated_by: str,
    outcome: str,
    reason: str,
    snapshot: dict[str, Any],
    idempotency_key: str | None = None,
) -> dict[str, Any] | None:
    existing_attempts = _safe_select(
        db, "recovery_attempts", filters={"payment_id": f"eq.{payment['id']}"}
    )
    attempt_num = len(existing_attempts) + 1
    idem = idempotency_key or f"attempt:{payment['id']}:{attempt_num}:{secrets.token_hex(3)}"
    return _safe_insert(
        db,
        "recovery_attempts",
        {
            "reconciliation_case_id": case_id,
            "payment_id": payment["id"],
            "customer_id": payment["customer_id"],
            "order_id": order_id,
            "idempotency_key": idem,
            "attempt_number": attempt_num,
            "initiated_by": initiated_by,
            "outcome": outcome,
            "reason": reason,
            "verification_snapshot": snapshot,
        },
    )


def _sync_reconciled_ticket_customer_update(
    db: SupabaseClient,
    *,
    payment: dict[str, Any],
    ticket_id: str | None,
    target_status: str,
    customer_safe_status: str,
    customer_safe_reply: str,
    linked_order_id: str | None = None,
) -> None:
    """Keep linked customer tickets and visible chat messages synchronized after reconciliation actions."""
    from app.orchestrator.contracts import ALLOWED_STATUS_TRANSITIONS
    from app.orchestrator.workflow import transition_ticket_status

    candidate_tickets: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    if ticket_id:
        row = _safe_select_one(db, "tickets", filters={"id": f"eq.{ticket_id}"})
        if row and row.get("id"):
            seen_ids.add(row["id"])
            candidate_tickets.append(row)
    for row in _safe_select(
        db,
        "tickets",
        filters={"payment_id": f"eq.{payment['id']}"},
        order="created_at.desc",
        limit=5,
    ):
        if row.get("id") and row["id"] not in seen_ids and row.get("customer_id") == payment.get("customer_id"):
            seen_ids.add(row["id"])
            candidate_tickets.append(row)

    for ticket in candidate_tickets:
        existing_msgs = _safe_select(
            db,
            "ticket_messages",
            filters={"ticket_id": f"eq.{ticket['id']}", "is_customer_visible": "eq.true"},
            order="created_at.asc",
        )
        already_posted = any(
            str(m.get("message") or "").strip() == customer_safe_reply.strip()
            for m in existing_msgs
        )
        curr_status = str(ticket.get("status") or "open")
        internal_fields = (
            {"order_id": linked_order_id}
            if linked_order_id and not ticket.get("order_id")
            else None
        )
        allowed = ALLOWED_STATUS_TRANSITIONS.get(curr_status, set())
        if target_status != curr_status and target_status not in allowed:
            if not already_posted:
                _safe_update(
                    db,
                    "tickets",
                    filters={"id": f"eq.{ticket['id']}"},
                    payload={
                        "customer_safe_status": customer_safe_status,
                        "customer_safe_reply": customer_safe_reply,
                        **(internal_fields or {}),
                    },
                )
                _safe_insert(
                    db,
                    "ticket_messages",
                    {
                        "ticket_id": ticket["id"],
                        "sender_type": "support",
                        "message": customer_safe_reply,
                        "is_customer_visible": True,
                    },
                )
            continue

        transition_ticket_status(
            db,
            ticket,
            target_status,
            customer_safe_status=customer_safe_status,
            customer_safe_reply=customer_safe_reply,
            internal_fields=internal_fields,
            append_support_message=not already_posted,
        )


def recover_order_for_payment(
    db: SupabaseClient,
    *,
    payment_id: str,
    initiated_by: str,
    expected_customer_id: str | None = None,
    ticket_id: str | None = None,
    orchestrator_run_id: str | None = None,
) -> dict[str, Any]:
    """Execute strictly idempotent safe order recovery for an unlinked succeeded payment.

    Guarantees:
    - Never creates duplicate orders for the same payment or checkout_ref.
    - Never creates a new payment or charges the customer again.
    - Never recovers pending/failed/duplicate payments or unverified checkout snapshots.
    """
    payment = _safe_select_one(db, "payments", filters={"id": f"eq.{payment_id}"})
    if not payment:
        return {
            "ok": False,
            "reconciliation_status": "recovery_failed",
            "reason": "Payment record not found.",
        }

    if expected_customer_id and payment.get("customer_id") != expected_customer_id:
        return {
            "ok": False,
            "reconciliation_status": "human_review_required",
            "reason": "Customer ownership check failed for this payment.",
        }

    if payment.get("status") in PENDING_STATUSES:
        upsert_reconciliation_case_for_payment(
            db,
            payment,
            ticket_id=ticket_id,
            reconciliation_status="human_review_required",
            failure_mode="payment_pending_unconfirmed",
            verification_notes="Payment is still pending and not confirmed.",
        )
        return {
            "ok": False,
            "reconciliation_status": "human_review_required",
            "reason": f"Payment {payment['payment_ref']} is still '{payment.get('status')}' and cannot create an order yet.",
        }

    if payment.get("status") != "succeeded":
        upsert_reconciliation_case_for_payment(
            db,
            payment,
            ticket_id=ticket_id,
            reconciliation_status="recovery_failed",
            failure_mode="payment_failed_no_order",
            verification_notes=f"Payment status is '{payment.get('status')}'.",
        )
        return {
            "ok": False,
            "reconciliation_status": "recovery_failed",
            "reason": f"Payment {payment['payment_ref']} has status '{payment.get('status')}' and is not eligible for recovery.",
        }

    cref = str(payment.get("checkout_ref") or "")
    existing_case = _safe_select_one(
        db, "payment_reconciliation_cases", filters={"payment_id": f"eq.{payment_id}"}
    )

    # Check duplicate succeeded payments BEFORE linking unlinked payments to an existing order
    if cref and not payment.get("order_id"):
        siblings = _safe_select(db, "payments", filters={"checkout_ref": f"eq.{cref}"})
        if len([s for s in siblings if s.get("status") in CAPTURED_STATUSES]) >= 2:
            case_row = upsert_reconciliation_case_for_payment(
                db,
                payment,
                ticket_id=ticket_id,
                reconciliation_status="human_review_required",
                failure_mode="multiple_succeeded_same_checkout",
                failure_reason="Multiple succeeded payments share checkout reference; use refund fallback instead.",
                verification_notes="Blocked order recovery because duplicate payment captures exist.",
            )
            _record_recovery_attempt(
                db,
                case_id=(case_row or {}).get("id"),
                payment=payment,
                order_id=None,
                initiated_by=initiated_by,
                outcome="escalated_human_review",
                reason="Duplicate captured payments detected; refused duplicate order linkage or creation.",
                snapshot={"checkout_ref": cref},
            )
            return {
                "ok": False,
                "reconciliation_status": "human_review_required",
                "reason": "Duplicate succeeded payments detected for this checkout reference; refund fallback required instead.",
            }

    # Check idempotency: already linked or order already exists for checkout_ref
    existing_order = None
    if payment.get("order_id"):
        existing_order = _safe_select_one(db, "orders", filters={"id": f"eq.{payment['order_id']}"})
    if not existing_order and cref:
        existing_order = _safe_select_one(db, "orders", filters={"checkout_ref": f"eq.{cref}"})

    if existing_order:
        if not payment.get("order_id"):
            _safe_update(
                db,
                "payments",
                filters={"id": f"eq.{payment_id}"},
                payload={"order_id": existing_order["id"]},
            )
        already_rec = bool(
            (existing_case and existing_case.get("reconciliation_status") == "order_recovered")
            or _safe_select_one(
                db,
                "recovery_attempts",
                filters={"idempotency_key": f"eq.recover:{payment_id}"},
            )
        )
        final_status = "order_recovered" if already_rec else "payment_verified"
        upsert_reconciliation_case_for_payment(
            db,
            payment,
            ticket_id=ticket_id,
            order_id=existing_order["id"],
            recovered_order_id=existing_order["id"] if already_rec else None,
            reconciliation_status=final_status,
            verification_notes=f"Existing order {existing_order['order_number']} confirmed idempotently.",
        )
        _record_recovery_attempt(
            db,
            case_id=(existing_case or {}).get("id"),
            payment=payment,
            order_id=existing_order["id"],
            initiated_by=initiated_by,
            outcome="already_recovered",
            reason=f"Existing order {existing_order['order_number']} returned cleanly without duplicate creation.",
            snapshot={"order_number": existing_order["order_number"]},
        )
        delivery = _safe_select_one(
            db, "deliveries", filters={"order_id": f"eq.{existing_order['id']}"}
        )
        return {
            "ok": True,
            "created_new": False,
            "idempotent_hit": True,
            "reconciliation_status": final_status,
            "order": existing_order,
            "delivery": delivery,
            "payment": {**payment, "order_id": existing_order["id"]},
            "validation_outcome": "VERIFIED",
        }

    # Check existing refund (do not recover order if already refunded / pending refund)
    active_refunds = [
        r
        for r in _safe_select(db, "refunds", filters={"payment_id": f"eq.{payment_id}"})
        if r.get("status") != "rejected"
    ]
    if active_refunds:
        upsert_reconciliation_case_for_payment(
            db,
            payment,
            ticket_id=ticket_id,
            refund_id=active_refunds[0]["id"],
            reconciliation_status="refund_pending",
            verification_notes=f"Existing refund {active_refunds[0]['refund_ref']} blocks duplicate order recovery.",
        )
        return {
            "ok": False,
            "reconciliation_status": "refund_pending",
            "reason": f"Payment {payment['payment_ref']} already has refund {active_refunds[0]['refund_ref']}.",
        }

    # Gather events & verify checkout snapshot, pricing, ownership, and stock
    events = _safe_select(db, "system_events", filters={"payment_id": f"eq.{payment_id}"})
    eligible, items, shipping_address, block_reason = verify_recovery_eligibility(
        db, payment, snapshot=_extract_checkout_snapshot(events, existing_case), events=events
    )
    if not eligible or not shipping_address:
        case_row = upsert_reconciliation_case_for_payment(
            db,
            payment,
            ticket_id=ticket_id,
            reconciliation_status="recovery_failed",
            failure_reason=block_reason,
            verification_notes=f"Safe recovery blocked: {block_reason}",
        )
        _record_recovery_attempt(
            db,
            case_id=(case_row or {}).get("id"),
            payment=payment,
            order_id=None,
            initiated_by=initiated_by,
            outcome="failed",
            reason=block_reason or "Snapshot/stock validation failed.",
            snapshot={"blocked": True},
        )
        return {
            "ok": False,
            "reconciliation_status": "recovery_failed",
            "reason": block_reason or "Checkout snapshot cannot be safely reconstructed.",
        }

    case_row = upsert_reconciliation_case_for_payment(
        db,
        payment,
        ticket_id=ticket_id,
        reconciliation_status="recovery_in_progress",
        verification_notes=f"Recovery initiated by {initiated_by}.",
    )

    now = datetime.now(timezone.utc)
    stamp = now.strftime("%y%m%d%H%M%S")
    order_number = f"ZND-ORD-{stamp}-{secrets.token_hex(2).upper()}"
    tracking_number = f"ZND-TRK-{stamp}-{secrets.token_hex(2).upper()}"
    recover_checkout_ref = cref or f"CHK-REC-{stamp}-{secrets.token_hex(2).upper()}"

    created_order = db.insert(
        "orders",
        {
            "order_number": order_number,
            "customer_id": payment["customer_id"],
            "checkout_ref": recover_checkout_ref,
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
        unit_price = float(item["unit_price"])
        created_items.append(
            db.insert(
                "order_items",
                {
                    "order_id": created_order["id"],
                    "product_id": prod["id"],
                    "product_name": prod["name"],
                    "unit_price": unit_price,
                    "quantity": qty,
                    "subtotal": round(unit_price * qty, 2),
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
            "estimated_delivery_at": (now + timedelta(days=2)).isoformat(),
            "current_hub": "Zendora Central Hub (Auto-Reconciled)",
        },
    )[0]

    updated_payment_rows = db.update(
        "payments",
        filters={"id": f"eq.{payment_id}"},
        payload={"order_id": created_order["id"]},
    )
    updated_payment = updated_payment_rows[0] if updated_payment_rows else {**payment, "order_id": created_order["id"]}

    _safe_insert(
        db,
        "system_events",
        {
            "event_type": "order_recovered",
            "severity": "info",
            "customer_id": payment["customer_id"],
            "payment_id": payment_id,
            "order_id": created_order["id"],
            "checkout_ref": recover_checkout_ref,
            "payload": {
                "order_number": order_number,
                "tracking_number": tracking_number,
                "initiated_by": initiated_by,
                "idempotency_key": f"recover:{payment_id}",
            },
            "processed_for_incident": True,
        },
    )

    from app.agents.validation_agent import ValidationAgent

    run_id = orchestrator_run_id or str(uuid.uuid4())
    val_step = ValidationAgent().run(
        db,
        OrchestratorContext(
            orchestrator_run_id=run_id,
            ticket=ticket_id and _safe_select_one(db, "tickets", filters={"id": f"eq.{ticket_id}"}) or {"id": run_id},
            customer_id=payment["customer_id"],
            resolution_result={
                "plan": "order_recovered_auto",
                "target_payment_id": payment_id,
                "recovered_order_id": created_order["id"],
            },
        ),
    )

    final_status = (
        "order_recovered" if val_step.validation_outcome == "VERIFIED" else "human_review_required"
    )
    upsert_reconciliation_case_for_payment(
        db,
        updated_payment,
        ticket_id=ticket_id,
        order_id=created_order["id"],
        recovered_order_id=created_order["id"],
        reconciliation_status=final_status,
        verification_notes=(
            f"Recovered order {order_number} (tracking {tracking_number}); validation={val_step.validation_outcome}."
        ),
    )
    _record_recovery_attempt(
        db,
        case_id=(case_row or {}).get("id"),
        payment=updated_payment,
        order_id=created_order["id"],
        initiated_by=initiated_by,
        outcome="succeeded" if val_step.validation_outcome == "VERIFIED" else "escalated_human_review",
        reason=f"Order {order_number} created cleanly from verified checkout snapshot.",
        snapshot={
            "order_number": order_number,
            "tracking_number": tracking_number,
            "validation_outcome": val_step.validation_outcome,
        },
        idempotency_key=f"recover:{payment_id}",
    )

    if ticket_id:
        log_ai_event(
            db,
            orchestrator_run_id=run_id,
            ticket_id=ticket_id,
            agent_name="resolution_agent",
            operation="idempotent_order_recovery",
            input_summary=f"Payment {payment['payment_ref']} -> Order {order_number}",
            tool_invoked="reconciliation_service.recover_order_for_payment",
            retrieved_record_refs=[payment["payment_ref"], order_number, tracking_number],
            evidence={
                "order_id": created_order["id"],
                "order_number": order_number,
                "tracking_number": tracking_number,
                "validation_outcome": val_step.validation_outcome,
            },
            findings=f"Idempotently recovered order {order_number} for captured payment {payment['payment_ref']}.",
            decision="order_recovered",
            action_attempted="recover_order_for_payment",
            action_result="order_confirmed",
        )

    if not orchestrator_run_id and val_step.validation_outcome == "VERIFIED":
        _sync_reconciled_ticket_customer_update(
            db,
            payment=updated_payment,
            ticket_id=ticket_id or (case_row or {}).get("ticket_id") or (existing_case or {}).get("ticket_id"),
            target_status="resolved",
            customer_safe_status=f"Good news! Your order {order_number} has been recovered and confirmed.",
            customer_safe_reply=(
                f"We verified your captured payment ({updated_payment['payment_ref']}) and safely "
                f"recovered your order {order_number} with Zendora Express tracking {tracking_number}. "
                "No duplicate charge was made, and you can track it anytime on your Orders page."
            ),
            linked_order_id=created_order["id"],
        )

    return {
        "ok": val_step.validation_outcome == "VERIFIED",
        "created_new": True,
        "idempotent_hit": False,
        "reconciliation_status": final_status,
        "order": created_order,
        "order_items": created_items,
        "delivery": created_delivery,
        "payment": updated_payment,
        "validation_outcome": val_step.validation_outcome,
    }


def trigger_refund_fallback_for_payment(
    db: SupabaseClient,
    *,
    payment_id: str,
    admin: AuthenticatedActor,
    reason: str = "",
) -> dict[str, Any]:
    """Execute policy-governed refund fallback when order recovery is blocked or declined."""
    from app.agents.tools import tool_get_auto_refund_limit
    from app.services.resolution_service import (
        create_human_approval_request,
        execute_automatic_mock_refund,
        update_refund_validation_status,
    )

    payment = _safe_select_one(db, "payments", filters={"id": f"eq.{payment_id}"})
    if not payment:
        return {"ok": False, "reason": "Payment not found."}

    existing_refund = _safe_select_one(
        db, "refunds", filters={"idempotency_key": f"eq.refund:{payment_id}"}
    )
    if existing_refund and existing_refund.get("status") != "rejected":
        upsert_reconciliation_case_for_payment(
            db,
            payment,
            refund_id=existing_refund["id"],
            reconciliation_status="refund_pending",
            verification_notes=f"Existing refund {existing_refund['refund_ref']} already present.",
        )
        return {
            "ok": True,
            "created_new": False,
            "reconciliation_status": "refund_pending",
            "refund": {**existing_refund, "mock_notice": MOCK_REFUND_NOTICE},
        }

    if payment.get("status") not in CAPTURED_STATUSES:
        upsert_reconciliation_case_for_payment(
            db,
            payment,
            reconciliation_status="human_review_required",
            verification_notes=f"Refund fallback blocked: payment status is '{payment.get('status')}'.",
        )
        return {
            "ok": False,
            "reconciliation_status": "human_review_required",
            "reason": f"Payment {payment['payment_ref']} has status '{payment.get('status')}' and is not eligible for refund.",
        }

    amount = float(payment.get("amount") or 0)
    limit = tool_get_auto_refund_limit(db)
    refund_reason = reason.strip() or f"Refund fallback initiated by {admin.email} after reconciliation review."

    # Find or keep optional linked ticket if present
    tickets = _safe_select(
        db, "tickets", filters={"payment_id": f"eq.{payment_id}"}, order="created_at.desc", limit=1
    )
    ticket_id = tickets[0]["id"] if tickets else None

    if amount < limit:
        if not ticket_id:
            # Create a traceable support notice ticket if none existed so refund FK & audit stay complete
            cust_ticket = db.insert(
                "tickets",
                {
                    "ticket_number": _gen_code("ZND-TKT"),
                    "customer_id": payment["customer_id"],
                    "payment_id": payment_id,
                    "channel": "chat",
                    "subject": f"Reconciliation Refund Fallback ({payment['payment_ref']})",
                    "description": refund_reason,
                    "category": "refund",
                    "department": "refunds_desk",
                    "priority": "high",
                    "urgency": "high",
                    "status": "resolved",
                    "customer_safe_status": "A verified simulated refund was processed for your payment.",
                    "customer_safe_reply": refund_reason,
                },
            )[0]
            ticket_id = cust_ticket["id"]
        refund, created_new = execute_automatic_mock_refund(
            db,
            payment=payment,
            ticket_id=ticket_id,
            customer_id=payment["customer_id"],
            amount=amount,
            reason=refund_reason,
        )
        update_refund_validation_status(db, refund["id"], "VERIFIED")
        amt_str = f"₹{int(amount)}" if float(amount).is_integer() else f"₹{amount:.2f}"
        cust_refund_reply = (
            f"Good news! Your simulated refund {refund['refund_ref']} for {amt_str} "
            f"(payment {payment['payment_ref']}) has been completed cleanly. {refund_reason}"
        )
        _sync_reconciled_ticket_customer_update(
            db,
            payment=payment,
            ticket_id=ticket_id,
            target_status="resolved",
            customer_safe_status="Your issue has been resolved with a verified simulated refund.",
            customer_safe_reply=cust_refund_reply,
        )
        upsert_reconciliation_case_for_payment(
            db,
            payment,
            refund_id=refund["id"],
            ticket_id=ticket_id,
            reconciliation_status="refund_pending",
            verification_notes=f"Completed simulated refund fallback {refund['refund_ref']} (< INR {limit:.0f}).",
        )
        _record_recovery_attempt(
            db,
            case_id=None,
            payment=payment,
            order_id=None,
            initiated_by=admin.email,
            outcome="refund_fallback",
            reason=refund_reason,
            snapshot={"refund_ref": refund["refund_ref"], "amount": amount},
        )
        return {
            "ok": True,
            "created_new": created_new,
            "reconciliation_status": "refund_pending",
            "refund": {**refund, "mock_notice": MOCK_REFUND_NOTICE},
        }

    # >= INR 500 requires Human Approval Queue entry
    if not ticket_id:
        cust_ticket = db.insert(
            "tickets",
            {
                "ticket_number": _gen_code("ZND-TKT"),
                "customer_id": payment["customer_id"],
                "payment_id": payment_id,
                "channel": "chat",
                "subject": f"High-Value Reconciliation Refund Approval ({payment['payment_ref']})",
                "description": refund_reason,
                "category": "refund",
                "department": "refunds_desk",
                "priority": "high",
                "urgency": "high",
                "status": "pending_approval",
                "customer_safe_status": "Your refund request has been queued for specialist approval.",
                "customer_safe_reply": refund_reason,
            },
        )[0]
        ticket_id = cust_ticket["id"]

    refund, approval, created_new = create_human_approval_request(
        db,
        ticket_id=ticket_id,
        payment=payment,
        customer_id=payment["customer_id"],
        amount=amount,
        reason=refund_reason,
        ai_recommendation=f"Reconciliation fallback queued for approval (INR {amount:.2f} >= INR {limit:.0f}).",
        evidence_snapshot={"payment_ref": payment["payment_ref"], "amount": amount},
        policy_references=["POL-REF-02"],
    )
    amt_str = f"₹{int(amount)}" if float(amount).is_integer() else f"₹{amount:.2f}"
    cust_approval_reply = (
        f"We verified your payment ({payment['payment_ref']}) for {amt_str}. "
        f"Your refund request ({refund['refund_ref']}) has been queued for final specialist approval, "
        "and we will update you here as soon as it is approved."
    )
    _sync_reconciled_ticket_customer_update(
        db,
        payment=payment,
        ticket_id=ticket_id,
        target_status="pending_approval",
        customer_safe_status="Your refund request is awaiting final approval.",
        customer_safe_reply=cust_approval_reply,
    )
    upsert_reconciliation_case_for_payment(
        db,
        payment,
        refund_id=refund["id"],
        ticket_id=ticket_id,
        reconciliation_status="human_review_required",
        verification_notes=f"High-value refund fallback {refund['refund_ref']} queued in Human Approval Queue.",
    )
    _record_recovery_attempt(
        db,
        case_id=None,
        payment=payment,
        order_id=None,
        initiated_by=admin.email,
        outcome="escalated_human_review",
        reason=refund_reason,
        snapshot={"refund_ref": refund["refund_ref"], "approval_id": approval["id"]},
    )
    return {
        "ok": True,
        "created_new": created_new,
        "reconciliation_status": "human_review_required",
        "refund": {**refund, "mock_notice": MOCK_REFUND_NOTICE},
        "approval": approval,
    }


def get_reconciliation_case_detail(
    db: SupabaseClient,
    payment_id: str,
) -> dict[str, Any] | None:
    """Return full case investigation detail for a payment_id."""
    report = scan_and_list_reconciliation_cases(db, persist_scan=False)
    case = next((c for c in report["cases"] if c["payment_id"] == payment_id or c.get("case_id") == payment_id), None)
    if not case:
        return None
    pid = case["payment_id"]
    payment = _safe_select_one(db, "payments", filters={"id": f"eq.{pid}"})
    order = (
        _safe_select_one(db, "orders", filters={"id": f"eq.{case['order_id']}"})
        if case.get("order_id")
        else None
    )
    events = _safe_select(db, "system_events", filters={"payment_id": f"eq.{pid}"}, order="created_at.desc")
    attempts = _safe_select(db, "recovery_attempts", filters={"payment_id": f"eq.{pid}"}, order="created_at.desc")
    tickets = _safe_select(db, "tickets", filters={"payment_id": f"eq.{pid}"}, order="created_at.desc")
    return {
        "case": case,
        "payment": {**payment, "mock_notice": MOCK_PAYMENT_NOTICE} if payment else None,
        "order": order,
        "system_events": events,
        "recovery_attempts": attempts,
        "linked_tickets": [
            {
                "id": t["id"],
                "ticket_number": t["ticket_number"],
                "subject": t["subject"],
                "status": t["status"],
                "created_at": t["created_at"],
            }
            for t in tickets
        ],
    }

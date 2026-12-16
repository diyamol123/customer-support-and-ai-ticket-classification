"""Authorized backend tools used by Zendora's Investigation, Retrieve, and Validation agents.

Every tool reads strictly from Supabase Hosted PostgreSQL and scopes customer-facing
lookups to the verified customer_id so agents never invent records or cross customer boundaries.
"""

from typing import Any

from app.core.config import get_settings
from app.db.supabase_client import SupabaseClient


def tool_get_auto_refund_limit(db: SupabaseClient) -> float:
    """Fetch protected auto-refund threshold from system_config (default INR 500)."""
    cfg = db.select_one(
        "system_config",
        columns="key,value_json",
        filters={"key": "eq.auto_refund_max_amount"},
    )
    if cfg and isinstance(cfg.get("value_json"), dict):
        amount = cfg["value_json"].get("amount")
        if isinstance(amount, (int, float)):
            return float(amount)
    return float(get_settings().auto_refund_max_amount)


def tool_get_customer_history_signals(
    db: SupabaseClient, customer_id: str, current_ticket_id: str
) -> dict[str, Any]:
    """Gather contextual customer effort signals from real backend history."""
    customer_tickets = db.select(
        "tickets",
        columns="id,ticket_number,status,created_at",
        filters={"customer_id": f"eq.{customer_id}"},
        order="created_at.desc",
        limit=15,
    )
    prior_tickets = [t for t in customer_tickets if t["id"] != current_ticket_id]
    unresolved_prior = [
        t for t in prior_tickets if t.get("status") not in ("resolved", "closed")
    ]

    customer_payments = db.select(
        "payments",
        columns="id,payment_ref,order_id,checkout_ref,amount,status,created_at",
        filters={"customer_id": f"eq.{customer_id}"},
        order="created_at.desc",
        limit=15,
    )
    orphan_payments = [
        p
        for p in customer_payments
        if p.get("status") == "succeeded" and not p.get("order_id")
    ]
    failed_payments = [p for p in customer_payments if p.get("status") == "failed"]

    ticket_msgs = db.select(
        "ticket_messages",
        columns="id,sender_type,created_at",
        filters={"ticket_id": f"eq.{current_ticket_id}", "sender_type": "eq.customer"},
    )

    return {
        "prior_ticket_count": len(prior_tickets),
        "unresolved_prior_ticket_count": len(unresolved_prior),
        "orphan_payment_count": len(orphan_payments),
        "failed_payment_count": len(failed_payments),
        "customer_message_count": len(ticket_msgs),
        "recent_payment_refs": [p["payment_ref"] for p in customer_payments[:5]],
    }


def tool_fetch_policies(
    db: SupabaseClient, category: str | None = None
) -> list[dict[str, Any]]:
    """Retrieve active policy rules from Supabase policies table."""
    policies = db.select(
        "policies",
        columns="id,policy_code,category,title,content,auto_refund_limit",
        filters={"is_active": "eq.true"},
        order="policy_code.asc",
    )
    if not category:
        return policies

    always_include = {"refund", "escalation"}
    matched = [
        p
        for p in policies
        if p.get("category") == category
        or p.get("category") in always_include
        or (category == "order_creation" and p.get("category") == "payment")
    ]
    return matched or policies


def tool_investigate_payments(
    db: SupabaseClient,
    customer_id: str,
    ticket: dict[str, Any],
    understanding: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Query customer's relevant payment records and detect duplicate checkout charges."""
    matched_payments: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    def _add(rows: list[dict[str, Any]]) -> None:
        for r in rows:
            if r.get("customer_id") == customer_id and r["id"] not in seen_ids:
                seen_ids.add(r["id"])
                matched_payments.append(r)

    if ticket.get("payment_id"):
        _add(db.select("payments", filters={"id": f"eq.{ticket['payment_id']}"}))

    extracted_pay_ref = understanding.get("extracted_payment_ref")
    if extracted_pay_ref:
        _add(
            db.select(
                "payments",
                filters={
                    "customer_id": f"eq.{customer_id}",
                    "payment_ref": f"eq.{extracted_pay_ref}",
                },
            )
        )

    extracted_chk_ref = understanding.get("extracted_checkout_ref")
    if extracted_chk_ref:
        _add(
            db.select(
                "payments",
                filters={
                    "customer_id": f"eq.{customer_id}",
                    "checkout_ref": f"eq.{extracted_chk_ref}",
                },
            )
        )

    extracted_refund_ref = understanding.get("extracted_refund_ref")
    if extracted_refund_ref:
        matched_ref = db.select_one(
            "refunds",
            filters={
                "customer_id": f"eq.{customer_id}",
                "refund_ref": f"eq.{extracted_refund_ref}",
            },
        )
        if matched_ref and matched_ref.get("payment_id"):
            _add(
                db.select(
                    "payments",
                    filters={"id": f"eq.{matched_ref['payment_id']}"},
                )
            )

    if ticket.get("order_id"):
        _add(
            db.select(
                "payments",
                filters={
                    "customer_id": f"eq.{customer_id}",
                    "order_id": f"eq.{ticket['order_id']}",
                },
            )
        )

    # Only fall back to scanning recent unlinked payments when the ticket did NOT
    # explicitly reference a specific order, payment, refund, checkout, or UTR/TXN ref.
    has_explicit_ref = bool(
        ticket.get("order_id")
        or ticket.get("payment_id")
        or understanding.get("extracted_order_number")
        or extracted_pay_ref
        or extracted_chk_ref
        or extracted_refund_ref
        or understanding.get("extracted_transaction_ref")
    )
    if not matched_payments and not has_explicit_ref:
        all_cust_payments = db.select(
            "payments",
            filters={"customer_id": f"eq.{customer_id}"},
            order="created_at.desc",
            limit=15,
        )
        extracted_amount = understanding.get("extracted_amount")
        if isinstance(extracted_amount, (int, float)):
            amount_matches = [
                p
                for p in all_cust_payments
                if abs(float(p["amount"]) - float(extracted_amount)) < 0.01
            ]
            # Prioritize orphan payments (order_id is None) when customer reports missing order
            orphan_first = sorted(
                amount_matches, key=lambda p: (0 if p.get("order_id") is None else 1)
            )
            _add(orphan_first)
        elif all_cust_payments:
            claim_text = f"{ticket.get('subject', '')} {ticket.get('description', '')}".lower()
            is_payment_or_missing_claim = any(
                k in claim_text
                for k in (
                    "pay",
                    "paid",
                    "refund",
                    "charg",
                    "deduct",
                    "debit",
                    "double",
                    "duplicate",
                    "money",
                    "upi",
                    "transaction",
                    "utr",
                    "missing",
                    "not showing",
                    "isn't showing",
                    "not created",
                    "didn't appear",
                    "did not appear",
                    "no order",
                    "no confirmation",
                )
            )
            if is_payment_or_missing_claim:
                orphans = [
                    p
                    for p in all_cust_payments
                    if p.get("status") == "succeeded" and p.get("order_id") is None
                ]
                if orphans:
                    _add(orphans[:3])
                elif any(w in claim_text for w in ("refund", "charged twice", "duplicate")):
                    _add(all_cust_payments[:2])
                else:
                    unlinked_other = [
                        p
                        for p in all_cust_payments
                        if p.get("status") in ("initiated", "pending", "failed")
                        and p.get("order_id") is None
                    ]
                    if unlinked_other:
                        _add(unlinked_other[:1])

    # Check duplicate payments sharing the same checkout_ref
    duplicate_siblings: list[dict[str, Any]] = []
    checked_refs: set[str] = set()
    for p in list(matched_payments):
        cref = p.get("checkout_ref")
        if cref and cref not in checked_refs:
            checked_refs.add(cref)
            siblings = db.select(
                "payments",
                filters={"customer_id": f"eq.{customer_id}", "checkout_ref": f"eq.{cref}"},
                order="created_at.asc",
            )
            succeeded_siblings = [s for s in siblings if s.get("status") == "succeeded"]
            if len(succeeded_siblings) >= 2:
                duplicate_siblings.extend(succeeded_siblings)
                _add(succeeded_siblings)

    return matched_payments, duplicate_siblings


def tool_investigate_orders(
    db: SupabaseClient,
    customer_id: str,
    ticket: dict[str, Any],
    understanding: dict[str, Any],
    payments: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Query orders and deliveries linked to ticket, payments, or extracted order number."""
    orders: list[dict[str, Any]] = []
    seen_order_ids: set[str] = set()

    def _add_order(row: dict[str, Any] | None) -> None:
        if row and row.get("customer_id") == customer_id and row["id"] not in seen_order_ids:
            seen_order_ids.add(row["id"])
            orders.append(row)

    if ticket.get("order_id"):
        _add_order(db.select_one("orders", filters={"id": f"eq.{ticket['order_id']}"}))

    extracted_ord = understanding.get("extracted_order_number")
    if extracted_ord:
        _add_order(
            db.select_one(
                "orders",
                filters={
                    "customer_id": f"eq.{customer_id}",
                    "order_number": f"eq.{extracted_ord}",
                },
            )
        )

    for p in payments:
        if p.get("order_id"):
            _add_order(db.select_one("orders", filters={"id": f"eq.{p['order_id']}"}))
        elif p.get("checkout_ref"):
            _add_order(
                db.select_one(
                    "orders",
                    filters={
                        "customer_id": f"eq.{customer_id}",
                        "checkout_ref": f"eq.{p['checkout_ref']}",
                    },
                )
            )

    deliveries: list[dict[str, Any]] = []
    for order in orders:
        delivery = db.select_one("deliveries", filters={"order_id": f"eq.{order['id']}"})
        if delivery:
            deliveries.append(delivery)

    return orders, deliveries


def tool_investigate_refunds(
    db: SupabaseClient, payments: list[dict[str, Any]], orders: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Query existing refunds tied to matched payments or orders."""
    refunds: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for p in payments:
        for r in db.select("refunds", filters={"payment_id": f"eq.{p['id']}"}):
            if r["id"] not in seen_ids:
                seen_ids.add(r["id"])
                refunds.append(r)
    for o in orders:
        for r in db.select("refunds", filters={"order_id": f"eq.{o['id']}"}):
            if r["id"] not in seen_ids:
                seen_ids.add(r["id"])
                refunds.append(r)
    return refunds


def tool_investigate_system_events(
    db: SupabaseClient,
    payments: list[dict[str, Any]],
    orders: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Query backend monitoring events (e.g., order_creation_failed) matching records."""
    events: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for p in payments:
        for evt in db.select("system_events", filters={"payment_id": f"eq.{p['id']}"}):
            if evt["id"] not in seen_ids:
                seen_ids.add(evt["id"])
                events.append(evt)
    for o in orders:
        for evt in db.select("system_events", filters={"order_id": f"eq.{o['id']}"}):
            if evt["id"] not in seen_ids:
                seen_ids.add(evt["id"])
                events.append(evt)
    return events


def tool_independent_verify_records(
    db: SupabaseClient,
    *,
    payment_id: str | None = None,
    order_id: str | None = None,
    refund_id: str | None = None,
) -> dict[str, Any]:
    """Freshly re-query backend records for independent validation (no shared cache)."""
    payment = (
        db.select_one("payments", filters={"id": f"eq.{payment_id}"})
        if payment_id
        else None
    )
    order = (
        db.select_one("orders", filters={"id": f"eq.{order_id}"})
        if order_id
        else None
    )
    refund = (
        db.select_one("refunds", filters={"id": f"eq.{refund_id}"})
        if refund_id
        else None
    )
    refunds_for_payment = (
        db.select("refunds", filters={"payment_id": f"eq.{payment_id}"})
        if payment_id
        else []
    )
    return {
        "payment": payment,
        "order": order,
        "refund": refund,
        "refunds_for_payment": refunds_for_payment,
    }

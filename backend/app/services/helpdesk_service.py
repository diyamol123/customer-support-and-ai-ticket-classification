"""Backend Customer Helpdesk service with strict customer-visibility safeguards.

Customers can submit complaints via chat, form, or simulated email, view their own
ticket history, and receive customer-safe status updates and replies.
Internal AI traces, agent names, embeddings, frustration signals, clusters, and
incidents are NEVER returned by any customer-facing function in this module.
"""

from datetime import datetime, timezone
import secrets
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status

from app.db.supabase_client import SupabaseClient
from app.orchestrator.orchestrator import ZendoraOrchestrator
from app.services.ecommerce_service import MOCK_PAYMENT_NOTICE, MOCK_REFUND_NOTICE
from app.services.ticket_evidence import (
    decode_message_evidence,
    encode_message_with_evidence,
    sanitize_attachments_list,
    sanitize_transaction_ref,
)

CUSTOMER_SAFE_RECEIVED_STATUS = "Your complaint has been received."
CUSTOMER_SAFE_RECEIVED_REPLY = (
    "Thank you for reaching out to Zendora Support. Your complaint has been logged "
    "under ticket {ticket_number} and is currently under review. You can check "
    "status updates and replies here anytime."
)


def _is_valid_uuid(value: str) -> bool:
    try:
        UUID(value)
        return True
    except ValueError:
        return False


def _gen_ticket_number() -> str:
    stamp = datetime.now(timezone.utc).strftime("%y%m%d%H%M%S")
    suffix = secrets.token_hex(2).upper()
    return f"ZND-TKT-{stamp}-{suffix}"


def _sanitize_message(
    row: dict[str, Any],
    products_cache: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    decoded = decode_message_evidence(row.get("message"))
    clean_text = decoded["message"]
    msg: dict[str, Any] = {
        "id": row["id"],
        "ticket_id": row["ticket_id"],
        "sender_type": row["sender_type"],
        "message": clean_text,
        "created_at": row["created_at"],
    }
    if decoded.get("attachments"):
        msg["attachments"] = decoded["attachments"]
    if decoded.get("transaction_reference"):
        msg["transaction_reference"] = decoded["transaction_reference"]
    if row.get("sender_type") == "support" and products_cache:
        from app.services.knowledge_assistant_service import (
            extract_recommended_products_from_text,
        )

        cards = extract_recommended_products_from_text(clean_text, products_cache)
        if cards:
            msg["recommended_products"] = cards
    return msg


def sanitize_ticket_for_customer(
    ticket: dict[str, Any],
    messages: list[dict[str, Any]] | None = None,
    products_cache: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Return ONLY customer-safe fields, stripping all internal AI/admin metadata."""
    visible_messages = [
        _sanitize_message(m, products_cache=products_cache)
        for m in (messages or [])
        if m.get("is_customer_visible", True) is True
    ]
    all_attachments: list[dict[str, Any]] = []
    latest_tx_ref: str | None = None
    for m in visible_messages:
        if m.get("transaction_reference"):
            latest_tx_ref = str(m["transaction_reference"])
        if m.get("attachments"):
            all_attachments.extend(m["attachments"])

    summary_obj = ticket.get("ai_summary") if isinstance(ticket.get("ai_summary"), dict) else {}
    pred_obj = (
        summary_obj.get("predictive_intelligence")
        if isinstance(summary_obj.get("predictive_intelligence"), dict)
        else {}
    )
    sla_obj = summary_obj.get("sla") if isinstance(summary_obj.get("sla"), dict) else {}
    complexity = str(pred_obj.get("resolution_complexity") or "standard")
    if complexity not in ("low", "medium", "high"):
        complexity = "medium" if ticket.get("priority") in ("high", "critical") else "low"

    attention_tier = (
        "Priority Specialist Review"
        if ticket.get("status") in ("escalated", "pending_approval") or complexity == "high"
        else "Active Verification"
        if complexity == "medium"
        else "Standard Queue"
    )
    guidance_note = (
        "Your request is under priority specialist review against your verified account records."
        if attention_tier == "Priority Specialist Review"
        else "Your request is resolved or verified using your order and payment records."
        if ticket.get("status") in ("resolved", "closed")
        else "We are verifying your request using your live order and payment records."
    )
    target_min = sla_obj.get("target_minutes")
    window_note = (
        f"Typical handling target: within {target_min} minutes"
        if isinstance(target_min, (int, float))
        else "Handled promptly based on priority"
    )

    result: dict[str, Any] = {
        "id": ticket["id"],
        "ticket_number": ticket["ticket_number"],
        "channel": ticket["channel"],
        "subject": ticket["subject"],
        "description": ticket["description"],
        "order_id": ticket.get("order_id"),
        "payment_id": ticket.get("payment_id"),
        "status": ticket["status"],
        "customer_safe_status": ticket.get(
            "customer_safe_status", CUSTOMER_SAFE_RECEIVED_STATUS
        ),
        "customer_safe_reply": ticket.get("customer_safe_reply"),
        "support_guidance": {
            "handling_complexity": complexity,
            "attention_tier": attention_tier,
            "handling_window": window_note,
            "guidance_note": guidance_note,
        },
        "created_at": ticket["created_at"],
        "updated_at": ticket.get("updated_at") or ticket["created_at"],
        "resolved_at": ticket.get("resolved_at"),
        "messages": visible_messages,
    }
    if latest_tx_ref:
        result["transaction_reference"] = latest_tx_ref
    if all_attachments:
        result["attachments"] = all_attachments
    return result


def _resolve_customer_order_and_payment(
    db: SupabaseClient,
    customer_id: str,
    order_id: str | None = None,
    payment_id: str | None = None,
    order_reference: str | None = None,
    transaction_reference: str | None = None,
) -> tuple[str | None, str | None]:
    """Verify ownership of supplied order/payment IDs or match reference text safely."""
    resolved_order_id: str | None = None
    resolved_payment_id: str | None = None

    if order_id:
        if not _is_valid_uuid(order_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid order_id format.",
            )
        order = db.select_one("orders", filters={"id": f"eq.{order_id}"})
        if not order:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Referenced order not found.",
            )
        if order["customer_id"] != customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only link your own orders to a support ticket.",
            )
        resolved_order_id = order["id"]

    if payment_id:
        if not _is_valid_uuid(payment_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid payment_id format.",
            )
        payment = db.select_one("payments", filters={"id": f"eq.{payment_id}"})
        if not payment:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Referenced payment not found.",
            )
        if payment["customer_id"] != customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only link your own payments to a support ticket.",
            )
        resolved_payment_id = payment["id"]
        if not resolved_order_id and payment.get("order_id"):
            resolved_order_id = payment["order_id"]

    ref_candidates: list[str] = []
    for raw in (order_reference, transaction_reference):
        if raw and raw.strip():
            candidate = raw.strip()
            if candidate not in ref_candidates:
                ref_candidates.append(candidate)

    for ref in ref_candidates:
        if not resolved_order_id:
            matched_order = db.select_one(
                "orders",
                filters={"customer_id": f"eq.{customer_id}", "order_number": f"eq.{ref}"},
            )
            if not matched_order:
                matched_order = db.select_one(
                    "orders",
                    filters={"customer_id": f"eq.{customer_id}", "checkout_ref": f"eq.{ref}"},
                )
            if matched_order:
                resolved_order_id = matched_order["id"]

        if not resolved_payment_id:
            matched_payment = db.select_one(
                "payments",
                filters={"customer_id": f"eq.{customer_id}", "payment_ref": f"eq.{ref}"},
            )
            if not matched_payment:
                checkout_payments = db.select(
                    "payments",
                    filters={"customer_id": f"eq.{customer_id}", "checkout_ref": f"eq.{ref}"},
                    order="created_at.desc",
                )
                if checkout_payments:
                    unlinked = [p for p in checkout_payments if not p.get("order_id")]
                    matched_payment = unlinked[0] if unlinked else checkout_payments[0]
            if matched_payment:
                resolved_payment_id = matched_payment["id"]
                if not resolved_order_id and matched_payment.get("order_id"):
                    resolved_order_id = matched_payment["order_id"]

        if not resolved_payment_id or not resolved_order_id:
            matched_refund = db.select_one(
                "refunds",
                filters={"customer_id": f"eq.{customer_id}", "refund_ref": f"eq.{ref}"},
            )
            if matched_refund:
                if not resolved_payment_id and matched_refund.get("payment_id"):
                    resolved_payment_id = matched_refund["payment_id"]
                if not resolved_order_id and matched_refund.get("order_id"):
                    resolved_order_id = matched_refund["order_id"]

    return resolved_order_id, resolved_payment_id


def get_customer_helpdesk_context(
    db: SupabaseClient, customer_id: str
) -> dict[str, Any]:
    """Return customer's own recent orders, payments, and refunds for Helpdesk context."""
    orders = db.select(
        "orders",
        columns="id,order_number,total_amount,status,created_at",
        filters={"customer_id": f"eq.{customer_id}"},
        order="created_at.desc",
        limit=10,
    )
    payments = db.select(
        "payments",
        columns="id,payment_ref,order_id,checkout_ref,amount,currency,payment_method,status,is_mock,created_at",
        filters={"customer_id": f"eq.{customer_id}"},
        order="created_at.desc",
        limit=15,
    )
    for p in payments:
        p["mock_notice"] = MOCK_PAYMENT_NOTICE

    refunds = db.select(
        "refunds",
        columns="id,refund_ref,payment_id,order_id,amount,currency,reason,status,is_mock,created_at,completed_at",
        filters={"customer_id": f"eq.{customer_id}"},
        order="created_at.desc",
        limit=10,
    )
    for r in refunds:
        r["mock_notice"] = MOCK_REFUND_NOTICE

    return {
        "orders": orders,
        "payments": payments,
        "refunds": refunds,
    }


def create_customer_ticket(
    db: SupabaseClient,
    customer_id: str,
    channel: str,
    subject: str,
    message: str,
    order_id: str | None = None,
    payment_id: str | None = None,
    order_reference: str | None = None,
    sender_email: str | None = None,
    transaction_reference: str | None = None,
    attachments: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Create a persistent support ticket through the unified Zendora ticket pipeline."""
    clean_tx_ref = sanitize_transaction_ref(transaction_reference)
    try:
        clean_attachments = sanitize_attachments_list(attachments)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    resolved_order_id, resolved_payment_id = _resolve_customer_order_and_payment(
        db,
        customer_id=customer_id,
        order_id=order_id,
        payment_id=payment_id,
        order_reference=order_reference,
        transaction_reference=clean_tx_ref,
    )

    ticket_number = _gen_ticket_number()
    safe_reply = CUSTOMER_SAFE_RECEIVED_REPLY.format(ticket_number=ticket_number)

    clean_description = message.strip()
    if channel == "email_sim" and sender_email:
        ref_note = f" | Ref: {order_reference.strip()}" if order_reference and order_reference.strip() else ""
        clean_description = f"[Email from: {sender_email.strip()}{ref_note}]\n{clean_description}"

    evidence_notes: list[str] = []
    if clean_tx_ref and (not order_reference or clean_tx_ref != order_reference.strip()):
        evidence_notes.append(f"[Transaction / Refund Ref: {clean_tx_ref}]")
    if clean_attachments:
        att_names = ", ".join(a["name"] for a in clean_attachments)
        evidence_notes.append(f"[Attached screenshot(s): {att_names}]")

    full_ticket_description = (
        f"{clean_description}\n{' '.join(evidence_notes)}"
        if evidence_notes
        else clean_description
    )
    stored_customer_msg = encode_message_with_evidence(
        clean_description,
        transaction_reference=clean_tx_ref,
        attachments=clean_attachments,
    )

    inserted_tickets = db.insert(
        "tickets",
        {
            "ticket_number": ticket_number,
            "customer_id": customer_id,
            "order_id": resolved_order_id,
            "payment_id": resolved_payment_id,
            "channel": channel,
            "subject": subject.strip(),
            "description": full_ticket_description,
            "status": "open",
            "customer_safe_status": CUSTOMER_SAFE_RECEIVED_STATUS,
            "customer_safe_reply": safe_reply,
        },
    )
    ticket = inserted_tickets[0]

    msg_rows = db.insert(
        "ticket_messages",
        [
            {
                "ticket_id": ticket["id"],
                "sender_type": "customer",
                "message": stored_customer_msg,
                "is_customer_visible": True,
            },
            {
                "ticket_id": ticket["id"],
                "sender_type": "support",
                "message": safe_reply,
                "is_customer_visible": True,
            },
        ],
    )

    # Trigger Zendora's single AI Orchestrator safely in the backend.
    # Customer still only receives sanitized safe fields.
    try:
        orch_res = ZendoraOrchestrator().process_ticket(
            db,
            ticket["id"],
            ticket_obj=ticket,
            trigger_source=f"helpdesk:{channel}",
        )
        updated_ticket = orch_res.get("ticket") or ticket
        if orch_res.get("status") in (
            "escalated",
            "resolved",
            "pending_approval",
            "awaiting_customer",
        ):
            msgs = db.select(
                "ticket_messages",
                filters={"ticket_id": f"eq.{ticket['id']}", "is_customer_visible": "eq.true"},
                order="created_at.asc",
            )
            products_cache = _load_products_if_referenced(db, msgs)
            return sanitize_ticket_for_customer(
                updated_ticket, msgs, products_cache=products_cache
            )
        return sanitize_ticket_for_customer(updated_ticket, msg_rows)
    except Exception:
        # Never block ticket creation if orchestrator hits an unexpected infra error.
        fallback_ticket = {
            **ticket,
            "customer_safe_status": (
                "Your request has been logged safely with Zendora Support."
            ),
            "customer_safe_reply": (
                f"Thank you for contacting Zendora Support. Your request is safely logged "
                f"under ticket {ticket_number} via our backup support handler while primary review "
                "completes — we will post an update here shortly."
            ),
        }
        return sanitize_ticket_for_customer(fallback_ticket, msg_rows)


def _load_products_if_referenced(
    db: SupabaseClient, messages: list[dict[str, Any]]
) -> list[dict[str, Any]] | None:
    """Only query catalog products when a visible support message mentions a product/SKU."""
    needs_catalog = any(
        m.get("sender_type") == "support"
        and m.get("is_customer_visible", True) is True
        and (
            "znd-sku-" in str(m.get("message") or "").lower()
            or "zendora " in str(m.get("message") or "").lower()
        )
        for m in messages
    )
    if not needs_catalog:
        return None
    try:
        return db.select("products", order="sku.asc")
    except Exception:
        return None


def list_customer_tickets(
    db: SupabaseClient, customer_id: str
) -> list[dict[str, Any]]:
    """Return customer-safe ticket history strictly for the authenticated customer."""
    tickets = db.select(
        "tickets",
        filters={"customer_id": f"eq.{customer_id}"},
        order="created_at.desc",
    )
    if not tickets:
        return []

    ticket_ids = [str(t["id"]) for t in tickets if t.get("id")]
    msgs_by_ticket: dict[str, list[dict[str, Any]]] = {tid: [] for tid in ticket_ids}
    # Batch message fetch in chunks of 50 to eliminate 30+ serial N+1 round-trips
    for start in range(0, len(ticket_ids), 50):
        chunk = ticket_ids[start : start + 50]
        try:
            batch_msgs = db.select(
                "ticket_messages",
                filters={
                    "ticket_id": f"in.({','.join(chunk)})",
                    "is_customer_visible": "eq.true",
                },
                order="created_at.asc",
            )
            for m in batch_msgs:
                tid = str(m.get("ticket_id") or "")
                if tid in msgs_by_ticket:
                    msgs_by_ticket[tid].append(m)
        except Exception:
            for tid in chunk:
                msgs_by_ticket[tid] = db.select(
                    "ticket_messages",
                    filters={"ticket_id": f"eq.{tid}", "is_customer_visible": "eq.true"},
                    order="created_at.asc",
                )

    products_cache: list[dict[str, Any]] | None = None
    loaded_products = False
    results: list[dict[str, Any]] = []
    for ticket in tickets:
        msgs = msgs_by_ticket.get(str(ticket["id"]), [])
        if not loaded_products:
            maybe = _load_products_if_referenced(db, msgs)
            if maybe is not None:
                products_cache = maybe
                loaded_products = True
        results.append(
            sanitize_ticket_for_customer(ticket, msgs, products_cache=products_cache)
        )
    return results


def get_customer_ticket(
    db: SupabaseClient, customer_id: str, ticket_id: str
) -> dict[str, Any]:
    """Return one customer-safe ticket if and only if owned by the current customer."""
    if not _is_valid_uuid(ticket_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid ticket ID.",
        )

    ticket = db.select_one("tickets", filters={"id": f"eq.{ticket_id}"})
    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Support ticket not found.",
        )
    if ticket["customer_id"] != customer_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: you can only view your own support tickets.",
        )

    msgs = db.select(
        "ticket_messages",
        filters={"ticket_id": f"eq.{ticket['id']}", "is_customer_visible": "eq.true"},
        order="created_at.asc",
    )
    products_cache = _load_products_if_referenced(db, msgs)
    return sanitize_ticket_for_customer(ticket, msgs, products_cache=products_cache)


def add_customer_ticket_message(
    db: SupabaseClient,
    customer_id: str,
    ticket_id: str,
    message: str,
    transaction_reference: str | None = None,
    attachments: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Append a customer follow-up message and generate a contextual customer-safe assistant reply."""
    from app.services.knowledge_assistant_service import generate_followup_assistant_reply

    clean_tx_ref = sanitize_transaction_ref(transaction_reference)
    try:
        clean_attachments = sanitize_attachments_list(attachments)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    ticket_row = db.select_one("tickets", filters={"id": f"eq.{ticket_id}"})
    ticket = get_customer_ticket(db, customer_id, ticket_id)
    prior_messages = list(ticket.get("messages") or [])
    cleaned_msg = message.strip()
    if not cleaned_msg:
        if clean_attachments and clean_tx_ref:
            cleaned_msg = f"Attached screenshot(s) with transaction/refund reference {clean_tx_ref}."
        elif clean_attachments:
            cleaned_msg = "Attached payment/order screenshot(s) for review."
        elif clean_tx_ref:
            cleaned_msg = f"Shared transaction/refund reference: {clean_tx_ref}"

    if clean_tx_ref and (not ticket.get("order_id") or not ticket.get("payment_id")):
        matched_ord, matched_pay = _resolve_customer_order_and_payment(
            db,
            customer_id=customer_id,
            transaction_reference=clean_tx_ref,
        )
        updates: dict[str, Any] = {}
        if matched_ord and not ticket.get("order_id"):
            updates["order_id"] = matched_ord
        if matched_pay and not ticket.get("payment_id"):
            updates["payment_id"] = matched_pay
        if updates:
            try:
                db.update("tickets", filters={"id": f"eq.{ticket['id']}"}, payload=updates)
            except Exception:
                pass

    stored_followup = encode_message_with_evidence(
        cleaned_msg,
        transaction_reference=clean_tx_ref,
        attachments=clean_attachments,
    )

    db.insert(
        "ticket_messages",
        {
            "ticket_id": ticket["id"],
            "sender_type": "customer",
            "message": stored_followup,
            "is_customer_visible": True,
        },
    )

    assistant_prompt = cleaned_msg
    if clean_tx_ref or clean_attachments:
        extra_bits: list[str] = []
        if clean_tx_ref:
            extra_bits.append(f"[Transaction / Refund Ref: {clean_tx_ref}]")
        if clean_attachments:
            extra_bits.append(
                f"[Attached screenshot(s): {', '.join(a['name'] for a in clean_attachments)}]"
            )
        assistant_prompt = f"{cleaned_msg}\n{' '.join(extra_bits)}"

    try:
        assistant_reply = generate_followup_assistant_reply(
            db,
            customer_id=customer_id,
            ticket={**ticket, "category": ticket_row.get("category") if ticket_row else None},
            customer_message=assistant_prompt,
            prior_messages=prior_messages,
        )
        if assistant_reply:
            db.insert(
                "ticket_messages",
                {
                    "ticket_id": ticket["id"],
                    "sender_type": "support",
                    "message": assistant_reply,
                    "is_customer_visible": True,
                },
            )
    except Exception:
        fallback_msg = (
            f"Thank you for your follow-up! Your message is safely saved under ticket {ticket['ticket_number']} "
            "via our backup support handler while live verification completes — we will update you shortly."
        )
        try:
            db.insert(
                "ticket_messages",
                {
                    "ticket_id": ticket["id"],
                    "sender_type": "support",
                    "message": fallback_msg,
                    "is_customer_visible": True,
                },
            )
        except Exception:
            pass

    return get_customer_ticket(db, customer_id, ticket_id)


def get_customer_privacy_preferences(db: SupabaseClient, customer_id: str) -> dict[str, Any]:
    """Return strictly customer-scoped communication & memory retention settings."""
    from app.services.intelligence_service import get_customer_memory_prefs

    prefs = get_customer_memory_prefs(db, customer_id)
    return {
        "communication_preference": prefs["communication_preference"],
        "retention_opt_out": prefs["retention_opt_out"],
        "updated_at": prefs.get("updated_at"),
    }


def update_customer_privacy_preferences(
    db: SupabaseClient,
    *,
    customer_id: str,
    customer_email: str,
    communication_preference: str | None = None,
    retention_opt_out: bool | None = None,
) -> dict[str, Any]:
    """Allow authenticated customers to manage their own memory retention & communication preference."""
    from app.services.intelligence_service import update_customer_memory_prefs

    updated = update_customer_memory_prefs(
        db,
        customer_id,
        communication_preference=communication_preference,
        retention_opt_out=retention_opt_out,
        updated_by=f"customer:{customer_email}",
    )
    return {
        "communication_preference": updated["communication_preference"],
        "retention_opt_out": updated["retention_opt_out"],
        "updated_at": updated.get("updated_at"),
    }

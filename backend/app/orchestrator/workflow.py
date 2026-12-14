"""Ticket status workflow and safe customer-facing update helpers."""

from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, status

from app.db.supabase_client import SupabaseClient
from app.orchestrator.contracts import ALLOWED_STATUS_TRANSITIONS


def transition_ticket_status(
    db: SupabaseClient,
    ticket: dict[str, Any],
    target_status: str,
    *,
    customer_safe_status: str | None = None,
    customer_safe_reply: str | None = None,
    internal_fields: dict[str, Any] | None = None,
    append_support_message: bool = False,
) -> dict[str, Any]:
    """Validate and persist a ticket status transition in Supabase."""
    current_status = ticket["status"]
    if target_status != current_status:
        allowed = ALLOWED_STATUS_TRANSITIONS.get(current_status, set())
        if target_status not in allowed:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Invalid ticket status transition: '{current_status}' -> '{target_status}'.",
            )

    update_payload: dict[str, Any] = {"status": target_status}
    if customer_safe_status is not None:
        update_payload["customer_safe_status"] = customer_safe_status
    if customer_safe_reply is not None:
        update_payload["customer_safe_reply"] = customer_safe_reply
    if target_status in ("resolved", "closed") and not ticket.get("resolved_at"):
        update_payload["resolved_at"] = datetime.now(timezone.utc).isoformat()
    if internal_fields:
        update_payload.update(internal_fields)

    updated = db.update(
        "tickets",
        filters={"id": f"eq.{ticket['id']}"},
        payload=update_payload,
    )
    updated_ticket = updated[0] if updated else {**ticket, **update_payload}

    if append_support_message and customer_safe_reply:
        db.insert(
            "ticket_messages",
            {
                "ticket_id": ticket["id"],
                "sender_type": "support",
                "message": customer_safe_reply,
                "is_customer_visible": True,
            },
        )

    return updated_ticket

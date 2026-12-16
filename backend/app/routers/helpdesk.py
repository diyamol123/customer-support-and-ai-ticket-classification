"""Customer-facing Integrated Zendora Helpdesk API endpoints.

All endpoints enforce customer authentication and strict customer-safe responses.
Internal AI processing, agent names, reasoning traces, clusters, and incidents
are never exposed here.
"""

from fastapi import APIRouter, Depends, status

from app.core.security import AuthenticatedActor, get_current_customer
from app.db.supabase_client import SupabaseClient
from app.dependencies import get_db
from app.schemas.helpdesk import (
    CreateHelpdeskTicketRequest,
    CustomerPrivacyUpdateRequest,
    SimulatedEmailRequest,
    TicketFollowupMessageRequest,
)
from app.services import helpdesk_service

router = APIRouter(prefix="/api/helpdesk", tags=["Customer Helpdesk"])


@router.get("/context")
def get_helpdesk_context(
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Return customer's own orders, payments, and refunds for quick Helpdesk context."""
    return helpdesk_service.get_customer_helpdesk_context(db, customer.id)


@router.get("/tickets")
def list_tickets(
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """List the authenticated customer's support tickets (customer-safe fields only)."""
    tickets = helpdesk_service.list_customer_tickets(db, customer.id)
    return {"tickets": tickets, "count": len(tickets)}


@router.post("/tickets", status_code=status.HTTP_201_CREATED)
def create_ticket(
    payload: CreateHelpdeskTicketRequest,
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Submit a customer complaint through chat or complaint form."""
    ticket = helpdesk_service.create_customer_ticket(
        db,
        customer_id=customer.id,
        channel=payload.channel,
        subject=payload.subject,
        message=payload.message,
        order_id=payload.order_id,
        payment_id=payload.payment_id,
        order_reference=payload.order_reference,
        transaction_reference=payload.transaction_reference,
        attachments=[a.model_dump() for a in payload.attachments],
    )
    return {"ticket": ticket}


@router.get("/privacy")
def get_privacy_preferences(
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Read authenticated customer's own communication & memory retention preferences."""
    return helpdesk_service.get_customer_privacy_preferences(db, customer.id)


@router.patch("/privacy")
def update_privacy_preferences(
    payload: CustomerPrivacyUpdateRequest,
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Allow authenticated customer to manage communication preference & retention opt-out."""
    return helpdesk_service.update_customer_privacy_preferences(
        db,
        customer_id=customer.id,
        customer_email=customer.email,
        communication_preference=payload.communication_preference,
        retention_opt_out=payload.retention_opt_out,
    )


@router.post("/email", status_code=status.HTTP_201_CREATED)
def submit_simulated_email(
    payload: SimulatedEmailRequest,
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Submit a simulated email complaint through the unified backend ticket pipeline."""
    ticket = helpdesk_service.create_customer_ticket(
        db,
        customer_id=customer.id,
        channel="email_sim",
        subject=payload.subject,
        message=payload.message,
        order_reference=payload.order_reference,
        sender_email=payload.sender_email,
        transaction_reference=payload.transaction_reference,
        attachments=[a.model_dump() for a in payload.attachments],
    )
    return {"ticket": ticket}


@router.get("/privacy")
def get_privacy_preferences(
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Read authenticated customer's own communication & memory retention preferences."""
    return helpdesk_service.get_customer_privacy_preferences(db, customer.id)


@router.patch("/privacy")
def update_privacy_preferences(
    payload: CustomerPrivacyUpdateRequest,
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Allow authenticated customer to manage communication preference & retention opt-out."""
    return helpdesk_service.update_customer_privacy_preferences(
        db,
        customer_id=customer.id,
        customer_email=customer.email,
        communication_preference=payload.communication_preference,
        retention_opt_out=payload.retention_opt_out,
    )


@router.get("/tickets/{ticket_id}")
def get_ticket(
    ticket_id: str,
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Fetch a single support ticket owned by the authenticated customer."""
    return {"ticket": helpdesk_service.get_customer_ticket(db, customer.id, ticket_id)}


@router.post("/tickets/{ticket_id}/messages", status_code=status.HTTP_201_CREATED)
def add_ticket_message(
    ticket_id: str,
    payload: TicketFollowupMessageRequest,
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Post a follow-up customer message on an existing ticket."""
    ticket = helpdesk_service.add_customer_ticket_message(
        db,
        customer_id=customer.id,
        ticket_id=ticket_id,
        message=payload.message,
        transaction_reference=payload.transaction_reference,
        attachments=[a.model_dump() for a in payload.attachments],
    )
    return {"ticket": ticket}


@router.get("/privacy")
def get_privacy_preferences(
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Read authenticated customer's own communication & memory retention preferences."""
    return helpdesk_service.get_customer_privacy_preferences(db, customer.id)


@router.patch("/privacy")
def update_privacy_preferences(
    payload: CustomerPrivacyUpdateRequest,
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Allow authenticated customer to manage communication preference & retention opt-out."""
    return helpdesk_service.update_customer_privacy_preferences(
        db,
        customer_id=customer.id,
        customer_email=customer.email,
        communication_preference=payload.communication_preference,
        retention_opt_out=payload.retention_opt_out,
    )

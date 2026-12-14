"""Checkout, mock payment, order management, delivery tracking, and refund endpoints."""

from fastapi import APIRouter, Depends

from app.core.security import AuthenticatedActor, get_current_customer
from app.db.supabase_client import SupabaseClient
from app.dependencies import get_db
from app.schemas.ecommerce import CheckoutRequest, OrderCancelRequest
from app.services import ecommerce_service

router = APIRouter(prefix="/api", tags=["E-Commerce & Mock Payments"])


@router.post("/checkout")
def checkout(
    payload: CheckoutRequest,
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Execute backend cart validation, mock payment simulation, and order creation."""
    return ecommerce_service.execute_checkout(db, customer.id, payload)


@router.get("/orders")
def list_orders(
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """List only the authenticated customer's orders."""
    orders = ecommerce_service.list_customer_orders(db, customer.id)
    return {"orders": orders, "count": len(orders)}


@router.get("/orders/{order_id}")
def get_order(
    order_id: str,
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Get a single order belonging to the authenticated customer."""
    return {"order": ecommerce_service.get_customer_order(db, customer.id, order_id)}


@router.get("/orders/{order_id}/tracking")
def get_order_tracking(
    order_id: str,
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Get delivery tracking details for an order belonging to the authenticated customer."""
    return ecommerce_service.get_order_tracking(db, customer.id, order_id)


@router.post("/orders/{order_id}/cancel")
def cancel_order(
    order_id: str,
    payload: OrderCancelRequest,
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Cancel an eligible customer order and create an idempotent pending mock refund."""
    return ecommerce_service.cancel_customer_order(
        db, customer.id, order_id, payload.reason
    )


@router.get("/payments")
def list_payments(
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """List mock payment records strictly for the authenticated customer."""
    payments = ecommerce_service.list_customer_payments(db, customer.id)
    return {"payments": payments, "count": len(payments)}


@router.get("/refunds")
def list_refunds(
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """List simulated refund records strictly for the authenticated customer."""
    refunds = ecommerce_service.list_customer_refunds(db, customer.id)
    return {"refunds": refunds, "count": len(refunds)}


@router.get("/demo/scenarios")
def list_demo_scenarios() -> dict[str, object]:
    """Return the deterministic Milestone 2 demo scenarios for testing and presentation."""
    return {
        "scenarios": ecommerce_service.DEMO_SCENARIOS_CATALOG,
        "demo_accounts_note": "Seeded customer accounts use password 'demo1234' (e.g., aarav@zendora.demo, diya@zendora.demo, rohan@zendora.demo).",
    }

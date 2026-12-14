"""Customer cart management and backend cart validation endpoints."""

from fastapi import APIRouter, Depends

from app.core.security import AuthenticatedActor, get_current_customer
from app.db.supabase_client import SupabaseClient
from app.dependencies import get_db
from app.schemas.ecommerce import CartItemAddRequest, CartItemUpdateRequest
from app.services import ecommerce_service

router = APIRouter(prefix="/api/cart", tags=["Cart"])


@router.get("")
def get_cart(
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Return the authenticated customer's cart with authoritative backend totals."""
    return ecommerce_service.get_and_validate_cart(db, customer.id)


@router.post("/items")
def add_cart_item(
    payload: CartItemAddRequest,
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Add a product to the authenticated customer's cart."""
    return ecommerce_service.add_to_cart(
        db,
        customer_id=customer.id,
        product_id=payload.product_id,
        quantity=payload.quantity,
    )


@router.patch("/items/{item_id}")
def update_cart_item(
    item_id: str,
    payload: CartItemUpdateRequest,
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Update quantity of an item in the authenticated customer's cart."""
    return ecommerce_service.update_cart_item(
        db,
        customer_id=customer.id,
        item_id=item_id,
        quantity=payload.quantity,
    )


@router.delete("/items/{item_id}")
def delete_cart_item(
    item_id: str,
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Remove an item from the authenticated customer's cart."""
    return ecommerce_service.remove_cart_item(
        db,
        customer_id=customer.id,
        item_id=item_id,
    )


@router.post("/validate")
def validate_cart(
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Validate cart contents, active status, stock, and totals on the backend."""
    return ecommerce_service.get_and_validate_cart(db, customer.id)

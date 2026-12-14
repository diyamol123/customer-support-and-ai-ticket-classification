"""Public Zendora product catalog and category endpoints."""

from fastapi import APIRouter, Depends, Query

from app.db.supabase_client import SupabaseClient
from app.dependencies import get_db
from app.services import ecommerce_service

router = APIRouter(prefix="/api", tags=["Catalog"])


@router.get("/categories")
def get_categories(db: SupabaseClient = Depends(get_db)) -> dict[str, object]:
    """List all product categories."""
    categories = ecommerce_service.list_categories(db)
    return {"categories": categories, "count": len(categories)}


@router.get("/products")
def get_products(
    category: str | None = Query(default=None, description="Category slug filter"),
    search: str | None = Query(default=None, description="Search by name, description, or SKU"),
    in_stock: bool = Query(default=False, description="Only return products with stock > 0"),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Browse and search Zendora products."""
    products = ecommerce_service.list_products(
        db,
        category_slug=category,
        search=search,
        in_stock=in_stock,
    )
    return {"products": products, "count": len(products)}


@router.get("/products/{product_id_or_slug}")
def get_product_detail(
    product_id_or_slug: str,
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Return full product details by product UUID or slug."""
    return {"product": ecommerce_service.get_product(db, product_id_or_slug)}

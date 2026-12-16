"""Zendora FastAPI entrypoint — Milestone 2 E-Commerce & Mock Payment APIs."""

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import httpx

from app.core.config import get_settings
from app.db.supabase_client import SupabaseClient, SupabaseConfigError, SupabaseQueryError
from app.dependencies import get_db
from app.routers import admin_workflow, auth, cart, catalog, ecommerce, helpdesk, platform_api

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="Zendora — AI-Powered E-Commerce Platform & Intelligent Helpdesk API",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_origin_regex=settings.cors_origin_regex or None,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(catalog.router)
app.include_router(cart.router)
app.include_router(ecommerce.router)
app.include_router(helpdesk.router)
app.include_router(admin_workflow.router)
app.include_router(platform_api.router)


@app.exception_handler(SupabaseConfigError)
@app.exception_handler(SupabaseQueryError)
@app.exception_handler(httpx.HTTPError)
async def backend_service_unavailable_handler(
    _request: Request, _exc: Exception
) -> JSONResponse:
    """Return a clean customer-safe 503 response when DB or downstream network fails."""
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "detail": "Zendora services are temporarily unavailable. Please try again in a moment.",
            "service_status": "degraded",
        },
    )


@app.get("/")
def root() -> dict[str, str]:
    """Basic API discovery endpoint."""
    return {
        "platform": "Zendora",
        "service": settings.app_name,
        "milestone": "12 - Final Polish & Demo Readiness",
        "docs": "/docs",
        "health": "/health",
        "db_health": "/health/db",
    }


@app.get("/health")
def health() -> dict[str, object]:
    """Verify the FastAPI server is running."""
    return {
        "status": "ok",
        "platform": "Zendora",
        "environment": settings.app_env,
        "supabase_configured": settings.supabase_configured,
    }


@app.get("/health/db")
def health_db(db: SupabaseClient = Depends(get_db)) -> dict[str, object]:
    """Verify live connectivity to Supabase Hosted PostgreSQL and check seeded tables."""
    try:
        table_counts = db.verify_foundation()
        sample_products = db.select(
            "products",
            columns="sku,name,price",
            order="sku.asc",
            limit=3,
        )
    except SupabaseQueryError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Supabase query failed. Did you run database/01_schema.sql and 02_seed.sql? Error: {exc}",
        ) from exc

    return {
        "status": "connected",
        "database": "Supabase Hosted PostgreSQL",
        "table_counts": table_counts,
        "sample_products": sample_products,
    }

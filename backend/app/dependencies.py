"""Shared FastAPI dependencies for Zendora routers."""

from fastapi import HTTPException, status

from app.db.supabase_client import SupabaseClient, SupabaseConfigError, get_supabase_client


def get_db() -> SupabaseClient:
    """Provide a configured SupabaseClient or return 503 if .env is incomplete."""
    try:
        return get_supabase_client()
    except SupabaseConfigError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

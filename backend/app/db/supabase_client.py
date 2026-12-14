"""Supabase Hosted PostgreSQL REST & RPC client wrapper.

Uses Supabase's PostgREST HTTPS API with the backend-only SERVICE_ROLE_KEY so:
1. All DB reads/writes work over standard HTTPS (port 443) without firewall issues.
2. Row Level Security (RLS) blocks direct browser anon access while the backend
   enforces customer/admin authorization explicitly.
"""

from functools import lru_cache
from typing import Any
import httpx

from app.core.config import Settings, get_settings, normalize_supabase_url


class SupabaseConfigError(RuntimeError):
    """Raised when Supabase URL or service-role key is missing or invalid."""


class SupabaseQueryError(RuntimeError):
    """Raised when Supabase returns a non-success HTTP response."""


class SupabaseClient:
    """Thin, transparent client for Zendora's Supabase PostgreSQL database."""

    def __init__(self, settings: Settings | None = None, transport: httpx.BaseTransport | None = None):
        self.settings = settings or get_settings()
        if not self.settings.supabase_configured:
            raise SupabaseConfigError(
                "Supabase is not configured. Copy backend/.env.example to backend/.env "
                "and set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY."
            )

        key = self.settings.supabase_service_role_key.strip()
        project_url = normalize_supabase_url(self.settings.supabase_url)
        self.base_url = f"{project_url}/rest/v1"
        self.headers = {
            "apikey": key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        # Legacy JWT service_role keys use Authorization: Bearer; new sb_secret_ keys
        # are not JWTs and must be sent only in the apikey header.
        if not key.startswith("sb_secret_"):
            self.headers["Authorization"] = f"Bearer {key}"
        self._transport = transport
        # Persistent connection pool reuses Keep-Alive TLS sockets across queries.
        self._http = httpx.Client(
            base_url=self.base_url,
            headers=self.headers,
            timeout=20.0,
            limits=httpx.Limits(max_keepalive_connections=20, max_connections=50),
            transport=self._transport,
        )

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        json_body: Any = None,
        extra_headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        return self._http.request(
            method,
            path,
            params=params,
            json=json_body,
            headers=extra_headers,
        )

    def select(
        self,
        table: str,
        columns: str = "*",
        filters: dict[str, str] | None = None,
        order: str | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        """Query rows from a Supabase table using PostgREST filter syntax."""
        params: dict[str, str] = {"select": columns}
        if filters:
            params.update(filters)
        if order:
            params["order"] = order
        if limit is not None:
            params["limit"] = str(limit)

        response = self._request("GET", f"/{table}", params=params)

        if response.status_code >= 400:
            raise SupabaseQueryError(
                f"SELECT on '{table}' failed ({response.status_code}): {response.text}"
            )
        return response.json()

    def count(self, table: str, filters: dict[str, str] | None = None) -> int:
        """Return exact row count for a table without assuming an 'id' column."""
        params: dict[str, str] = {"select": "*", "limit": "1"}
        if filters:
            params.update(filters)

        response = self._request(
            "GET",
            f"/{table}",
            params=params,
            extra_headers={"Prefer": "count=exact"},
        )

        if response.status_code >= 400:
            raise SupabaseQueryError(
                f"COUNT on '{table}' failed ({response.status_code}): {response.text}"
            )

        content_range = response.headers.get("content-range", "")
        if "/" in content_range:
            total = content_range.split("/")[-1]
            if total.isdigit():
                return int(total)
        return len(response.json())

    def insert(self, table: str, payload: dict[str, Any] | list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Insert one or more rows and return the inserted records."""
        response = self._request(
            "POST",
            f"/{table}",
            json_body=payload,
            extra_headers={"Prefer": "return=representation"},
        )

        if response.status_code >= 400:
            raise SupabaseQueryError(
                f"INSERT on '{table}' failed ({response.status_code}): {response.text}"
            )
        return response.json()

    def update(
        self,
        table: str,
        filters: dict[str, str],
        payload: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """Update rows matching filters and return updated records."""
        response = self._request(
            "PATCH",
            f"/{table}",
            params=filters,
            json_body=payload,
            extra_headers={"Prefer": "return=representation"},
        )

        if response.status_code >= 400:
            raise SupabaseQueryError(
                f"UPDATE on '{table}' failed ({response.status_code}): {response.text}"
            )
        return response.json()

    def select_one(
        self,
        table: str,
        columns: str = "*",
        filters: dict[str, str] | None = None,
    ) -> dict[str, Any] | None:
        """Return the first matching row from a table, or None if not found."""
        rows = self.select(table, columns=columns, filters=filters, limit=1)
        return rows[0] if rows else None

    def delete(self, table: str, filters: dict[str, str]) -> list[dict[str, Any]]:
        """Delete rows matching filters and return deleted records."""
        if not filters:
            raise ValueError("DELETE requires at least one filter to prevent wiping a table.")
        response = self._request(
            "DELETE",
            f"/{table}",
            params=filters,
            extra_headers={"Prefer": "return=representation"},
        )

        if response.status_code >= 400:
            raise SupabaseQueryError(
                f"DELETE on '{table}' failed ({response.status_code}): {response.text}"
            )
        return response.json()

    def verify_foundation(self) -> dict[str, int]:
        """Verify core Milestone 1 tables exist and return current row counts."""
        tables = [
            "system_config",
            "categories",
            "products",
            "customers",
            "admin_users",
            "policies",
            "orders",
            "payments",
            "deliveries",
            "refunds",
            "system_events",
        ]
        return {table: self.count(table) for table in tables}


@lru_cache(maxsize=1)
def get_supabase_client() -> SupabaseClient:
    """FastAPI dependency helper returning a pooled persistent SupabaseClient."""
    return SupabaseClient(get_settings())

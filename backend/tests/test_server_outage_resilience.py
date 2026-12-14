"""Tests for system server outage notices, 503 handling, and helpdesk fallback workflows."""

import json
from typing import Any
import httpx
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.security import hash_password
from app.db.supabase_client import SupabaseClient
from app.dependencies import get_db
from app.main import app
from app.services import helpdesk_service


class OutageMockStore:
    """In-memory store capable of simulating Supabase/infrastructure failures mid-workflow."""

    def __init__(self) -> None:
        self.aarav_id = "30000000-0000-4000-8000-000000000001"
        self.fail_tables: set[str] = set()
        self.fail_events_insert = False
        self.raise_connect_error_tables: set[str] = set()
        self.tables: dict[str, list[dict[str, Any]]] = {
            "customers": [
                {
                    "id": self.aarav_id,
                    "full_name": "Aarav Menon",
                    "email": "aarav@zendora.demo",
                    "password_hash": hash_password("demo1234"),
                }
            ],
            "products": [
                {
                    "id": "20000000-0000-4000-8000-000000000001",
                    "sku": "ZND-SKU-001",
                    "name": "Zendora Pulse Wireless Headphones",
                    "price": 450.0,
                    "stock_quantity": 20,
                    "is_active": True,
                }
            ],
            "categories": [],
            "policies": [],
            "system_config": [],
            "orders": [],
            "deliveries": [],
            "payments": [],
            "refunds": [],
            "tickets": [],
            "ticket_messages": [],
            "ai_activity_events": [],
            "semantic_clusters": [],
            "cluster_tickets": [],
        }

    def handle(self, request: httpx.Request) -> httpx.Response:
        table = request.url.path.split("/")[-1]
        if table in self.raise_connect_error_tables:
            raise httpx.ConnectError("Simulated database network unreachable", request=request)
        if table in self.fail_tables:
            return httpx.Response(503, json={"message": "Database temporarily unavailable"})
        if table == "ai_activity_events" and request.method == "POST" and self.fail_events_insert:
            return httpx.Response(503, json={"message": "Event table write timeout"})

        rows = self.tables.setdefault(table, [])
        params = request.url.params

        if request.method == "GET":
            matched = []
            for r in rows:
                ok = True
                for k, v in params.items():
                    if k in ("select", "order", "limit"):
                        continue
                    if v.startswith("eq."):
                        target = v[3:]
                        val = r.get(k)
                        if isinstance(val, bool):
                            if str(val).lower() != target.lower():
                                ok = False
                        elif val is None or str(val) != target:
                            ok = False
                if ok:
                    matched.append(dict(r))
            return httpx.Response(200, json=matched)

        if request.method == "POST":
            body = json.loads(request.content.decode("utf-8"))
            items = body if isinstance(body, list) else [body]
            inserted = []
            for idx, item in enumerate(items):
                rec = {
                    "id": f"99990000-0000-4000-8000-00000000{len(rows) + idx:04d}",
                    "created_at": "2026-12-02T10:00:00Z",
                    "updated_at": "2026-12-02T10:00:00Z",
                    **item,
                }
                rows.append(rec)
                inserted.append(dict(rec))
            return httpx.Response(201, json=inserted)

        if request.method == "PATCH":
            patch = json.loads(request.content.decode("utf-8"))
            updated = []
            for r in rows:
                ok = True
                for k, v in params.items():
                    if v.startswith("eq.") and str(r.get(k)) != v[3:]:
                        ok = False
                if ok:
                    r.update(patch)
                    updated.append(dict(r))
            return httpx.Response(200, json=updated)

        return httpx.Response(405, json={"error": "Method not allowed"})


def _client() -> tuple[TestClient, OutageMockStore]:
    store = OutageMockStore()
    settings = Settings(
        app_name="Zendora API",
        app_env="test",
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="sb_secret_test",
        supabase_anon_key="sb_publishable_test",
    )
    mock_db = SupabaseClient(settings=settings, transport=httpx.MockTransport(store.handle))
    app.dependency_overrides[get_db] = lambda: mock_db
    return TestClient(app), store


def _aarav_headers(client: TestClient) -> dict[str, str]:
    tok = client.post(
        "/api/auth/customer/login",
        json={"email": "aarav@zendora.demo", "password": "demo1234"},
    ).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def test_db_and_network_outage_returns_clean_503_without_internal_leaks() -> None:
    client, store = _client()
    try:
        store.fail_tables.add("products")
        res = client.get("/api/products")
        assert res.status_code == 503
        body = res.json()
        assert body["service_status"] == "degraded"
        assert "temporarily unavailable" in body["detail"].lower()
        assert "supabase" not in res.text.lower()
        assert "service_role" not in res.text.lower()

        store.fail_tables.clear()
        store.raise_connect_error_tables.add("categories")
        res2 = client.get("/api/categories")
        assert res2.status_code == 503
        assert res2.json()["service_status"] == "degraded"
    finally:
        app.dependency_overrides.clear()


def test_helpdesk_orchestrator_failure_and_followup_failure_send_safe_fallback_replies(monkeypatch) -> None:
    client, store = _client()
    try:
        headers = _aarav_headers(client)

        # 1. Telemetry ai_activity_events outage must NEVER crash ticket resolution!
        store.fail_events_insert = True
        ok_res = client.post(
            "/api/helpdesk/tickets",
            headers=headers,
            json={
                "channel": "chat",
                "subject": "Product check",
                "message": "What headphones do you sell?",
            },
        )
        assert ok_res.status_code == 201
        tkt = ok_res.json()["ticket"]
        assert tkt["status"] == "resolved"
        assert "Zendora Pulse Wireless Headphones" in (tkt["customer_safe_reply"] or "")

        # 2. If follow-up assistant encounters an unexpected infra error, save message AND post honest fallback reply!
        def _broken_followup(*_args: Any, **_kwargs: Any) -> str:
            raise RuntimeError("Simulated NLP service crash")

        monkeypatch.setattr(
            "app.services.knowledge_assistant_service.generate_followup_assistant_reply",
            _broken_followup,
        )
        follow_res = client.post(
            f"/api/helpdesk/tickets/{tkt['id']}/messages",
            headers=headers,
            json={"message": "Checking follow-up resilience"},
        )
        assert follow_res.status_code == 201
        msgs = follow_res.json()["ticket"]["messages"]
        assert msgs[-2]["message"] == "Checking follow-up resilience"
        assert msgs[-1]["sender_type"] == "support"
        assert "backup support handler" in msgs[-1]["message"].lower()
        assert tkt["ticket_number"] in msgs[-1]["message"]

        # 3. If orchestrator itself crashes during ticket creation, return clean safe saved ticket notice!
        class _BrokenOrch:
            def process_ticket(self, *_a: Any, **_kw: Any) -> dict[str, Any]:
                raise RuntimeError("Simulated orchestrator crash")

        monkeypatch.setattr(helpdesk_service, "ZendoraOrchestrator", _BrokenOrch)
        crash_res = client.post(
            "/api/helpdesk/tickets",
            headers=headers,
            json={
                "channel": "chat",
                "subject": "Outage resilience ticket",
                "message": "Help check my issue while orchestrator is degraded",
            },
        )
        assert crash_res.status_code == 201
        crash_tkt = crash_res.json()["ticket"]
        assert crash_tkt["ticket_number"].startswith("ZND-TKT-")
        assert "logged safely" in crash_tkt["customer_safe_status"].lower()
        assert "backup support handler" in (crash_tkt["customer_safe_reply"] or "").lower()
    finally:
        app.dependency_overrides.clear()

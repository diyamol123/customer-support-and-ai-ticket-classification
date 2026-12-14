"""Milestone 4 tests: Helpdesk chat, simulated email, context, isolation, and customer-safe privacy."""

import json
import uuid
from typing import Any
import httpx
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.security import hash_password
from app.db.supabase_client import SupabaseClient
from app.dependencies import get_db
from app.main import app


class HelpdeskMockStore:
    """Offline PostgREST simulator scoped to Milestone 4 Helpdesk tests."""

    def __init__(self) -> None:
        self.aarav_id = "30000000-0000-4000-8000-000000000001"
        self.diya_id = "30000000-0000-4000-8000-000000000002"
        self.aarav_order_id = "60000000-0000-4000-8000-000000000001"
        self.aarav_orphan_payment_id = "70000000-0000-4000-8000-000000000002"
        self.tables: dict[str, list[dict[str, Any]]] = {
            "customers": [
                {
                    "id": self.aarav_id,
                    "full_name": "Aarav Menon",
                    "email": "aarav@zendora.demo",
                    "password_hash": hash_password("demo1234"),
                },
                {
                    "id": self.diya_id,
                    "full_name": "Diya Nair",
                    "email": "diya@zendora.demo",
                    "password_hash": hash_password("demo1234"),
                },
            ],
            "admin_users": [
                {
                    "id": "40000000-0000-4000-8000-000000000001",
                    "full_name": "Ananya Iyer",
                    "email": "admin@zendora.demo",
                    "role": "admin",
                    "is_active": True,
                    "password_hash": hash_password("admin1234"),
                }
            ],
            "orders": [
                {
                    "id": self.aarav_order_id,
                    "order_number": "ZND-ORD-A101",
                    "customer_id": self.aarav_id,
                    "total_amount": 249.0,
                    "status": "delivered",
                    "created_at": "2026-11-24T10:00:00Z",
                }
            ],
            "payments": [
                {
                    "id": self.aarav_orphan_payment_id,
                    "payment_ref": "ZND-PAY-B101",
                    "customer_id": self.aarav_id,
                    "order_id": None,
                    "checkout_ref": "CHK-DEMO-B-450",
                    "amount": 450.0,
                    "currency": "INR",
                    "payment_method": "mock_upi",
                    "status": "succeeded",
                    "is_mock": True,
                    "created_at": "2026-11-26T10:00:00Z",
                }
            ],
            "refunds": [
                {
                    "id": "80000000-0000-4000-8000-000000000099",
                    "refund_ref": "ZND-REF-TEST-1",
                    "payment_id": self.aarav_orphan_payment_id,
                    "order_id": None,
                    "customer_id": self.aarav_id,
                    "amount": 249.0,
                    "currency": "INR",
                    "reason": "Test pending refund",
                    "status": "pending",
                    "is_mock": True,
                    "created_at": "2026-11-25T10:00:00Z",
                    "completed_at": None,
                }
            ],
            "policies": [
                {
                    "id": "50000000-0000-4000-8000-000000000001",
                    "policy_code": "POL-REF-01",
                    "category": "refund",
                    "title": "Auto Refund < 500",
                    "auto_refund_limit": 500.0,
                    "is_active": True,
                }
            ],
            "tickets": [],
            "ticket_messages": [],
            "ai_activity_events": [],
        }

    def _matches(self, row: dict[str, Any], params: httpx.QueryParams) -> bool:
        for key, raw_val in params.items():
            if key in ("select", "order", "limit"):
                continue
            if raw_val.startswith("eq."):
                target = raw_val[3:]
                val = row.get(key)
                if isinstance(val, bool):
                    if str(val).lower() != target.lower():
                        return False
                elif str(val) != target:
                    return False
        return True

    def handle(self, request: httpx.Request) -> httpx.Response:
        table = request.url.path.split("/")[-1]
        rows = self.tables.setdefault(table, [])
        params = request.url.params

        if request.method == "GET":
            matched = [dict(r) for r in rows if self._matches(r, params)]
            order = params.get("order")
            if order:
                col, direction = (order.split(".") + ["asc"])[:2]
                matched.sort(key=lambda r: str(r.get(col, "")), reverse=(direction == "desc"))
            limit = params.get("limit")
            if limit:
                matched = matched[: int(limit)]
            return httpx.Response(200, json=matched)

        if request.method == "POST":
            body = json.loads(request.content.decode("utf-8"))
            items = body if isinstance(body, list) else [body]
            inserted = []
            for item in items:
                record = {
                    "id": str(uuid.uuid4()),
                    "created_at": "2026-11-26T15:30:00Z",
                    "updated_at": "2026-11-26T15:30:00Z",
                    **item,
                }
                rows.append(record)
                inserted.append(dict(record))
            return httpx.Response(201, json=inserted)

        if request.method == "PATCH":
            patch = json.loads(request.content.decode("utf-8"))
            updated = []
            for r in rows:
                if self._matches(r, params):
                    r.update(patch)
                    updated.append(dict(r))
            return httpx.Response(200, json=updated)

        return httpx.Response(405, json={"error": "Method not allowed"})


def _build_client() -> tuple[TestClient, HelpdeskMockStore]:
    store = HelpdeskMockStore()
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


def _login(client: TestClient, email: str, password: str = "demo1234", admin: bool = False) -> dict[str, str]:
    endpoint = "/api/auth/admin/login" if admin else "/api/auth/customer/login"
    resp = client.post(endpoint, json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_helpdesk_chat_email_followup_and_strict_privacy() -> None:
    client, store = _build_client()
    try:
        aarav_headers = _login(client, "aarav@zendora.demo")
        diya_headers = _login(client, "diya@zendora.demo")
        admin_headers = _login(client, "admin@zendora.demo", "admin1234", admin=True)

        # Admin blocked from customer Helpdesk endpoints
        assert client.get("/api/helpdesk/tickets", headers=admin_headers).status_code == 403

        # Context endpoint loads Aarav's own orders, payments, refunds
        ctx = client.get("/api/helpdesk/context", headers=aarav_headers)
        assert ctx.status_code == 200
        assert ctx.json()["payments"][0]["payment_ref"] == "ZND-PAY-B101"

        # 1. Chat complaint referencing ZND-PAY-B101 auto-links payment_id
        chat_res = client.post(
            "/api/helpdesk/tickets",
            headers=aarav_headers,
            json={
                "channel": "chat",
                "subject": "Paid INR 450 but order not created",
                "message": "I paid ₹450 via UPI but my order is missing.",
                "order_reference": "ZND-PAY-B101",
            },
        )
        assert chat_res.status_code == 201
        ticket = chat_res.json()["ticket"]
        assert ticket["ticket_number"].startswith("ZND-TKT-")
        assert ticket["payment_id"] == store.aarav_orphan_payment_id
        assert ticket["customer_safe_status"] in (
            "Your complaint has been received.",
            "Your issue is being reviewed.",
            "Your issue has been resolved. Your eligible refund of ₹450 has been verified.",
            "Your simulated refund (ZND-REF-TEST-1) is currently pending.",
        )
        assert len(ticket["messages"]) >= 2

        # Inject internal AI fields + internal-only message into DB row and verify NONE leak to customer!
        store.tables["tickets"][0].update(
            {
                "frustration_score": 0.85,
                "frustration_signals": ["repeated_attempts"],
                "ai_summary": {"agent": "Investigation Agent queried payments"},
                "embedding": [0.12, 0.34],
                "cluster_id": "cluster-123",
                "incident_id": "inc-456",
                "category": "order_creation",
                "department": "payments_ops",
            }
        )
        store.tables["ticket_messages"].append(
            {
                "id": str(uuid.uuid4()),
                "ticket_id": ticket["id"],
                "sender_type": "admin",
                "message": "INTERNAL: Investigation Agent checked payments table.",
                "is_customer_visible": False,
                "created_at": "2026-11-26T15:31:00Z",
            }
        )

        # 2. Simulated Email submission uses the exact same ticket workflow
        email_res = client.post(
            "/api/helpdesk/email",
            headers=aarav_headers,
            json={
                "sender_email": "aarav@zendora.demo",
                "subject": "Question about previous order",
                "message": "Checking receipt for order ZND-ORD-A101.",
                "order_reference": "ZND-ORD-A101",
            },
        )
        assert email_res.status_code == 201
        email_ticket = email_res.json()["ticket"]
        assert email_ticket["channel"] == "email_sim"
        assert email_ticket["order_id"] == store.aarav_order_id

        # 3. Follow-up message & privacy verification
        follow_res = client.post(
            f"/api/helpdesk/tickets/{ticket['id']}/messages",
            headers=aarav_headers,
            json={"message": "Please share an update when possible."},
        )
        assert follow_res.status_code == 201
        safe_ticket = follow_res.json()["ticket"]

        forbidden_keys = {
            "frustration_score",
            "frustration_signals",
            "ai_summary",
            "embedding",
            "cluster_id",
            "incident_id",
            "category",
            "department",
        }
        assert forbidden_keys.isdisjoint(safe_ticket.keys())
        assert all("Investigation Agent" not in m["message"] for m in safe_ticket["messages"])
        assert any(
            m["message"] == "Please share an update when possible."
            for m in safe_ticket["messages"]
        )

        # 4. Customer isolation: Diya cannot view, reply, or link Aarav's records
        assert client.get(f"/api/helpdesk/tickets/{ticket['id']}", headers=diya_headers).status_code == 403
        assert (
            client.post(
                f"/api/helpdesk/tickets/{ticket['id']}/messages",
                headers=diya_headers,
                json={"message": "Sneaky reply"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/helpdesk/tickets",
                headers=diya_headers,
                json={
                    "channel": "chat",
                    "subject": "Cross-customer attempt",
                    "message": "Trying to link another user's payment",
                    "payment_id": store.aarav_orphan_payment_id,
                },
            ).status_code
            == 403
        )
    finally:
        app.dependency_overrides.clear()

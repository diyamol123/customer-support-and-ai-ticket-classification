"""Milestone 6 tests: All 6 functional AI agents, tools, frustration signals, policy lookup, and Gemini fallback."""

import json
import uuid
from typing import Any
import httpx

from app.agents.understand_agent import UnderstandAgent
from app.ai.gemini_client import GeminiClient
from app.core.config import Settings
from app.core.security import hash_password
from app.db.supabase_client import SupabaseClient
from app.dependencies import get_db
from app.main import app
from fastapi.testclient import TestClient


class AgentsMockStore:
    """Offline PostgREST store containing Scenarios B, C, D, and Demo 3 for agent testing."""

    def __init__(self) -> None:
        self.aarav_id = "30000000-0000-4000-8000-000000000001"
        self.diya_id = "30000000-0000-4000-8000-000000000002"
        self.tables: dict[str, list[dict[str, Any]]] = {
            "system_config": [
                {
                    "key": "auto_refund_max_amount",
                    "value_json": {"amount": 500, "currency": "INR", "strict_less_than": True},
                }
            ],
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
            "policies": [
                {
                    "id": "50000000-0000-4000-8000-000000000001",
                    "policy_code": "POL-REF-01",
                    "category": "refund",
                    "title": "Automatic Refund < 500",
                    "content": "Auto refund below 500 INR.",
                    "auto_refund_limit": 500.0,
                    "is_active": True,
                },
                {
                    "id": "50000000-0000-4000-8000-000000000002",
                    "policy_code": "POL-REF-02",
                    "category": "refund",
                    "title": "Human Approval >= 500",
                    "content": "Approval required >= 500 INR.",
                    "auto_refund_limit": 500.0,
                    "is_active": True,
                },
                {
                    "id": "50000000-0000-4000-8000-000000000003",
                    "policy_code": "POL-PAY-01",
                    "category": "payment",
                    "title": "Payment Captured Without Order",
                    "content": "Full refund eligible when order missing.",
                    "auto_refund_limit": None,
                    "is_active": True,
                },
                {
                    "id": "50000000-0000-4000-8000-000000000004",
                    "policy_code": "POL-PAY-02",
                    "category": "duplicate_payment",
                    "title": "Duplicate Payment Policy",
                    "content": "Refund duplicate charge.",
                    "auto_refund_limit": None,
                    "is_active": True,
                },
                {
                    "id": "50000000-0000-4000-8000-000000000005",
                    "policy_code": "POL-DEL-01",
                    "category": "delivery",
                    "title": "Delivery Delay Policy",
                    "content": "Share hub status and escalate >72h.",
                    "auto_refund_limit": None,
                    "is_active": True,
                },
                {
                    "id": "50000000-0000-4000-8000-000000000006",
                    "policy_code": "POL-ESC-01",
                    "category": "escalation",
                    "title": "Uncertain Escalation",
                    "content": "Escalate uncertain cases.",
                    "auto_refund_limit": None,
                    "is_active": True,
                },
            ],
            "orders": [
                {
                    "id": "60000000-0000-4000-8000-000000000002",
                    "order_number": "ZND-ORD-C101",
                    "customer_id": self.diya_id,
                    "checkout_ref": "CHK-DEMO-C-399",
                    "total_amount": 399.0,
                    "status": "confirmed",
                },
                {
                    "id": "60000000-0000-4000-8000-000000000003",
                    "order_number": "ZND-ORD-D101",
                    "customer_id": self.diya_id,
                    "checkout_ref": "CHK-DEMO-D-1299",
                    "total_amount": 1299.0,
                    "status": "delayed",
                },
            ],
            "deliveries": [
                {
                    "id": "62000000-0000-4000-8000-000000000003",
                    "order_id": "60000000-0000-4000-8000-000000000003",
                    "tracking_number": "ZND-TRK-D101",
                    "status": "delayed",
                    "current_hub": "Kochi Central Sorting Hub",
                    "delay_reason": "Heavy weather backlog",
                }
            ],
            "payments": [
                {
                    "id": "70000000-0000-4000-8000-000000000002",
                    "payment_ref": "ZND-PAY-B101",
                    "customer_id": self.aarav_id,
                    "order_id": None,
                    "checkout_ref": "CHK-DEMO-B-450",
                    "amount": 450.0,
                    "status": "succeeded",
                    "created_at": "2026-11-26T10:00:00Z",
                },
                {
                    "id": "70000000-0000-4000-8000-000000000007",
                    "payment_ref": "ZND-PAY-H101",
                    "customer_id": self.aarav_id,
                    "order_id": None,
                    "checkout_ref": "CHK-DEMO-H-750",
                    "amount": 750.0,
                    "status": "succeeded",
                    "created_at": "2026-11-26T10:05:00Z",
                },
                {
                    "id": "70000000-0000-4000-8000-000000000003",
                    "payment_ref": "ZND-PAY-C101",
                    "customer_id": self.diya_id,
                    "order_id": "60000000-0000-4000-8000-000000000002",
                    "checkout_ref": "CHK-DEMO-C-399",
                    "amount": 399.0,
                    "status": "succeeded",
                    "created_at": "2026-11-26T10:10:00Z",
                },
                {
                    "id": "70000000-0000-4000-8000-000000000004",
                    "payment_ref": "ZND-PAY-C102",
                    "customer_id": self.diya_id,
                    "order_id": None,
                    "checkout_ref": "CHK-DEMO-C-399",
                    "amount": 399.0,
                    "status": "succeeded",
                    "created_at": "2026-11-26T10:10:02Z",
                },
                {
                    "id": "70000000-0000-4000-8000-000000000005",
                    "payment_ref": "ZND-PAY-D101",
                    "customer_id": self.diya_id,
                    "order_id": "60000000-0000-4000-8000-000000000003",
                    "checkout_ref": "CHK-DEMO-D-1299",
                    "amount": 1299.0,
                    "status": "succeeded",
                    "created_at": "2026-11-26T10:15:00Z",
                },
            ],
            "refunds": [],
            "system_events": [
                {
                    "id": "90000000-0000-4000-8000-000000000001",
                    "event_type": "order_creation_failed",
                    "payment_id": "70000000-0000-4000-8000-000000000002",
                    "order_id": None,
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
                    "created_at": "2026-11-27T21:20:00Z",
                    "updated_at": "2026-11-27T21:20:00Z",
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


def _client() -> tuple[TestClient, AgentsMockStore]:
    store = AgentsMockStore()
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
    tok = client.post(endpoint, json={"email": email, "password": password}).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def test_six_agents_demo1_450_missing_order_and_demo3_750_approval_plan() -> None:
    client, store = _client()
    try:
        aarav_h = _login(client, "aarav@zendora.demo")
        admin_h = _login(client, "admin@zendora.demo", "admin1234", admin=True)

        # Demo 1: ₹450 complaint WITHOUT passing order_reference explicitly — Investigation Agent finds ZND-PAY-B101 by amount + customer!
        res_450 = client.post(
            "/api/helpdesk/tickets",
            headers=aarav_h,
            json={
                "channel": "chat",
                "subject": "Paid ₹450 for headphones",
                "message": "I paid ₹450 but my order isn't showing. I tried twice.",
            },
        )
        assert res_450.status_code == 201
        tkt_450 = res_450.json()["ticket"]

        events_450 = client.get(f"/api/admin/tickets/{tkt_450['id']}/events", headers=admin_h).json()["events"]
        by_agent = {e["agent_name"]: e for e in events_450}

        # Agent 1 extracted amount & contextual effort
        assert by_agent["understand_agent"]["evidence"]["extracted_amount"] == 450.0
        assert by_agent["understand_agent"]["evidence"]["effort_level"] == "high"
        # Agent 2 classified accurately
        assert by_agent["classification_agent"]["evidence"]["category"] == "order_creation"
        assert by_agent["classification_agent"]["evidence"]["priority"] == "high"
        # Agent 3 loaded real policies
        assert "POL-REF-01" in by_agent["retrieve_agent"]["retrieved_record_refs"]
        # Agent 4 found ZND-PAY-B101 + system event without blindly trusting message
        assert "ZND-PAY-B101" in by_agent["investigation_agent"]["retrieved_record_refs"]
        assert by_agent["investigation_agent"]["evidence"]["confirmed_issue"] == "payment_captured_order_missing"
        # Agent 5 executed auto-refund (< 500)
        assert by_agent["resolution_agent"]["decision"] in (
            "auto_refund_eligible",
            "auto_refund_executed",
        )
        # Agent 6 independently verified refund completion
        assert by_agent["validation_agent"]["validation_outcome"] == "VERIFIED"

        # Demo 3: ₹750 SmartWatch complaint -> Agent 5 blocks auto-refund under POL-REF-02
        res_750 = client.post(
            "/api/helpdesk/tickets",
            headers=aarav_h,
            json={
                "channel": "chat",
                "subject": "Paid ₹750 for SmartWatch",
                "message": "Money deducted ₹750 but order not created.",
            },
        )
        tkt_750 = res_750.json()["ticket"]
        events_750 = client.get(f"/api/admin/tickets/{tkt_750['id']}/events", headers=admin_h).json()["events"]
        res_agent_750 = next(e for e in events_750 if e["agent_name"] == "resolution_agent")
        assert res_agent_750["decision"] == "requires_human_approval"
        assert res_agent_750["human_handover"] is True
    finally:
        app.dependency_overrides.clear()


def test_duplicate_payment_delivery_delay_and_uncertain_escalation() -> None:
    client, _ = _client()
    try:
        diya_h = _login(client, "diya@zendora.demo")
        aarav_h = _login(client, "aarav@zendora.demo")
        admin_h = _login(client, "admin@zendora.demo", "admin1234", admin=True)

        # Scenario C: Duplicate payment detection
        dup_tkt = client.post(
            "/api/helpdesk/tickets",
            headers=diya_h,
            json={
                "channel": "chat",
                "subject": "Charged twice for earbuds",
                "message": "I was charged twice ₹399 for my earbuds purchase.",
            },
        ).json()["ticket"]
        dup_events = client.get(f"/api/admin/tickets/{dup_tkt['id']}/events", headers=admin_h).json()["events"]
        inv_dup = next(e for e in dup_events if e["agent_name"] == "investigation_agent")
        assert inv_dup["evidence"]["confirmed_issue"] == "duplicate_payment_verified"
        assert inv_dup["evidence"]["target_payment_ref"] == "ZND-PAY-C102"

        # Scenario D: Delivery delay verified
        del_tkt = client.post(
            "/api/helpdesk/tickets",
            headers=diya_h,
            json={
                "channel": "chat",
                "subject": "Delivery delayed",
                "message": "My order ZND-ORD-D101 delivery is delayed.",
                "order_reference": "ZND-ORD-D101",
            },
        ).json()["ticket"]
        del_events = client.get(f"/api/admin/tickets/{del_tkt['id']}/events", headers=admin_h).json()["events"]
        val_del = next(e for e in del_events if e["agent_name"] == "validation_agent")
        assert val_del["validation_outcome"] == "VERIFIED"

        # Uncertain claim with no matching records -> escalates safely
        uncertain_tkt = client.post(
            "/api/helpdesk/tickets",
            headers=aarav_h,
            json={
                "channel": "chat",
                "subject": "Claiming phantom INR 12345 charge",
                "message": "Refund my INR 12345 payment ZND-PAY-NOPE right now.",
            },
        ).json()["ticket"]
        assert uncertain_tkt["status"] == "escalated"
    finally:
        app.dependency_overrides.clear()


def test_gemini_client_json_parsing_and_rate_limit_fallback() -> None:
    def ok_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "issue_summary": "Charged without order",
                                            "customer_expectation": "Order created",
                                            "actual_outcome": "No order",
                                        }
                                    )
                                }
                            ]
                        }
                    }
                ]
            },
        )

    def fail_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "rate_limited"})

    settings_with_key = Settings(
        app_name="Zendora API",
        app_env="test",
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="sb_secret_test",
        supabase_anon_key="sb_publishable_test",
        gemini_api_key="fake-test-key",
        gemini_model="gemini-2.5-flash",
    )

    ok_gemini = GeminiClient(settings=settings_with_key, transport=httpx.MockTransport(ok_handler))
    parsed = ok_gemini.generate_json(system_instruction="test", user_prompt="test")
    assert parsed is not None
    assert parsed["issue_summary"] == "Charged without order"

    rate_limited = GeminiClient(settings=settings_with_key, transport=httpx.MockTransport(fail_handler))
    assert rate_limited.generate_json(system_instruction="test", user_prompt="test") is None
    assert UnderstandAgent(gemini=rate_limited) is not None

"""Milestone 5 tests: Orchestrator, 6-agent structure, ticket workflow, event logging, retries, duplicate protection, and admin access control."""

import json
import uuid
from typing import Any
import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.security import hash_password
from app.db.supabase_client import SupabaseClient
from app.dependencies import get_db
from app.main import app
from app.orchestrator.baseline_agents import get_milestone5_agents
from app.orchestrator.contracts import (
    AgentStepResult,
    OrchestratorContext,
    SIX_FUNCTIONAL_AGENTS,
)
from app.orchestrator.orchestrator import ZendoraOrchestrator
from app.orchestrator.workflow import transition_ticket_status


class WorkflowMockStore:
    """In-memory PostgREST simulator scoped to Milestone 5 tests."""

    def __init__(self) -> None:
        self.aarav_id = "30000000-0000-4000-8000-000000000001"
        self.payment_id = "70000000-0000-4000-8000-000000000002"
        self.tables: dict[str, list[dict[str, Any]]] = {
            "customers": [
                {
                    "id": self.aarav_id,
                    "full_name": "Aarav Menon",
                    "email": "aarav@zendora.demo",
                    "password_hash": hash_password("demo1234"),
                }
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
                    "auto_refund_limit": 500.0,
                    "is_active": True,
                }
            ],
            "orders": [],
            "payments": [
                {
                    "id": self.payment_id,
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
            "refunds": [],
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
                    "created_at": "2026-11-27T20:20:00Z",
                    "updated_at": "2026-11-27T20:20:00Z",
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


def _build_db() -> tuple[SupabaseClient, WorkflowMockStore]:
    store = WorkflowMockStore()
    settings = Settings(
        app_name="Zendora API",
        app_env="test",
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="sb_secret_test",
        supabase_anon_key="sb_publishable_test",
    )
    return SupabaseClient(settings=settings, transport=httpx.MockTransport(store.handle)), store


def test_orchestrator_runs_all_six_agents_and_logs_real_events() -> None:
    db, store = _build_db()
    app.dependency_overrides[get_db] = lambda: db
    try:
        client = TestClient(app)
        cust_tok = client.post(
            "/api/auth/customer/login",
            json={"email": "aarav@zendora.demo", "password": "demo1234"},
        ).json()["access_token"]
        admin_tok = client.post(
            "/api/auth/admin/login",
            json={"email": "admin@zendora.demo", "password": "admin1234"},
        ).json()["access_token"]

        cust_headers = {"Authorization": f"Bearer {cust_tok}"}
        admin_headers = {"Authorization": f"Bearer {admin_tok}"}

        # Submitting a Helpdesk ticket triggers Orchestrator + all 6 agents automatically
        res = client.post(
            "/api/helpdesk/tickets",
            headers=cust_headers,
            json={
                "channel": "chat",
                "subject": "Paid INR 450, order missing",
                "message": "I paid ₹450 for headphones, order missing.",
                "order_reference": "ZND-PAY-B101",
            },
        )
        assert res.status_code == 201
        ticket = res.json()["ticket"]
        assert ticket["status"] in ("in_progress", "resolved")
        assert (
            "resolved" in ticket["customer_safe_status"].lower()
            or "reviewed" in ticket["customer_safe_status"].lower()
        )

        # Customer is strictly BLOCKED from admin trace APIs
        assert client.get(f"/api/admin/tickets/{ticket['id']}/events", headers=cust_headers).status_code == 403
        assert client.get("/api/admin/tickets", headers=cust_headers).status_code == 403

        # Admin inspects real AI activity events logged to Supabase
        events_res = client.get(f"/api/admin/tickets/{ticket['id']}/events", headers=admin_headers)
        assert events_res.status_code == 200
        events = events_res.json()["events"]
        logged_agents = [e["agent_name"] for e in events]

        assert "orchestrator" in logged_agents
        for agent_name in SIX_FUNCTIONAL_AGENTS:
            assert agent_name in logged_agents

        # Retrieve Agent actually fetched POL-REF-01 and Investigation Agent inspected ZND-PAY-B101
        retrieve_evt = next(e for e in events if e["agent_name"] == "retrieve_agent")
        inv_evt = next(e for e in events if e["agent_name"] == "investigation_agent")
        assert "POL-REF-01" in retrieve_evt["retrieved_record_refs"]
        assert "ZND-PAY-B101" in inv_evt["retrieved_record_refs"]

        # Duplicate execution guard prevents re-running an active in_progress ticket unless forced
        dup_res = client.post(f"/api/admin/tickets/{ticket['id']}/orchestrate", headers=admin_headers)
        assert dup_res.status_code == 200
        assert dup_res.json()["status"] == "skipped_duplicate"
    finally:
        app.dependency_overrides.clear()


def test_orchestrator_retry_and_safe_escalation_on_failure() -> None:
    db, store = _build_db()
    inserted = db.insert(
        "tickets",
        {
            "ticket_number": "ZND-TKT-FAIL-1",
            "customer_id": store.aarav_id,
            "channel": "chat",
            "subject": "Failure test",
            "description": "Testing failure recovery",
            "status": "open",
            "customer_safe_status": "Your complaint has been received.",
        },
    )[0]

    # Case 1: Agent fails once, succeeds on retry
    class FlakyThenSuccessAgent:
        agent_name = "investigation_agent"

        def __init__(self) -> None:
            self.calls = 0

        def run(self, _db: Any, _ctx: OrchestratorContext) -> AgentStepResult:
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("Transient DB timeout")
            return AgentStepResult(
                agent_name="investigation_agent",
                operation="recovered_check",
                findings="Succeeded after transient retry",
                decision="ok",
            )

    agents_flaky = get_milestone5_agents()
    agents_flaky[3] = FlakyThenSuccessAgent()
    res_retry = ZendoraOrchestrator(agents=agents_flaky, max_retries=2).process_ticket(
        db, inserted["id"]
    )
    assert res_retry["status"] == "in_progress"
    assert res_retry["retry_count"] == 1

    # Case 2: Agent keeps failing past max_retries -> escalates safely to human
    class AlwaysFailAgent:
        agent_name = "investigation_agent"

        def run(self, _db: Any, _ctx: OrchestratorContext) -> AgentStepResult:
            raise RuntimeError("Simulated permanent API outage")

    db2, store2 = _build_db()
    inserted2 = db2.insert(
        "tickets",
        {
            "ticket_number": "ZND-TKT-FAIL-2",
            "customer_id": store2.aarav_id,
            "channel": "chat",
            "subject": "Permanent failure test",
            "description": "Testing escalation",
            "status": "open",
            "customer_safe_status": "Your complaint has been received.",
        },
    )[0]
    agents_fail = get_milestone5_agents()
    agents_fail[3] = AlwaysFailAgent()
    res_esc = ZendoraOrchestrator(agents=agents_fail, max_retries=1).process_ticket(
        db2, inserted2["id"]
    )
    assert res_esc["status"] == "escalated"
    assert res_esc["retry_count"] == 1
    assert "specialist" in res_esc["ticket"]["customer_safe_status"].lower()
    assert "RuntimeError" not in res_esc["ticket"]["customer_safe_status"]
    assert any(e["human_handover"] is True for e in store2.tables["ai_activity_events"])


def test_ticket_status_transition_guards() -> None:
    db, store = _build_db()
    ticket = db.insert(
        "tickets",
        {
            "ticket_number": "ZND-TKT-STATE-1",
            "customer_id": store.aarav_id,
            "channel": "chat",
            "subject": "State check",
            "description": "Testing state transition rules",
            "status": "resolved",
        },
    )[0]

    # Resolved cannot jump directly to pending_approval
    with pytest.raises(HTTPException) as exc_info:
        transition_ticket_status(db, ticket, "pending_approval")
    assert exc_info.value.status_code == 409

    # Must require exactly 6 agents
    with pytest.raises(ValueError):
        ZendoraOrchestrator(agents=get_milestone5_agents()[:5])

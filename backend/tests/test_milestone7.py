"""Milestone 7 tests: Strict INR 500 rule, auto-refund < 500, human approval >= 500, validation & duplicate prevention."""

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


class ResolutionMockStore:
    """In-memory PostgREST simulator scoped to Milestone 7 tests."""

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
                    "content": "Strictly below 500 INR",
                    "auto_refund_limit": 500.0,
                    "is_active": True,
                },
                {
                    "id": "50000000-0000-4000-8000-000000000002",
                    "policy_code": "POL-REF-02",
                    "category": "refund",
                    "title": "Human Approval >= 500",
                    "content": "500 INR and above requires human approval",
                    "auto_refund_limit": 500.0,
                    "is_active": True,
                },
                {
                    "id": "50000000-0000-4000-8000-000000000006",
                    "policy_code": "POL-ESC-01",
                    "category": "escalation",
                    "title": "Escalate Uncertain",
                    "content": "Escalate uncertain cases",
                    "auto_refund_limit": None,
                    "is_active": True,
                },
            ],
            "orders": [],
            "deliveries": [],
            "payments": [
                {
                    "id": "70000000-0000-4000-8000-000000000450",
                    "payment_ref": "ZND-PAY-450",
                    "customer_id": self.aarav_id,
                    "order_id": None,
                    "checkout_ref": "CHK-450",
                    "amount": 450.0,
                    "currency": "INR",
                    "payment_method": "mock_upi",
                    "status": "succeeded",
                    "is_mock": True,
                    "created_at": "2026-11-27T10:00:00Z",
                },
                {
                    "id": "70000000-0000-4000-8000-000000000499",
                    "payment_ref": "ZND-PAY-499",
                    "customer_id": self.diya_id,
                    "order_id": None,
                    "checkout_ref": "CHK-499",
                    "amount": 499.0,
                    "currency": "INR",
                    "payment_method": "mock_upi",
                    "status": "succeeded",
                    "is_mock": True,
                    "created_at": "2026-11-27T10:01:00Z",
                },
                {
                    "id": "70000000-0000-4000-8000-000000000500",
                    "payment_ref": "ZND-PAY-500",
                    "customer_id": self.diya_id,
                    "order_id": None,
                    "checkout_ref": "CHK-500",
                    "amount": 500.0,
                    "currency": "INR",
                    "payment_method": "mock_card",
                    "status": "succeeded",
                    "is_mock": True,
                    "created_at": "2026-11-27T10:02:00Z",
                },
                {
                    "id": "70000000-0000-4000-8000-000000000750",
                    "payment_ref": "ZND-PAY-750",
                    "customer_id": self.aarav_id,
                    "order_id": None,
                    "checkout_ref": "CHK-750",
                    "amount": 750.0,
                    "currency": "INR",
                    "payment_method": "mock_card",
                    "status": "succeeded",
                    "is_mock": True,
                    "created_at": "2026-11-27T10:03:00Z",
                },
            ],
            "refunds": [],
            "human_approval_requests": [],
            "system_events": [],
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
                if table == "refunds" and any(
                    r.get("idempotency_key") == item.get("idempotency_key") for r in rows
                ):
                    return httpx.Response(409, json={"message": "duplicate idempotency_key"})
                record = {
                    "id": str(uuid.uuid4()),
                    "created_at": "2026-11-27T21:30:00Z",
                    "updated_at": "2026-11-27T21:30:00Z",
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


def _client() -> tuple[TestClient, ResolutionMockStore]:
    store = ResolutionMockStore()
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


def test_auto_refund_below_500_and_duplicate_protection() -> None:
    client, store = _client()
    try:
        aarav_h = _login(client, "aarav@zendora.demo")
        diya_h = _login(client, "diya@zendora.demo")

        # 1. Demo 1 (₹450 < 500) -> auto-refund executed + verified
        r1 = client.post(
            "/api/helpdesk/tickets",
            headers=aarav_h,
            json={
                "channel": "chat",
                "subject": "Paid ₹450 for headphones",
                "message": "I paid ₹450 but my order isn't showing. I tried twice.",
                "order_reference": "ZND-PAY-450",
            },
        )
        assert r1.status_code == 201
        tkt1 = r1.json()["ticket"]
        assert tkt1["status"] == "resolved"
        assert "₹450" in tkt1["customer_safe_status"]
        assert "verified" in tkt1["customer_safe_status"].lower()
        assert len(store.tables["refunds"]) == 1
        assert store.tables["refunds"][0]["status"] == "completed"
        assert store.tables["refunds"][0]["validation_status"] == "verified"
        assert store.tables["refunds"][0]["refund_type"] == "automatic_ai"

        # 2. Duplicate complaint for SAME ₹450 payment -> NEVER creates a second refund!
        r_dup = client.post(
            "/api/helpdesk/tickets",
            headers=aarav_h,
            json={
                "channel": "chat",
                "subject": "Still checking ₹450",
                "message": "Checking again on ₹450 payment ZND-PAY-450.",
                "order_reference": "ZND-PAY-450",
            },
        )
        assert r_dup.status_code == 201
        assert len(store.tables["refunds"]) == 1

        # 3. Boundary ₹499 (< 500) -> auto-refund allowed and verified
        r_499 = client.post(
            "/api/helpdesk/tickets",
            headers=diya_h,
            json={
                "channel": "chat",
                "subject": "Paid ₹499 but order missing",
                "message": "I paid ₹499 and order wasn't created.",
                "order_reference": "ZND-PAY-499",
            },
        )
        assert r_499.status_code == 201
        assert r_499.json()["ticket"]["status"] == "resolved"
        assert len(store.tables["refunds"]) == 2
        assert store.tables["refunds"][1]["amount"] == 499.0
        assert store.tables["refunds"][1]["validation_status"] == "verified"
    finally:
        app.dependency_overrides.clear()


def test_500_and_750_require_human_approval_and_admin_decisions() -> None:
    client, store = _client()
    try:
        aarav_h = _login(client, "aarav@zendora.demo")
        diya_h = _login(client, "diya@zendora.demo")
        admin_h = _login(client, "admin@zendora.demo", "admin1234", admin=True)

        # 1. Demo 3 (₹750 >= 500) -> NO auto-refund; queued for Human Approval
        r_750 = client.post(
            "/api/helpdesk/tickets",
            headers=aarav_h,
            json={
                "channel": "chat",
                "subject": "Paid ₹750 for SmartWatch",
                "message": "Paid ₹750 but order not created.",
                "order_reference": "ZND-PAY-750",
            },
        )
        tkt_750 = r_750.json()["ticket"]
        assert tkt_750["status"] == "pending_approval"
        assert "approval" in tkt_750["customer_safe_status"].lower()
        assert len(store.tables["human_approval_requests"]) == 1
        assert store.tables["refunds"][0]["status"] == "pending_approval"

        # 2. Exact boundary ₹500 (>= 500) -> MUST ALSO require human approval!
        r_500 = client.post(
            "/api/helpdesk/tickets",
            headers=diya_h,
            json={
                "channel": "chat",
                "subject": "Paid ₹500 order missing",
                "message": "Money deducted ₹500, no order created.",
                "order_reference": "ZND-PAY-500",
            },
        )
        assert r_500.json()["ticket"]["status"] == "pending_approval"
        assert len(store.tables["human_approval_requests"]) == 2

        # Customer blocked (403) from Admin Approval endpoints
        assert client.get("/api/admin/approvals", headers=aarav_h).status_code == 403
        approval_750_id = store.tables["human_approval_requests"][0]["id"]
        approval_500_id = store.tables["human_approval_requests"][1]["id"]
        assert (
            client.post(
                f"/api/admin/approvals/{approval_750_id}/decision",
                headers=aarav_h,
                json={"decision": "approved"},
            ).status_code
            == 403
        )

        # 3. Admin approves ₹750 -> refund executes -> Validation Agent verifies -> ticket resolved!
        approve_res = client.post(
            f"/api/admin/approvals/{approval_750_id}/decision",
            headers=admin_h,
            json={"decision": "approved", "admin_notes": "Verified ZND-PAY-750 orphan charge."},
        )
        assert approve_res.status_code == 200
        body = approve_res.json()
        assert body["decision"] == "approved"
        assert body["validation_outcome"] == "VERIFIED"
        assert body["refund"]["status"] == "completed"
        assert body["refund"]["validation_status"] == "verified"
        assert body["ticket"]["status"] == "resolved"

        # Re-approving same request returns 409 Conflict
        reapprove = client.post(
            f"/api/admin/approvals/{approval_750_id}/decision",
            headers=admin_h,
            json={"decision": "approved"},
        )
        assert reapprove.status_code == 409

        # 4. Admin rejects ₹500 -> refund rejected, ticket closed politely
        reject_res = client.post(
            f"/api/admin/approvals/{approval_500_id}/decision",
            headers=admin_h,
            json={"decision": "rejected", "admin_notes": "Duplicate claim test rejection"},
        )
        assert reject_res.status_code == 200
        assert reject_res.json()["refund"]["status"] == "rejected"
        assert reject_res.json()["ticket"]["status"] == "closed"

        # Admin refund monitor lists both
        assert client.get("/api/admin/refunds", headers=admin_h).json()["count"] == 2
    finally:
        app.dependency_overrides.clear()


def test_uncertain_claim_under_500_escalates_without_refund() -> None:
    client, store = _client()
    try:
        aarav_h = _login(client, "aarav@zendora.demo")
        res = client.post(
            "/api/helpdesk/tickets",
            headers=aarav_h,
            json={
                "channel": "chat",
                "subject": "Claiming INR 199 phantom issue",
                "message": "Refund my ₹199 order ZND-ORD-FAKE999 immediately.",
            },
        )
        assert res.status_code == 201
        tkt = res.json()["ticket"]
        assert tkt["status"] == "escalated"
        assert len(store.tables["refunds"]) == 0
    finally:
        app.dependency_overrides.clear()

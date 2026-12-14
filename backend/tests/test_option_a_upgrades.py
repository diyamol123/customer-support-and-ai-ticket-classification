"""Tests for Option A upgrades: Proactive Silent Self-Healing, Auto-Threshold Trigger, and Admin Overview/2D Map."""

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


class OptionAMockStore:
    """In-memory PostgREST simulator covering checkout telemetry, silent remediation & overview."""

    def __init__(self) -> None:
        self.customers = [
            f"30000000-0000-4000-8000-00000000000{i}" for i in range(1, 6)
        ]
        self.product_ids = {
            "450": "20000000-0000-4000-8000-000000000001",
            "899": "20000000-0000-4000-8000-000000000007",
        }
        self.tables: dict[str, list[dict[str, Any]]] = {
            "system_config": [
                {
                    "key": "auto_refund_max_amount",
                    "value_json": {"amount": 500, "currency": "INR", "strict_less_than": True},
                },
                {
                    "key": "silent_detection_thresholds",
                    "value_json": {"individual": 1, "monitor": 2, "warning": 3, "incident": 4},
                },
                {
                    "key": "semantic_clustering",
                    "value_json": {"similarity_threshold": 0.78, "auto_investigate_cluster_size": 3},
                },
            ],
            "customers": [
                {
                    "id": cid,
                    "full_name": f"Customer {idx}",
                    "email": f"cust{idx}@zendora.demo",
                    "password_hash": hash_password("demo1234"),
                }
                for idx, cid in enumerate(self.customers, start=1)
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
                    "title": "Auto < 500",
                    "content": "Strictly below 500 INR",
                    "auto_refund_limit": 500.0,
                    "is_active": True,
                },
                {
                    "id": "50000000-0000-4000-8000-000000000002",
                    "policy_code": "POL-REF-02",
                    "category": "refund",
                    "title": "Approval >= 500",
                    "content": "Human approval >= 500 INR",
                    "auto_refund_limit": 500.0,
                    "is_active": True,
                },
            ],
            "products": [
                {
                    "id": self.product_ids["450"],
                    "sku": "ZND-SKU-001",
                    "name": "Pulse Headphones",
                    "slug": "pulse-headphones",
                    "price": 450.0,
                    "stock_quantity": 20,
                    "image_url": "",
                    "is_active": True,
                },
                {
                    "id": self.product_ids["899"],
                    "sku": "ZND-SKU-007",
                    "name": "Smart Desk Lamp",
                    "slug": "smart-desk-lamp",
                    "price": 899.0,
                    "stock_quantity": 20,
                    "image_url": "",
                    "is_active": True,
                },
            ],
            "cart_items": [],
            "orders": [],
            "order_items": [],
            "deliveries": [],
            "payments": [],
            "refunds": [],
            "human_approval_requests": [],
            "system_events": [],
            "tickets": [],
            "ticket_messages": [],
            "semantic_clusters": [],
            "cluster_tickets": [],
            "incidents": [],
            "incident_records": [],
            "ai_activity_events": [],
        }

    def _matches(self, row: dict[str, Any], params: httpx.QueryParams) -> bool:
        for key, raw_val in params.items():
            if key in ("select", "order", "limit"):
                continue
            val = row.get(key)
            if raw_val.startswith("eq."):
                target = raw_val[3:]
                if isinstance(val, bool):
                    if str(val).lower() != target.lower():
                        return False
                elif val is None or str(val) != target:
                    return False
            elif raw_val.startswith("neq."):
                if str(val) == raw_val[4:]:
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
                col, direction = (order.split(",")[0].split(".") + ["asc"])[:2]
                matched.sort(key=lambda r: str(r.get(col) or ""), reverse=(direction == "desc"))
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
                    "created_at": "2026-11-28T06:35:00Z",
                    "updated_at": "2026-11-28T06:35:00Z",
                    "detected_at": "2026-11-28T06:35:00Z",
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

        if request.method == "DELETE":
            kept = []
            deleted = []
            for r in rows:
                if self._matches(r, params):
                    deleted.append(dict(r))
                else:
                    kept.append(r)
            self.tables[table] = kept
            return httpx.Response(200, json=deleted)

        return httpx.Response(405, json={"error": "Method not allowed"})


def _client() -> tuple[TestClient, OptionAMockStore]:
    store = OptionAMockStore()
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


def _login(client: TestClient, email: str, password: str, *, admin: bool = False) -> dict[str, str]:
    endpoint = "/api/auth/admin/login" if admin else "/api/auth/customer/login"
    tok = client.post(endpoint, json={"email": email, "password": password}).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def test_auto_checkout_threshold_and_proactive_zero_complaint_remediation() -> None:
    client, store = _client()
    try:
        admin_h = _login(client, "admin@zendora.demo", "admin1234", admin=True)

        # Simulate 4 Scenario B checkout failures (two INR 450, two INR 899) with ZERO complaints filed
        product_choices = ["450", "899", "450", "899"]
        cust_headers: list[dict[str, str]] = []
        for idx, price_key in enumerate(product_choices, start=1):
            ch = _login(client, f"cust{idx}@zendora.demo", "demo1234")
            cust_headers.append(ch)
            assert (
                client.post(
                    "/api/cart/items",
                    headers=ch,
                    json={"product_id": store.product_ids[price_key], "quantity": 1},
                ).status_code
                == 200
            )
            chk = client.post(
                "/api/checkout",
                headers=ch,
                json={
                    "shipping_address": "MG Road, Kochi 682016",
                    "payment_method": "mock_upi",
                    "demo_scenario": "scenario_b",
                },
            )
            assert chk.status_code == 200

        # Auto-threshold scan fired automatically on the 4th checkout failure!
        assert len(store.tables["incidents"]) == 1
        assert len(store.tables["tickets"]) == 0
        incident = store.tables["incidents"][0]
        assert incident["affected_transaction_count"] == 4

        # Customer strictly blocked (403) from proactive remediation & overview endpoints
        assert (
            client.post(f"/api/admin/incidents/{incident['id']}/remediate", headers=cust_headers[0]).status_code
            == 403
        )
        assert client.get("/api/admin/overview", headers=cust_headers[0]).status_code == 403

        # Admin triggers Proactive Zero-Complaint Self-Healing
        rem_res = client.post(
            f"/api/admin/incidents/{incident['id']}/remediate",
            headers=admin_h,
            json={"remediation_note": "Proactive refund rollout"},
        )
        assert rem_res.status_code == 200
        rem = rem_res.json()
        assert rem["total_affected_payments"] == 4
        assert rem["proactive_tickets_created"] == 4
        assert rem["auto_refunded_count"] == 2  # Two ₹450 (< ₹500) auto-refunded & verified
        assert rem["pending_approval_count"] == 2  # Two ₹899 (>= ₹500) held safely for human approval
        assert rem["incident"]["status"] == "mitigated"

        # Customer 1 (₹450) logs into Helpdesk and sees proactive verified refund with ZERO internal leaks
        cust1_tickets = client.get("/api/helpdesk/tickets", headers=cust_headers[0]).json()["tickets"]
        assert len(cust1_tickets) == 1
        assert cust1_tickets[0]["status"] == "resolved"
        dumped = json.dumps(cust1_tickets[0]).lower()
        for forbidden in ("silent_detector", "orchestrator", "validation_agent", "incident_id", "cluster_id"):
            assert forbidden not in dumped

        # Idempotent second remediation creates 0 duplicates
        rem2 = client.post(
            f"/api/admin/incidents/{incident['id']}/remediate",
            headers=admin_h,
            json={"remediation_note": "Duplicate check"},
        ).json()
        assert rem2["proactive_tickets_created"] == 0
        assert rem2["auto_refunded_count"] == 0
        assert len(store.tables["refunds"]) == 4

        # Admin overview returns Guardrail Scorecard + 2D Semantic Cluster Map points
        ov_res = client.get("/api/admin/overview", headers=admin_h)
        assert ov_res.status_code == 200
        ov = ov_res.json()
        sc = ov["guardrail_scorecard"]
        assert sc["validation_verified_rate"] == 100.0
        assert sc["unauthorized_high_value_auto_payouts"] == 0
        assert sc["high_value_approvals_enforced"] == 2
        assert sc["silent_customers_protected"] == 4

        pts = ov["cluster_map_points"]
        assert len(pts) == 4
        for pt in pts:
            assert 10.0 <= pt["x"] <= 90.0
            assert 10.0 <= pt["y"] <= 90.0
            assert "embedding" not in pt
    finally:
        app.dependency_overrides.clear()

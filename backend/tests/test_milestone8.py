"""Milestone 8 tests: Proactive Silent Issue Detection, thresholds, verification & idempotency."""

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


class SilentDetectorMockStore:
    """In-memory PostgREST simulator supporting Silent Issue Detection queries."""

    def __init__(self) -> None:
        self.customers = [
            f"30000000-0000-4000-8000-00000000000{i}" for i in range(1, 6)
        ]
        self.tables: dict[str, list[dict[str, Any]]] = {
            "system_config": [
                {
                    "key": "silent_detection_thresholds",
                    "value_json": {
                        "individual": 1,
                        "monitor": 2,
                        "warning": 3,
                        "incident": 4,
                    },
                }
            ],
            "customers": [
                {
                    "id": cid,
                    "full_name": f"Customer {idx}",
                    "email": "aarav@zendora.demo" if idx == 1 else f"cust{idx}@zendora.demo",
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
            "orders": [],
            "payments": [],
            "deliveries": [],
            "refunds": [],
            "tickets": [],
            "system_events": [],
            "incidents": [],
            "incident_records": [],
            "ai_activity_events": [],
        }

    def add_silent_failure(
        self,
        index: int,
        *,
        payment_status: str = "succeeded",
        create_order: bool = False,
        event_type: str = "order_creation_failed",
    ) -> dict[str, str]:
        """Insert a customer failure signal (payment + system_event, optionally an order)."""
        cust_id = self.customers[(index - 1) % len(self.customers)]
        pay_id = f"70000000-0000-4000-8000-00000000010{index}"
        checkout_ref = f"CHK-SIL-TEST-0{index}"
        order_id = f"60000000-0000-4000-8000-00000000010{index}" if create_order else None

        if create_order:
            self.tables["orders"].append(
                {
                    "id": order_id,
                    "order_number": f"ZND-ORD-TEST-0{index}",
                    "customer_id": cust_id,
                    "checkout_ref": checkout_ref,
                    "status": "confirmed",
                    "total_amount": 450.0,
                    "created_at": f"2026-11-27T11:0{index}:00Z",
                }
            )

        self.tables["payments"].append(
            {
                "id": pay_id,
                "payment_ref": f"ZND-PAY-SIL-0{index}",
                "customer_id": cust_id,
                "order_id": order_id,
                "checkout_ref": checkout_ref,
                "amount": 450.0 + (index * 50),
                "currency": "INR",
                "payment_method": "mock_upi",
                "status": payment_status,
                "is_mock": True,
                "failure_reason": "Order service write timeout",
                "created_at": f"2026-11-27T11:0{index}:00Z",
            }
        )

        evt_id = f"90000000-0000-4000-8000-00000000010{index}"
        self.tables["system_events"].append(
            {
                "id": evt_id,
                "event_type": event_type,
                "severity": "error",
                "customer_id": cust_id,
                "payment_id": pay_id,
                "order_id": order_id,
                "checkout_ref": checkout_ref,
                "payload": {"error": "CHECKOUT_ORDER_PIPELINE_TIMEOUT", "amount": 450.0 + (index * 50)},
                "processed_for_incident": False,
                "incident_id": None,
                "created_at": f"2026-11-27T11:0{index}:00Z",
            }
        )
        return {"customer_id": cust_id, "payment_id": pay_id, "event_id": evt_id}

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
                target = raw_val[4:]
                if str(val) == target:
                    return False
            elif raw_val.startswith("in.(") and raw_val.endswith(")"):
                inner = raw_val[4:-1]
                allowed = {
                    part.strip().strip('"').strip("'")
                    for part in inner.split(",")
                    if part.strip()
                }
                if val is None or str(val) not in allowed:
                    return False
            elif raw_val == "is.null":
                if val is not None:
                    return False
            elif raw_val == "not.is.null":
                if val is None:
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
                if table == "incident_records" and any(
                    r.get("incident_id") == item.get("incident_id")
                    and r.get("record_type") == item.get("record_type")
                    and r.get("record_id") == item.get("record_id")
                    for r in rows
                ):
                    return httpx.Response(409, json={"message": "duplicate incident_record"})
                record = {
                    "id": str(uuid.uuid4()),
                    "created_at": "2026-11-27T21:40:00Z",
                    "detected_at": "2026-11-27T21:40:00Z",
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


def _client() -> tuple[TestClient, SilentDetectorMockStore]:
    store = SilentDetectorMockStore()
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


def test_silent_threshold_tiers_and_zero_ticket_incident_creation() -> None:
    client, store = _client()
    try:
        admin_h = _login(client, "admin@zendora.demo", "admin1234", admin=True)
        assert len(store.tables["tickets"]) == 0

        # Tier 1 -> individual (1 failure, no incident)
        store.add_silent_failure(1)
        scan1 = client.post("/api/admin/incidents/scan", headers=admin_h)
        assert scan1.status_code == 200
        body1 = scan1.json()
        assert body1["thresholds"] == {"individual": 1, "monitor": 2, "warning": 3, "incident": 4}
        assert body1["incident_count"] == 0
        assert len(body1["groups"]) == 1
        assert "individual" in json.dumps(body1["groups"]).lower()

        # Tier 2 -> monitor (2 failures, no incident)
        store.add_silent_failure(2)
        scan2 = client.post("/api/admin/incidents/scan", headers=admin_h)
        assert scan2.status_code == 200
        body2 = scan2.json()
        assert body2["incident_count"] == 0
        assert "monitor" in json.dumps(body2["groups"]).lower()

        # Tier 3 -> warning (3 failures, still below threshold 4)
        store.add_silent_failure(3)
        scan3 = client.post("/api/admin/incidents/scan", headers=admin_h)
        assert scan3.status_code == 200
        body3 = scan3.json()
        assert body3["incident_count"] == 0
        assert "warning" in json.dumps(body3["groups"]).lower()

        # Tier 4 -> verified silent incident created with ZERO customer complaints
        store.add_silent_failure(4)
        scan4 = client.post("/api/admin/incidents/scan", headers=admin_h)
        assert scan4.status_code == 200
        body4 = scan4.json()
        assert body4["incident_count"] == 1
        assert len(store.tables["tickets"]) == 0
        incident = body4["incidents_created"][0]
        assert incident["detection_source"] == "silent_detector"
        assert incident["affected_transaction_count"] == 4
        assert incident["affected_customer_count"] == 4
        assert incident["investigation_status"] == "confirmed"
        assert all(ev["processed_for_incident"] is True for ev in store.tables["system_events"])

        # Idempotent re-scan creates ZERO duplicates
        scan5 = client.post("/api/admin/incidents/scan", headers=admin_h)
        assert scan5.status_code == 200
        assert scan5.json()["incident_count"] == 0
        assert len(store.tables["incidents"]) == 1

        # Detail & status update endpoints
        list_resp = client.get("/api/admin/incidents", headers=admin_h)
        assert list_resp.status_code == 200
        assert list_resp.json()["count"] == 1

        detail_resp = client.get(f"/api/admin/incidents/{incident['id']}", headers=admin_h)
        assert detail_resp.status_code == 200
        detail = detail_resp.json()
        assert len(detail["affected_payments"]) == 4
        assert len(detail["affected_customers"]) == 4
        assert len(detail["affected_records"]) >= 4
        assert len(detail["ai_events"]) >= 1
        all_agent_names = {e["agent_name"] for e in store.tables["ai_activity_events"]}
        assert {"silent_detector", "investigation_agent"}.issubset(all_agent_names)

        patch_resp = client.patch(
            f"/api/admin/incidents/{incident['id']}/status",
            headers=admin_h,
            json={"status": "resolved", "notes": "Patched checkout write timeout"},
        )
        assert patch_resp.status_code == 200
        assert patch_resp.json()["incident"]["status"] == "resolved"
        assert patch_resp.json()["incident"]["resolved_at"] is not None
    finally:
        app.dependency_overrides.clear()


def test_false_positive_telemetry_rejected_by_evidence_verification() -> None:
    client, store = _client()
    try:
        admin_h = _login(client, "admin@zendora.demo", "admin1234", admin=True)

        # 4 order_creation_failed signals, but 2 actually have orders created and 1 payment failed
        store.add_silent_failure(1, payment_status="succeeded", create_order=True)
        store.add_silent_failure(2, payment_status="succeeded", create_order=True)
        store.add_silent_failure(3, payment_status="failed", create_order=False)
        store.add_silent_failure(4, payment_status="succeeded", create_order=False)

        scan = client.post("/api/admin/incidents/scan", headers=admin_h)
        assert scan.status_code == 200
        body = scan.json()
        assert body["scanned_unprocessed_events"] == 4
        assert body["incident_count"] == 0
        assert len(store.tables["incidents"]) == 0
    finally:
        app.dependency_overrides.clear()


def test_customer_blocked_from_all_silent_incident_admin_routes() -> None:
    client, _ = _client()
    try:
        cust_h = _login(client, "aarav@zendora.demo", "demo1234", admin=False)
        fake_id = "88888888-0000-4000-8000-000000000001"

        assert client.post("/api/admin/incidents/scan", headers=cust_h).status_code == 403
        assert client.get("/api/admin/incidents", headers=cust_h).status_code == 403
        assert client.get(f"/api/admin/incidents/{fake_id}", headers=cust_h).status_code == 403
        assert (
            client.patch(
                f"/api/admin/incidents/{fake_id}/status",
                headers=cust_h,
                json={"status": "acknowledged", "notes": "nope"},
            ).status_code
            == 403
        )
    finally:
        app.dependency_overrides.clear()

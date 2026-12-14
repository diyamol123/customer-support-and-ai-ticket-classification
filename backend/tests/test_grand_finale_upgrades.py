"""Tests for Grand Finale upgrades:
1. Evidence-Corrected & Explainable Ticket Classification (with customer isolation).
2. 1-Click Save-Sale Missing-Order Recovery (+ ValidationAgent + idempotency + duplicate protection).
3. Read-Only Counterfactual Policy Threshold What-If ROI Simulator + Overview Revenue Saved KPI.
"""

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


class GrandFinaleMockStore:
    """In-memory PostgREST simulator covering reclassification, save-sale recovery, and simulator."""

    def __init__(self) -> None:
        self.cust_reclass_id = "30000000-0000-4000-8000-000000000011"
        self.cust_recovery_id = "30000000-0000-4000-8000-000000000012"
        self.cust_dup_id = "30000000-0000-4000-8000-000000000013"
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
                    "id": self.cust_reclass_id,
                    "full_name": "Reclass Tester",
                    "email": "reclass@zendora.demo",
                    "password_hash": hash_password("demo1234"),
                },
                {
                    "id": self.cust_recovery_id,
                    "full_name": "Recovery Tester",
                    "email": "recovery@zendora.demo",
                    "password_hash": hash_password("demo1234"),
                },
                {
                    "id": self.cust_dup_id,
                    "full_name": "Dup Tester",
                    "email": "dup@zendora.demo",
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
                    "title": "Auto < 500",
                    "content": "Auto refund strictly below 500 INR.",
                    "auto_refund_limit": 500.0,
                    "is_active": True,
                },
                {
                    "id": "50000000-0000-4000-8000-000000000002",
                    "policy_code": "POL-REF-02",
                    "category": "refund",
                    "title": "Approval >= 500",
                    "content": "Approval required >= 500 INR.",
                    "auto_refund_limit": 500.0,
                    "is_active": True,
                },
                {
                    "id": "50000000-0000-4000-8000-000000000003",
                    "policy_code": "POL-PAY-01",
                    "category": "payment",
                    "title": "Payment Captured Without Order",
                    "content": "Captured payment without order.",
                    "auto_refund_limit": None,
                    "is_active": True,
                },
                {
                    "id": "50000000-0000-4000-8000-000000000005",
                    "policy_code": "POL-DEL-01",
                    "category": "delivery",
                    "title": "Delivery Policy",
                    "content": "Delivery status tracking.",
                    "auto_refund_limit": None,
                    "is_active": True,
                },
            ],
            "products": [
                {
                    "id": "20000000-0000-4000-8000-000000000001",
                    "sku": "ZND-SKU-001",
                    "name": "Zendora Pulse Wireless Headphones",
                    "slug": "pulse-headphones",
                    "price": 450.0,
                    "stock_quantity": 20,
                    "is_active": True,
                },
                {
                    "id": "20000000-0000-4000-8000-000000000003",
                    "sku": "ZND-SKU-003",
                    "name": "Zendora SmartWatch Active S2",
                    "slug": "smartwatch-active-s2",
                    "price": 750.0,
                    "stock_quantity": 12,
                    "is_active": True,
                },
            ],
            "orders": [
                {
                    "id": "60000000-0000-4000-8000-000000000090",
                    "order_number": "ZND-ORD-DUP-1",
                    "customer_id": "30000000-0000-4000-8000-000000000013",
                    "checkout_ref": "CHK-DUP-750",
                    "total_amount": 750.0,
                    "status": "confirmed",
                    "shipping_address": "10 MG Road, Kochi",
                }
            ],
            "order_items": [],
            "deliveries": [],
            "payments": [
                {
                    "id": "70000000-0000-4000-8000-000000000011",
                    "payment_ref": "ZND-PAY-RECLASS-450",
                    "customer_id": self.cust_reclass_id,
                    "order_id": None,
                    "checkout_ref": "CHK-RECLASS-450",
                    "amount": 450.0,
                    "currency": "INR",
                    "payment_method": "mock_upi",
                    "status": "succeeded",
                    "demo_scenario": "scenario_b",
                    "created_at": "2026-11-28T06:00:00Z",
                },
                {
                    "id": "70000000-0000-4000-8000-000000000012",
                    "payment_ref": "ZND-PAY-RECOVER-750",
                    "customer_id": self.cust_recovery_id,
                    "order_id": None,
                    "checkout_ref": "CHK-RECOVER-750",
                    "amount": 750.0,
                    "currency": "INR",
                    "payment_method": "mock_upi",
                    "status": "succeeded",
                    "demo_scenario": "scenario_b",
                    "created_at": "2026-11-28T06:05:00Z",
                },
                {
                    "id": "70000000-0000-4000-8000-000000000013",
                    "payment_ref": "ZND-PAY-DUP-1",
                    "customer_id": self.cust_dup_id,
                    "order_id": "60000000-0000-4000-8000-000000000090",
                    "checkout_ref": "CHK-DUP-750",
                    "amount": 750.0,
                    "currency": "INR",
                    "payment_method": "mock_card",
                    "status": "succeeded",
                    "demo_scenario": "scenario_c",
                    "created_at": "2026-11-28T06:10:00Z",
                },
                {
                    "id": "70000000-0000-4000-8000-000000000014",
                    "payment_ref": "ZND-PAY-DUP-2",
                    "customer_id": self.cust_dup_id,
                    "order_id": None,
                    "checkout_ref": "CHK-DUP-750",
                    "amount": 750.0,
                    "currency": "INR",
                    "payment_method": "mock_card",
                    "status": "succeeded",
                    "demo_scenario": "scenario_c",
                    "created_at": "2026-11-28T06:10:02Z",
                },
            ],
            "refunds": [],
            "human_approval_requests": [],
            "system_events": [
                {
                    "id": "90000000-0000-4000-8000-000000000011",
                    "event_type": "order_creation_failed",
                    "payment_id": "70000000-0000-4000-8000-000000000011",
                    "order_id": None,
                    "checkout_ref": "CHK-RECLASS-450",
                    "payload": {"product_sku": "ZND-SKU-001", "amount": 450.0},
                },
                {
                    "id": "90000000-0000-4000-8000-000000000012",
                    "event_type": "order_creation_failed",
                    "payment_id": "70000000-0000-4000-8000-000000000012",
                    "order_id": None,
                    "checkout_ref": "CHK-RECOVER-750",
                    "payload": {
                        "product_sku": "ZND-SKU-003",
                        "amount": 750.0,
                        "shipping_address": "42 Marine Drive, Ernakulam, Kochi 682011",
                    },
                },
            ],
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
            select_cols = params.get("select")
            if select_cols and select_cols != "*":
                wanted = {c.strip() for c in select_cols.split(",") if c.strip()}
                matched = [{k: v for k, v in r.items() if k in wanted} for r in matched]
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
                    "created_at": "2026-11-28T06:40:00Z",
                    "updated_at": "2026-11-28T06:40:00Z",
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


def _client() -> tuple[TestClient, GrandFinaleMockStore]:
    store = GrandFinaleMockStore()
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


def test_evidence_based_reclassification_and_customer_isolation() -> None:
    client, store = _client()
    try:
        cust_h = _login(client, "reclass@zendora.demo", "demo1234")
        admin_h = _login(client, "admin@zendora.demo", "admin1234", admin=True)

        # Customer phrases complaint like a late shipment ("parcel delivery is late / courier"),
        # while backend actually has an orphan payment with zero order created!
        res = client.post(
            "/api/helpdesk/tickets",
            headers=cust_h,
            json={
                "channel": "chat",
                "subject": "Parcel delivery hasn't arrived yet",
                "message": "My package delivery is late and the courier has not delivered it for my ₹450 purchase.",
                "payment_id": "70000000-0000-4000-8000-000000000011",
            },
        )
        assert res.status_code == 201
        cust_ticket = res.json()["ticket"]
        assert cust_ticket["status"] == "resolved"

        # Strict customer boundary: zero internal classification/reclassification leaks
        dumped_customer = json.dumps(cust_ticket).lower()
        for forbidden in (
            "corrected_by_evidence",
            "reclassified",
            "orders_fulfillment",
            "classification_agent",
            "sla_target_minutes",
            "initial_category",
        ):
            assert forbidden not in dumped_customer

        # Admin sees evidence-corrected classification + telemetry event
        admin_tickets = client.get("/api/admin/tickets", headers=admin_h).json()["tickets"]
        t = next(x for x in admin_tickets if x["id"] == cust_ticket["id"])
        assert t["category"] == "order_creation"
        assert t["department"] == "orders_fulfillment"

        cls_meta = t["ai_summary"]["classification"]
        assert cls_meta["initial_category"] == "delivery"
        assert cls_meta["category"] == "order_creation"
        assert cls_meta["corrected_by_evidence"] is True
        assert cls_meta["confidence"] >= 0.96
        assert isinstance(cls_meta["sla_target_minutes"], int)
        assert "delivery -> order_creation" in cls_meta["rationale"]

        evts = client.get(f"/api/admin/tickets/{t['id']}/events", headers=admin_h).json()["events"]
        reclass_evt = next(
            (e for e in evts if e.get("operation") == "evidence_based_reclassification"),
            None,
        )
        assert reclass_evt is not None
        assert reclass_evt["decision"] == "reclassified:delivery->order_creation"
        assert "ZND-PAY-RECLASS-450" in reclass_evt["retrieved_record_refs"]
    finally:
        app.dependency_overrides.clear()


def test_save_sale_missing_order_recovery_and_policy_what_if_simulator() -> None:
    client, store = _client()
    try:
        reclass_h = _login(client, "reclass@zendora.demo", "demo1234")
        recover_h = _login(client, "recovery@zendora.demo", "demo1234")
        dup_h = _login(client, "dup@zendora.demo", "demo1234")
        admin_h = _login(client, "admin@zendora.demo", "admin1234", admin=True)

        # 1) One <500 auto-refund ticket (₹450) — delivery phrasing reclassified to order_creation
        assert (
            client.post(
                "/api/helpdesk/tickets",
                headers=reclass_h,
                json={
                    "channel": "chat",
                    "subject": "Parcel delivery hasn't arrived",
                    "message": "My package delivery is late for my ₹450 item.",
                    "payment_id": "70000000-0000-4000-8000-000000000011",
                },
            ).status_code
            == 201
        )

        # 2) One >=500 orphan payment missing order (₹750 SmartWatch) -> pending_approval
        t_rec = client.post(
            "/api/helpdesk/tickets",
            headers=recover_h,
            json={
                "channel": "chat",
                "subject": "Paid ₹750 for SmartWatch, order missing",
                "message": "₹750 debited via UPI but no order confirmed.",
                "payment_id": "70000000-0000-4000-8000-000000000012",
            },
        )
        assert t_rec.status_code == 201
        assert t_rec.json()["ticket"]["status"] == "pending_approval"

        # 3) One >=500 duplicate charge (₹750) -> pending_approval (must NOT allow Save-Sale!)
        t_dup = client.post(
            "/api/helpdesk/tickets",
            headers=dup_h,
            json={
                "channel": "chat",
                "subject": "Charged twice ₹750",
                "message": "I was charged twice for my order ZND-ORD-DUP-1.",
                "payment_id": "70000000-0000-4000-8000-000000000014",
            },
        )
        assert t_dup.status_code == 201
        assert t_dup.json()["ticket"]["status"] == "pending_approval"

        approvals = client.get("/api/admin/approvals", headers=admin_h).json()["approvals"]
        assert len(approvals) == 2
        orphan_app = next(
            a for a in approvals if a["payment_id"] == "70000000-0000-4000-8000-000000000012"
        )
        dup_app = next(
            a for a in approvals if a["payment_id"] == "70000000-0000-4000-8000-000000000014"
        )

        # Policy Simulator BEFORE Save-Sale recovery:
        # 3 refunds total: ₹450 (completed), ₹750 (pending_approval), ₹750 (pending_approval)
        # Customer is strictly blocked (403)
        assert client.get("/api/admin/policy-simulation?threshold=500", headers=recover_h).status_code == 403
        assert (
            client.post(f"/api/admin/approvals/{orphan_app['id']}/recover-order", headers=recover_h).status_code
            == 403
        )

        sim_250 = client.get("/api/admin/policy-simulation?threshold=250", headers=admin_h).json()
        sim_500 = client.get("/api/admin/policy-simulation?threshold=500", headers=admin_h).json()
        sim_1000 = client.get("/api/admin/policy-simulation?threshold=1000", headers=admin_h).json()

        assert sim_250["would_auto_resolve_count"] == 0
        assert sim_250["would_require_human_count"] == 3
        assert sim_500["would_auto_resolve_count"] == 1
        assert sim_500["would_require_human_count"] == 2
        assert sim_500["automation_rate_pct"] == 33.3
        assert sim_1000["would_auto_resolve_count"] == 3
        assert sim_1000["automation_rate_pct"] == 100.0
        assert sim_1000["autonomous_exposure_inr"] == 1950.0
        assert sim_1000["read_only_simulation"] is True

        # Save-Sale MUST reject duplicate payment (409) because an order already exists for CHK-DUP-750
        dup_rec = client.post(
            f"/api/admin/approvals/{dup_app['id']}/recover-order",
            headers=admin_h,
            json={"admin_notes": "Should fail"},
        )
        assert dup_rec.status_code == 409

        # Admin clicks 1-Click Save-Sale Order Recovery on orphan ₹750 SmartWatch payment!
        stock_before = next(
            p["stock_quantity"]
            for p in store.tables["products"]
            if p["sku"] == "ZND-SKU-003"
        )
        rec = client.post(
            f"/api/admin/approvals/{orphan_app['id']}/recover-order",
            headers=admin_h,
            json={"admin_notes": "Verified stock and recovered SmartWatch order"},
        )
        assert rec.status_code == 200
        body = rec.json()
        assert body["decision"] == "order_recovered"
        assert body["validation_outcome"] == "VERIFIED"
        assert body["revenue_saved_inr"] == 750.0
        assert body["order"]["status"] == "confirmed"
        assert body["order"]["order_number"].startswith("ZND-ORD-")
        assert body["delivery"]["tracking_number"].startswith("ZND-TRK-")
        assert body["refund"]["status"] == "rejected"
        assert body["refund"]["validation_status"] == "verified"

        # Payment linked & product inventory decremented
        linked_pay = next(
            p for p in store.tables["payments"] if p["id"] == "70000000-0000-4000-8000-000000000012"
        )
        assert linked_pay["order_id"] == body["order"]["id"]
        assert linked_pay["status"] == "succeeded"
        stock_after = next(
            p["stock_quantity"]
            for p in store.tables["products"]
            if p["sku"] == "ZND-SKU-003"
        )
        assert stock_after == stock_before - 1

        # Second recovery click must return 409 Conflict (already processed)
        assert (
            client.post(
                f"/api/admin/approvals/{orphan_app['id']}/recover-order",
                headers=admin_h,
            ).status_code
            == 409
        )

        # Customer sees customer-safe tracking number & resolved order without internal agent leakage
        cust_tickets = client.get("/api/helpdesk/tickets", headers=recover_h).json()["tickets"]
        assert len(cust_tickets) == 1
        assert cust_tickets[0]["status"] == "resolved"
        assert body["order"]["order_number"] in cust_tickets[0]["customer_safe_reply"]
        assert body["delivery"]["tracking_number"] in cust_tickets[0]["customer_safe_reply"]
        assert "validation_agent" not in json.dumps(cust_tickets[0]).lower()

        # Overview scorecard reflects Save-Sale Revenue Saved + Reclassified Ticket count
        ov = client.get("/api/admin/overview", headers=admin_h).json()
        sc = ov["guardrail_scorecard"]
        assert sc["recovered_orders_count"] == 1
        assert sc["revenue_saved_inr"] == 750.0
        assert sc["reclassified_tickets_count"] == 1

        # Policy Simulator post-recovery excludes superseded recovered order from refund liability
        sim_after = client.get("/api/admin/policy-simulation?threshold=500", headers=admin_h).json()
        assert sim_after["total_refund_cases_analyzed"] == 2
        assert sim_after["superseded_recovered_orders_count"] == 1
    finally:
        app.dependency_overrides.clear()

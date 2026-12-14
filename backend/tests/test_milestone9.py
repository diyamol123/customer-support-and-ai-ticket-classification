"""Milestone 9 tests: Semantic Complaint Clustering, growth monitoring, DB root-cause verification & false-alarm rejection."""

import json
import uuid
from typing import Any
import httpx
from fastapi.testclient import TestClient

from app.ai.gemini_client import GeminiClient
from app.core.config import Settings
from app.core.security import hash_password
from app.db.supabase_client import SupabaseClient
from app.dependencies import get_db
from app.main import app
from app.services.clustering_service import compute_complaint_embedding


class ClusteringMockStore:
    """In-memory PostgREST simulator supporting semantic clustering & DB verification."""

    def __init__(self) -> None:
        self.customers = [
            f"30000000-0000-4000-8000-00000000000{i}" for i in range(1, 8)
        ]
        self.tables: dict[str, list[dict[str, Any]]] = {
            "system_config": [
                {
                    "key": "auto_refund_max_amount",
                    "value_json": {"amount": 500, "currency": "INR", "strict_less_than": True},
                },
                {
                    "key": "semantic_clustering",
                    "value_json": {
                        "similarity_threshold": 0.78,
                        "auto_investigate_cluster_size": 3,
                    },
                },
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
            "policies": [
                {
                    "id": "50000000-0000-4000-8000-000000000001",
                    "policy_code": "POL-REF-01",
                    "category": "refund",
                    "title": "Automatic Refund < 500",
                    "content": "Strictly below 500 INR.",
                    "auto_refund_limit": 500.0,
                    "is_active": True,
                },
                {
                    "id": "50000000-0000-4000-8000-000000000002",
                    "policy_code": "POL-REF-02",
                    "category": "refund",
                    "title": "Human Approval >= 500",
                    "content": "Requires approval >= 500 INR.",
                    "auto_refund_limit": 500.0,
                    "is_active": True,
                },
                {
                    "id": "50000000-0000-4000-8000-000000000005",
                    "policy_code": "POL-DEL-01",
                    "category": "delivery",
                    "title": "Delivery Delay Policy",
                    "content": "Track delayed parcel.",
                    "auto_refund_limit": None,
                    "is_active": True,
                },
            ],
            # Customers 1, 2, 3 have high-value succeeded payments with NO orders (Scenario B >= 500)
            "payments": [
                {
                    "id": f"70000000-0000-4000-8000-00000000010{i}",
                    "payment_ref": f"ZND-PAY-CLU-0{i}",
                    "customer_id": self.customers[i - 1],
                    "order_id": None,
                    "checkout_ref": f"CHK-CLU-0{i}",
                    "amount": 750.0,
                    "currency": "INR",
                    "payment_method": "mock_upi",
                    "status": "succeeded",
                    "is_mock": True,
                    "failure_reason": "Order service write timeout",
                    "created_at": f"2026-11-27T10:0{i}:00Z",
                }
                for i in range(1, 4)
            ]
            + [
                # Customer 4: delayed delivery order
                {
                    "id": "70000000-0000-4000-8000-000000000104",
                    "payment_ref": "ZND-PAY-DEL-04",
                    "customer_id": self.customers[3],
                    "order_id": "60000000-0000-4000-8000-000000000104",
                    "checkout_ref": "CHK-DEL-04",
                    "amount": 1299.0,
                    "currency": "INR",
                    "payment_method": "mock_upi",
                    "status": "succeeded",
                    "is_mock": True,
                    "created_at": "2026-11-27T10:04:00Z",
                },
                # Customer 5: duplicate payment
                {
                    "id": "70000000-0000-4000-8000-000000000105",
                    "payment_ref": "ZND-PAY-DUP-05A",
                    "customer_id": self.customers[4],
                    "order_id": "60000000-0000-4000-8000-000000000105",
                    "checkout_ref": "CHK-DUP-05",
                    "amount": 399.0,
                    "currency": "INR",
                    "payment_method": "mock_card",
                    "status": "succeeded",
                    "is_mock": True,
                    "created_at": "2026-11-27T10:05:00Z",
                },
                {
                    "id": "70000000-0000-4000-8000-000000000106",
                    "payment_ref": "ZND-PAY-DUP-05B",
                    "customer_id": self.customers[4],
                    "order_id": None,
                    "checkout_ref": "CHK-DUP-05",
                    "amount": 399.0,
                    "currency": "INR",
                    "payment_method": "mock_card",
                    "status": "succeeded",
                    "is_mock": True,
                    "created_at": "2026-11-27T10:06:00Z",
                },
            ],
            "orders": [
                {
                    "id": "60000000-0000-4000-8000-000000000104",
                    "order_number": "ZND-ORD-DEL-04",
                    "customer_id": self.customers[3],
                    "checkout_ref": "CHK-DEL-04",
                    "total_amount": 1299.0,
                    "status": "shipped",
                    "created_at": "2026-11-27T10:04:00Z",
                },
                {
                    "id": "60000000-0000-4000-8000-000000000105",
                    "order_number": "ZND-ORD-DUP-05",
                    "customer_id": self.customers[4],
                    "checkout_ref": "CHK-DUP-05",
                    "total_amount": 399.0,
                    "status": "confirmed",
                    "created_at": "2026-11-27T10:05:00Z",
                },
            ],
            "deliveries": [
                {
                    "id": "62000000-0000-4000-8000-000000000104",
                    "order_id": "60000000-0000-4000-8000-000000000104",
                    "tracking_number": "ZND-TRK-DEL-04",
                    "status": "delayed",
                    "current_hub": "Kochi Central Sorting Hub",
                    "delay_reason": "Weather backlog",
                }
            ],
            "refunds": [],
            "human_approval_requests": [],
            "system_events": [
                {
                    "id": f"90000000-0000-4000-8000-00000000010{i}",
                    "event_type": "order_creation_failed",
                    "severity": "error",
                    "customer_id": self.customers[i - 1],
                    "payment_id": f"70000000-0000-4000-8000-00000000010{i}",
                    "order_id": None,
                    "checkout_ref": f"CHK-CLU-0{i}",
                    "payload": {"error": "DB_WRITE_TIMEOUT"},
                    "processed_for_incident": True,
                }
                for i in range(1, 4)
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
            elif raw_val == "is.null":
                if val is not None:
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
                    "created_at": "2026-11-27T21:45:00Z",
                    "updated_at": "2026-11-27T21:45:00Z",
                    "detected_at": "2026-11-27T21:45:00Z",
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


def _client() -> tuple[TestClient, ClusteringMockStore]:
    store = ClusteringMockStore()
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


def test_semantic_paraphrase_clustering_growth_and_verified_root_cause() -> None:
    client, store = _client()
    try:
        c1_h = _login(client, "aarav@zendora.demo", "demo1234")
        c2_h = _login(client, "cust2@zendora.demo", "demo1234")
        c3_h = _login(client, "cust3@zendora.demo", "demo1234")
        c4_h = _login(client, "cust4@zendora.demo", "demo1234")
        c5_h = _login(client, "cust5@zendora.demo", "demo1234")
        admin_h = _login(client, "admin@zendora.demo", "admin1234", admin=True)

        # 3 customers submit different paraphrases of payment-without-order
        r1 = client.post(
            "/api/helpdesk/tickets",
            headers=c1_h,
            json={
                "channel": "chat",
                "subject": "Paid via UPI, order missing",
                "message": "I paid ₹750 via UPI and money was deducted, yet no order appeared.",
            },
        )
        assert r1.status_code == 201
        t1 = r1.json()["ticket"]
        # Strict privacy: customer response NEVER leaks cluster_id, embedding, or incident_id
        for forbidden in ("cluster_id", "embedding", "incident_id", "ai_summary", "verified_root_cause"):
            assert forbidden not in t1

        r2 = client.post(
            "/api/helpdesk/tickets",
            headers=c2_h,
            json={
                "channel": "chat",
                "subject": "Amount debited without creating order",
                "message": "Checkout card charge succeeded and amount was debited, but the order was never created.",
            },
        )
        assert r2.status_code == 201
        assert len(store.tables["semantic_clusters"]) == 1
        assert store.tables["semantic_clusters"][0]["complaint_count"] == 2
        assert store.tables["semantic_clusters"][0]["investigation_status"] == "monitoring"
        assert len(store.tables["incidents"]) == 0

        r3 = client.post(
            "/api/helpdesk/tickets",
            headers=c3_h,
            json={
                "channel": "email_sim",
                "subject": "Money taken on checkout, order not showing",
                "message": "Money was taken from my account after checkout finished without creating an order.",
            },
        )
        assert r3.status_code == 201
        assert len(store.tables["semantic_clusters"]) == 1
        cluster = store.tables["semantic_clusters"][0]
        assert cluster["complaint_count"] == 3
        assert len(cluster["growth_history"]) == 3
        assert cluster["investigation_status"] == "root_cause_verified"
        assert cluster["incident_id"] is not None
        assert len(store.tables["incidents"]) == 1

        incident = store.tables["incidents"][0]
        assert incident["detection_source"] == "cluster_trigger"
        assert incident["affected_customer_count"] == 3
        assert incident["investigation_status"] == "confirmed"

        # Unrelated issues (delivery delay & duplicate charge) stay in SEPARATE clusters
        r4 = client.post(
            "/api/helpdesk/tickets",
            headers=c4_h,
            json={
                "channel": "chat",
                "subject": "Delivery delayed at hub",
                "message": "My parcel shipment is stuck in transit and delayed beyond ETA.",
                "order_id": "60000000-0000-4000-8000-000000000104",
            },
        )
        r5 = client.post(
            "/api/helpdesk/tickets",
            headers=c5_h,
            json={
                "channel": "chat",
                "subject": "Charged twice on card",
                "message": "I was charged twice for the same checkout transaction.",
            },
        )
        assert r4.status_code == 201 and r5.status_code == 201
        assert len(store.tables["semantic_clusters"]) == 3

        # Admin cluster list & detail APIs
        list_resp = client.get("/api/admin/clusters", headers=admin_h)
        assert list_resp.status_code == 200
        assert list_resp.json()["count"] == 3

        detail_resp = client.get(f"/api/admin/clusters/{cluster['id']}", headers=admin_h)
        assert detail_resp.status_code == 200
        detail = detail_resp.json()
        assert len(detail["member_tickets"]) == 3
        assert detail["linked_incident"]["id"] == incident["id"]
        agents_logged = {e["agent_name"] for e in detail["ai_events"]}
        assert {"clustering_engine", "investigation_agent"}.issubset(agents_logged)

        # Idempotent batch run creates no duplicate links or incidents
        run_again = client.post("/api/admin/clusters/run", headers=admin_h)
        assert run_again.status_code == 200
        assert run_again.json()["processed_ticket_count"] == 0
        assert len(store.tables["incidents"]) == 1
    finally:
        app.dependency_overrides.clear()


def test_false_alarm_cluster_marks_no_common_cause_without_incident() -> None:
    client, store = _client()
    try:
        admin_h = _login(client, "admin@zendora.demo", "admin1234", admin=True)

        # Replace backend records for customers 1, 2, 3 with completely healthy delivered orders (no anomaly)
        store.tables["payments"] = []
        store.tables["system_events"] = []
        for idx in range(1, 4):
            cust_id = store.customers[idx - 1]
            ord_id = f"60000000-0000-4000-8000-00000000090{idx}"
            store.tables["orders"].append(
                {
                    "id": ord_id,
                    "order_number": f"ZND-ORD-OK-0{idx}",
                    "customer_id": cust_id,
                    "checkout_ref": f"CHK-OK-0{idx}",
                    "total_amount": 299.0,
                    "status": "delivered",
                }
            )
            store.tables["tickets"].append(
                {
                    "id": f"88000000-0000-4000-8000-00000000000{idx}",
                    "ticket_number": f"ZND-TKT-VAGUE-0{idx}",
                    "customer_id": cust_id,
                    "order_id": ord_id,
                    "channel": "chat",
                    "subject": "Account help question",
                    "description": "Please help check my account support status.",
                    "status": "open",
                    "category": "general",
                    "created_at": f"2026-11-27T12:0{idx}:00Z",
                }
            )

        run_resp = client.post("/api/admin/clusters/run", headers=admin_h)
        assert run_resp.status_code == 200
        body = run_resp.json()
        assert body["processed_ticket_count"] == 3
        assert body["incident_count"] == 0
        assert body["no_common_cause_count"] == 1
        assert len(store.tables["incidents"]) == 0
        assert store.tables["semantic_clusters"][0]["investigation_status"] == "no_common_cause"
    finally:
        app.dependency_overrides.clear()


def test_gemini_embed_text_and_customer_cluster_route_isolation() -> None:
    # 1. GeminiClient.embed_text parses and normalizes embedding vector, falls back on 429
    def _gem_handler(req: httpx.Request) -> httpx.Response:
        if "batchEmbedContents" in str(req.url):
            return httpx.Response(
                200,
                json={
                    "embeddings": [
                        {"values": [3.0, 4.0]},
                        {"values": [0.0, 5.0]},
                    ]
                },
            )
        if "rate-limit" in req.content.decode("utf-8"):
            return httpx.Response(429, json={"error": "rate_limit"})
        return httpx.Response(200, json={"embedding": {"values": [3.0, 4.0]}})

    gem = GeminiClient(
        Settings(
            app_name="Zendora API",
            app_env="test",
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="sb_secret_test",
            supabase_anon_key="sb_publishable_test",
            gemini_api_key="test-key",
        ),
        transport=httpx.MockTransport(_gem_handler),
    )
    vec = gem.embed_text("paid via upi no order")
    assert vec is not None and abs(vec[0] - 0.6) < 1e-5 and abs(vec[1] - 0.8) < 1e-5
    batch_vecs = gem.embed_batch(["text 1", "text 2"])
    assert len(batch_vecs) == 2 and batch_vecs[1] == [0.0, 1.0]
    fused = compute_complaint_embedding(
        "Paid via UPI", "No order appeared", category="order_creation", gemini_client=gem
    )
    assert len(fused) == 2 + 128
    assert abs(sum(x * x for x in fused) - 1.0) < 1e-3
    assert gem.embed_text("rate-limit") is None

    # 2. Customer strictly blocked (403) from all /api/admin/clusters endpoints
    client, _ = _client()
    try:
        cust_h = _login(client, "aarav@zendora.demo", "demo1234")
        fake_id = "88888888-0000-4000-8000-000000000001"
        assert client.post("/api/admin/clusters/run", headers=cust_h).status_code == 403
        assert client.get("/api/admin/clusters", headers=cust_h).status_code == 403
        assert client.get(f"/api/admin/clusters/{fake_id}", headers=cust_h).status_code == 403
        assert (
            client.post(f"/api/admin/clusters/{fake_id}/resolve-group", headers=cust_h).status_code
            == 403
        )
    finally:
        app.dependency_overrides.clear()


def test_verified_cluster_group_resolution_enforces_500_rule_and_rejects_false_alarms() -> None:
    client, store = _client()
    try:
        admin_h = _login(client, "admin@zendora.demo", "admin1234", admin=True)

        # Mix of < 500 (INR 450) and >= 500 (INR 750) across 3 distinct customers in open tickets
        store.tables["payments"] = [
            {
                "id": "70000000-0000-4000-8000-000000000451",
                "payment_ref": "ZND-PAY-GRP-450A",
                "customer_id": store.customers[0],
                "order_id": None,
                "checkout_ref": "CHK-GRP-1",
                "amount": 450.0,
                "currency": "INR",
                "payment_method": "mock_upi",
                "status": "succeeded",
                "is_mock": True,
                "created_at": "2026-11-28T06:00:00Z",
            },
            {
                "id": "70000000-0000-4000-8000-000000000452",
                "payment_ref": "ZND-PAY-GRP-399B",
                "customer_id": store.customers[1],
                "order_id": None,
                "checkout_ref": "CHK-GRP-2",
                "amount": 399.0,
                "currency": "INR",
                "payment_method": "mock_upi",
                "status": "succeeded",
                "is_mock": True,
                "created_at": "2026-11-28T06:01:00Z",
            },
            {
                "id": "70000000-0000-4000-8000-000000000753",
                "payment_ref": "ZND-PAY-GRP-750C",
                "customer_id": store.customers[2],
                "order_id": None,
                "checkout_ref": "CHK-GRP-3",
                "amount": 750.0,
                "currency": "INR",
                "payment_method": "mock_card",
                "status": "succeeded",
                "is_mock": True,
                "created_at": "2026-11-28T06:02:00Z",
            },
        ]
        tickets_seed = [
            (
                "91000000-0000-4000-8000-000000000001",
                "ZND-TKT-GRP-01",
                store.customers[0],
                "70000000-0000-4000-8000-000000000451",
                "Paid via UPI, order missing",
                "I paid ₹450 via UPI and money deducted, no order appeared.",
            ),
            (
                "91000000-0000-4000-8000-000000000002",
                "ZND-TKT-GRP-02",
                store.customers[1],
                "70000000-0000-4000-8000-000000000452",
                "Payment deducted without creating order",
                "Checkout charge went through on UPI, order never created.",
            ),
            (
                "91000000-0000-4000-8000-000000000003",
                "ZND-TKT-GRP-03",
                store.customers[2],
                "70000000-0000-4000-8000-000000000753",
                "Money taken on checkout, order not showing",
                "Paid ₹750 via card after checkout completed, order missing.",
            ),
        ]
        for tid, tnum, cid, pid, subj, desc in tickets_seed:
            store.tables["tickets"].append(
                {
                    "id": tid,
                    "ticket_number": tnum,
                    "customer_id": cid,
                    "payment_id": pid,
                    "channel": "chat",
                    "subject": subj,
                    "description": desc,
                    "status": "open",
                    "category": "order_creation",
                    "created_at": "2026-11-28T06:03:00Z",
                }
            )

        run_resp = client.post("/api/admin/clusters/run", headers=admin_h)
        assert run_resp.status_code == 200
        cluster = run_resp.json()["clusters"][0]
        assert cluster["investigation_status"] == "root_cause_verified"

        # Group-resolve executes < 500 refunds automatically, routes >= 500 to human approval!
        grp_resp = client.post(
            f"/api/admin/clusters/{cluster['id']}/resolve-group",
            headers=admin_h,
            json={"resolution_note": "Batch remediation after checkout timeout fix"},
        )
        assert grp_resp.status_code == 200
        grp = grp_resp.json()
        assert grp["resolved_count"] == 2
        assert grp["pending_approval_count"] == 1
        assert grp["escalated_count"] == 0
        # 2 auto-refunds (< 500) + 1 human_approved pending_approval (>= 500)
        auto_refs = [r for r in store.tables["refunds"] if r["refund_type"] == "automatic_ai"]
        human_refs = [r for r in store.tables["refunds"] if r["refund_type"] == "human_approved"]
        assert len(auto_refs) == 2 and all(r["validation_status"] == "verified" for r in auto_refs)
        assert len(human_refs) == 1 and human_refs[0]["status"] == "pending_approval"

        # False-alarm cluster ('no_common_cause') MUST be blocked (409) from group resolution
        false_cluster_id = "99999999-0000-4000-8000-000000000001"
        store.tables["semantic_clusters"].append(
            {
                "id": false_cluster_id,
                "cluster_code": "ZND-CLU-FALSE-01",
                "label": "Unverified vague noise",
                "summary": "No backend pattern",
                "category": "general",
                "complaint_count": 3,
                "investigation_status": "no_common_cause",
                "growth_history": [],
            }
        )
        blocked_resp = client.post(
            f"/api/admin/clusters/{false_cluster_id}/resolve-group",
            headers=admin_h,
            json={"resolution_note": "Should not allow"},
        )
        assert blocked_resp.status_code == 409
    finally:
        app.dependency_overrides.clear()

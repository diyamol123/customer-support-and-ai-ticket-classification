"""Comprehensive verification for Milestone 13 Innovations (1, 3, 4, 5, 6, 7, 8, 11, 12)
plus strict customer/admin isolation and zero production DB side-effects in Eval Lab.
"""

from datetime import datetime, timedelta, timezone
import json
from typing import Any, Iterator
import uuid
import httpx
from fastapi.testclient import TestClient
import pytest

from app.core.config import Settings, get_settings
from app.core.security import hash_password
from app.db.supabase_client import SupabaseClient
from app.dependencies import get_db
from app.main import app


@pytest.fixture(autouse=True)
def _offline_gemini(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep Milestone 13 tests offline, sub-second, and deterministic regardless of .env GEMINI_API_KEY."""
    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


class Milestone13MockStore:
    """In-memory PostgREST simulator supporting all 21 Zendora tables cleanly."""

    def __init__(self) -> None:
        self.cust_a_id = "30000000-0000-4000-8000-000000000101"
        self.cust_b_id = "30000000-0000-4000-8000-000000000102"
        self.pay_orphan_id = "70000000-0000-4000-8000-000000000101"
        self.pay_dup1_id = "70000000-0000-4000-8000-000000000102"
        self.pay_dup2_id = "70000000-0000-4000-8000-000000000103"
        self.ord_dup_id = "60000000-0000-4000-8000-000000000101"
        self.prior_ticket_id = "80000000-0000-4000-8000-000000000101"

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
                    "id": self.cust_a_id,
                    "full_name": "Aarav M13",
                    "email": "aarav.m13@zendora.demo",
                    "password_hash": hash_password("demo1234"),
                },
                {
                    "id": self.cust_b_id,
                    "full_name": "Diya M13",
                    "email": "diya.m13@zendora.demo",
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
            "categories": [
                {
                    "id": "10000000-0000-4000-8000-000000000001",
                    "name": "Audio & Headphones",
                    "slug": "audio-headphones",
                }
            ],
            "products": [
                {
                    "id": "20000000-0000-4000-8000-000000000001",
                    "category_id": "10000000-0000-4000-8000-000000000001",
                    "sku": "ZND-SKU-001",
                    "name": "Zendora Pulse Wireless Headphones",
                    "slug": "zendora-pulse-wireless-headphones",
                    "description": "Wireless headphones with 20h battery.",
                    "price": 450.0,
                    "stock_quantity": 25,
                    "is_active": True,
                }
            ],
            "policies": [
                {
                    "id": "50000000-0000-4000-8000-000000000001",
                    "policy_code": "POL-REF-01",
                    "category": "refund",
                    "title": "Automatic Refund Policy (Strictly Below INR 500)",
                    "content": "Auto refund strictly below 500 INR after DB check.",
                    "auto_refund_limit": 500.0,
                    "is_active": True,
                    "created_at": "2026-12-01T00:00:00Z",
                },
                {
                    "id": "50000000-0000-4000-8000-000000000002",
                    "policy_code": "POL-REF-02",
                    "category": "refund",
                    "title": "High-Value Refund Approval Policy (INR 500 and Above)",
                    "content": "Manual approval required >= 500 INR.",
                    "auto_refund_limit": 500.0,
                    "is_active": True,
                    "created_at": "2026-12-01T00:00:00Z",
                },
                {
                    "id": "50000000-0000-4000-8000-000000000005",
                    "policy_code": "POL-DEL-01",
                    "category": "delivery",
                    "title": "Delivery Delay Policy",
                    "content": "Check tracking and update hub delay.",
                    "auto_refund_limit": None,
                    "is_active": True,
                    "created_at": "2026-12-01T00:00:00Z",
                },
            ],
            "orders": [
                {
                    "id": self.ord_dup_id,
                    "order_number": "ZND-ORD-M13DUP",
                    "customer_id": self.cust_a_id,
                    "checkout_ref": "CHK-M13-DUP",
                    "total_amount": 399.0,
                    "status": "confirmed",
                    "shipping_address": "14 Marine Drive, Kochi 682011",
                    "created_at": "2026-12-10T10:00:00Z",
                },
                # 3 cancelled orders for customer B to trigger risk indicator cleanly
                *[
                    {
                        "id": f"60000000-0000-4000-8000-00000000020{i}",
                        "order_number": f"ZND-ORD-CAN{i}",
                        "customer_id": self.cust_b_id,
                        "checkout_ref": f"CHK-CAN-{i}",
                        "total_amount": 299.0,
                        "status": "cancelled",
                        "shipping_address": "22 Panampilly Nagar, Kochi 682036",
                        "created_at": "2026-12-10T10:00:00Z",
                    }
                    for i in range(1, 4)
                ],
            ],
            "deliveries": [],
            "payments": [
                {
                    "id": self.pay_orphan_id,
                    "payment_ref": "ZND-PAY-M13ORPH",
                    "customer_id": self.cust_a_id,
                    "order_id": None,
                    "checkout_ref": "CHK-M13-ORPHAN",
                    "amount": 750.0,
                    "currency": "INR",
                    "payment_method": "mock_upi",
                    "status": "succeeded",
                    "is_mock": True,
                    "created_at": "2026-12-11T10:00:00Z",
                },
                {
                    "id": self.pay_dup1_id,
                    "payment_ref": "ZND-PAY-M13DUP1",
                    "customer_id": self.cust_a_id,
                    "order_id": self.ord_dup_id,
                    "checkout_ref": "CHK-M13-DUP",
                    "amount": 399.0,
                    "currency": "INR",
                    "payment_method": "mock_upi",
                    "status": "succeeded",
                    "is_mock": True,
                    "created_at": "2026-12-10T10:00:00Z",
                },
                {
                    "id": self.pay_dup2_id,
                    "payment_ref": "ZND-PAY-M13DUP2",
                    "customer_id": self.cust_a_id,
                    "order_id": None,
                    "checkout_ref": "CHK-M13-DUP",
                    "amount": 399.0,
                    "currency": "INR",
                    "payment_method": "mock_upi",
                    "status": "succeeded",
                    "is_mock": True,
                    "created_at": "2026-12-10T10:00:10Z",
                },
            ],
            "refunds": [],
            "human_approval_requests": [],
            "semantic_clusters": [],
            "cluster_tickets": [],
            "incidents": [],
            "incident_records": [],
            "system_events": [
                {
                    "id": "90000000-0000-4000-8000-000000000101",
                    "event_type": "order_creation_failed",
                    "severity": "error",
                    "customer_id": self.cust_a_id,
                    "payment_id": self.pay_orphan_id,
                    "order_id": None,
                    "checkout_ref": "CHK-M13-ORPHAN",
                    "payload": {"reason": "timeout"},
                    "processed_for_incident": False,
                    "created_at": "2026-12-11T10:00:05Z",
                }
            ],
            "tickets": [
                {
                    "id": self.prior_ticket_id,
                    "ticket_number": "ZND-TKT-PRIOR-01",
                    "customer_id": self.cust_a_id,
                    "order_id": self.ord_dup_id,
                    "payment_id": self.pay_dup2_id,
                    "channel": "chat",
                    "subject": "Previous missing order help",
                    "description": "Paid ₹399 order missing before",
                    "category": "order_creation",
                    "department": "orders_fulfillment",
                    "priority": "high",
                    "urgency": "high",
                    "status": "resolved",
                    "customer_safe_status": "Resolved.",
                    "customer_safe_reply": "Done.",
                    "ai_summary": {},
                    "created_at": (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat(),
                    "updated_at": (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat(),
                    "resolved_at": (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat(),
                }
            ],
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
            now_iso = datetime.now(timezone.utc).isoformat()
            for item in items:
                record = {
                    "id": str(uuid.uuid4()),
                    "created_at": now_iso,
                    "updated_at": now_iso,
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


def _build_client() -> tuple[TestClient, Milestone13MockStore]:
    store = Milestone13MockStore()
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


def _login_tokens(client: TestClient) -> tuple[str, str, str]:
    c_a = client.post(
        "/api/auth/customer/login",
        json={"email": "aarav.m13@zendora.demo", "password": "demo1234"},
    ).json()["access_token"]
    c_b = client.post(
        "/api/auth/customer/login",
        json={"email": "diya.m13@zendora.demo", "password": "demo1234"},
    ).json()["access_token"]
    adm = client.post(
        "/api/auth/admin/login",
        json={"email": "admin@zendora.demo", "password": "admin1234"},
    ).json()["access_token"]
    return c_a, c_b, adm


def test_multilabel_predictive_memory_copilot_rag_and_isolation() -> None:
    client, store = _build_client()
    try:
        cust_a_tok, cust_b_tok, admin_tok = _login_tokens(client)

        # 1. Submit a complex multi-label complaint referencing duplicate + delivery + refund + repeat cue
        t_res = client.post(
            "/api/helpdesk/tickets",
            headers={"Authorization": f"Bearer {cust_a_tok}"},
            json={
                "channel": "chat",
                "subject": "Charged twice and order delayed again",
                "message": (
                    "It's happening again! I was paid twice, my order is delayed, "
                    "and I still haven't received my refund for ₹750."
                ),
                "payment_id": store.pay_orphan_id,
                "transaction_reference": "UTR-SHARED-99881",
            },
        )
        assert t_res.status_code == 201
        cust_payload = t_res.json()["ticket"]
        ticket_id = cust_payload["id"]

        # Customer payload MUST NOT expose internal intelligence fields
        for forbidden_key in (
            "ai_summary",
            "predictive_intelligence",
            "fraud_signals",
            "customer_memory",
            "sla",
            "rag_trace",
        ):
            assert forbidden_key not in cust_payload

        # 2. Customer B cannot view Customer A's ticket or admin endpoints
        assert (
            client.get(
                f"/api/helpdesk/tickets/{ticket_id}",
                headers={"Authorization": f"Bearer {cust_b_tok}"},
            ).status_code
            in (403, 404)
        )
        for admin_path in (
            f"/api/admin/tickets/{ticket_id}/copilot",
            "/api/admin/cross-signal-incidents",
            "/api/admin/sla/summary",
            "/api/admin/risk-signals",
            "/api/admin/eval-lab/dataset",
        ):
            assert (
                client.get(
                    admin_path,
                    headers={"Authorization": f"Bearer {cust_a_tok}"},
                ).status_code
                == 403
            )

        # 3. Inspect persisted ticket intelligence on Admin side
        adm_tickets = client.get(
            "/api/admin/tickets",
            headers={"Authorization": f"Bearer {admin_tok}"},
        ).json()["tickets"]
        t_obj = next(t for t in adm_tickets if t["id"] == ticket_id)
        summary = t_obj["ai_summary"]

        # Multi-label + evidence reclassification + calibration
        cls = summary["classification"]
        assert cls["corrected_by_evidence"] is True
        assert cls["category"] == "order_creation"
        assert len(cls["reclassification_history"]) >= 1
        assert "delivery" in cls["secondary_issues"]
        assert "refund" in cls["secondary_issues"]
        assert cls["classification_explanation"]

        # Predictive intelligence (uncalibrated heuristic notice intact!)
        pred = summary["predictive_intelligence"]
        assert pred["repeat_complaint"] is True
        assert pred["escalation_risk"] in ("elevated", "high", "critical")
        assert pred["probability_calibrated"] is False

        # Scoped Customer Memory (only Customer A's prior ticket, never Customer B's!)
        mem = summary["customer_memory"]
        assert mem["prior_ticket_count"] >= 1
        assert mem["reopened_complaint_detected"] is True
        assert all(
            rt["ticket_number"] != "ZND-TKT-NEVER-OTHER" for rt in mem["recent_tickets"]
        )

        # 4. Admin Copilot brief + reviewed reply send
        cop_res = client.get(
            f"/api/admin/tickets/{ticket_id}/copilot",
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
        assert cop_res.status_code == 200
        brief = cop_res.json()
        assert brief["requires_agent_review"] is True
        assert brief["execution_status"] == "advisory_draft_only"
        assert brief["verified_evidence"]["payment_ref"] == "ZND-PAY-M13ORPH"
        assert len(brief["suggested_next_steps"]) >= 1
        assert "POL-" not in brief["suggested_customer_reply"]

        send_res = client.post(
            f"/api/admin/tickets/{ticket_id}/copilot/send-reply",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={
                "reply_text": "We reviewed your payment ZND-PAY-M13ORPH and queued priority fulfillment.",
                "next_status": "in_progress",
            },
        )
        assert send_res.status_code == 200
        assert any(
            m["sender_type"] == "admin" and "ZND-PAY-M13ORPH" in m["message"]
            for m in store.tables["ticket_messages"]
        )

        # 5. Customer memory preference/notes correction
        mem_patch = client.patch(
            f"/api/admin/customers/{store.cust_a_id}/memory",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={
                "communication_preference": "detailed_updates",
                "corrected_notes": "Customer verified primary address in Kochi.",
            },
        )
        assert mem_patch.status_code == 200
        assert mem_patch.json()["communication_preference"] == "detailed_updates"

        # 6. RAG-Based Knowledge Assistant citations & insufficient-evidence escalation
        rag_res = client.post(
            "/api/helpdesk/tickets",
            headers={"Authorization": f"Bearer {cust_a_tok}"},
            json={
                "channel": "chat",
                "subject": "Warranty & cancellation policy",
                "message": "What is your product warranty and order cancellation rule?",
            },
        )
        assert rag_res.status_code == 201
        rag_ticket = rag_res.json()["ticket"]
        assert "1-year" in (rag_ticket["customer_safe_reply"] or "").lower()
        assert "Source:" in (rag_ticket["customer_safe_reply"] or "")
        assert "POL-" not in (rag_ticket["customer_safe_reply"] or "")

        from app.services.rag_knowledge_service import retrieve_grounded_knowledge

        mock_db_instance = app.dependency_overrides[get_db]()
        ungrounded = retrieve_grounded_knowledge(
            mock_db_instance,
            "Explain quantum aerospace submarine maritime insurance clauses",
            include_internal=False,
        )
        assert ungrounded["evidence_sufficiency"] == "insufficient"
        assert ungrounded["needs_escalation"] is True
    finally:
        app.dependency_overrides.clear()


def test_cross_signal_sla_fraud_signals_and_eval_lab_dry_run() -> None:
    client, store = _build_client()
    try:
        _, cust_b_tok, admin_tok = _login_tokens(client)

        # 1. Cross-Signal Incident Intelligence 2.0 (Confirmed Technical Cause vs Suspected)
        cs_res = client.get(
            "/api/admin/cross-signal-incidents",
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
        assert cs_res.status_code == 200
        cs_data = cs_res.json()
        assert cs_data["summary"]["confirmed_technical_causes"] >= 1
        orphan_corr = next(
            c
            for c in cs_data["correlations"]
            if c["signature"] == "payment_captured_order_missing"
        )
        assert orphan_corr["certainty_type"] == "confirmed_technical_cause"
        assert orphan_corr["certainty_label"] == "Confirmed Technical Cause"
        assert "ZND-PAY-M13ORPH" in orphan_corr["related_transactions"]["payment_refs"]
        assert orphan_corr["first_observed_at"] is not None

        prom_res = client.post(
            "/api/admin/cross-signal-incidents/promote",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={"signature": "payment_captured_order_missing"},
        )
        assert prom_res.status_code == 200
        assert prom_res.json()["incident"]["detection_source"] == "manual_admin"

        # 2. Neutral Fraud / Risk Signals Detection (never auto-labels customer fraudulent)
        for idx in range(2):
            client.post(
                "/api/helpdesk/tickets",
                headers={"Authorization": f"Bearer {cust_b_tok}"},
                json={
                    "channel": "chat",
                    "subject": f"Refund claim #{idx + 1}",
                    "message": "Need ₹999 refund for duplicate transaction UTR-ABUSE-777",
                    "transaction_reference": "UTR-ABUSE-777",
                },
            )
        risk_res = client.get(
            "/api/admin/risk-signals",
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
        assert risk_res.status_code == 200
        signals = risk_res.json()["risk_signals"]
        assert len(signals) >= 1
        codes = {ind["code"] for ind in signals[0]["indicators"]}
        assert "duplicate_transaction_reference" in codes
        assert "repeated_cancellations" in codes

        # 3. Configurable SLA Targets, Workload & Deterministic Escalation Sweep
        sla_patch = client.patch(
            "/api/admin/sla/config",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={"critical": 10, "high": 30, "medium": 120, "low": 480},
        )
        assert sla_patch.status_code == 200
        assert sla_patch.json()["sla_targets_minutes"]["high"] == 30

        # Insert an overdue open high-priority ticket to verify deterministic SLA sweep
        overdue_id = "80000000-0000-4000-8000-000000000999"
        store.tables["tickets"].append(
            {
                "id": overdue_id,
                "ticket_number": "ZND-TKT-OVERDUE-1",
                "customer_id": store.cust_b_id,
                "channel": "chat",
                "subject": "Delayed delivery urgent check",
                "description": "Waiting on dispatch",
                "category": "delivery",
                "department": "logistics_support",
                "priority": "high",
                "urgency": "high",
                "status": "open",
                "customer_safe_status": "Open",
                "ai_summary": {},
                "created_at": (datetime.now(timezone.utc) - timedelta(minutes=90)).isoformat(),
                "updated_at": (datetime.now(timezone.utc) - timedelta(minutes=90)).isoformat(),
            }
        )
        sla_sum = client.get(
            "/api/admin/sla/summary",
            headers={"Authorization": f"Bearer {admin_tok}"},
        ).json()
        assert sla_sum["summary"]["breached_active"] >= 1
        assert len(sla_sum["department_workloads"]) >= 1

        sweep_res = client.post(
            "/api/admin/sla/check-escalations",
            headers={"Authorization": f"Bearer {admin_tok}"},
        ).json()
        assert sweep_res["escalated_count"] >= 1
        overdue_row = next(t for t in store.tables["tickets"] if t["id"] == overdue_id)
        assert overdue_row["status"] == "escalated"

        # 4. Automated Regression & AI Evaluation Lab (10/10 pass + ZERO DB writes!)
        tickets_before = len(store.tables["tickets"])
        refunds_before = len(store.tables["refunds"])
        approvals_before = len(store.tables["human_approval_requests"])

        eval_res = client.post(
            "/api/admin/eval-lab/run",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={},
        )
        assert eval_res.status_code == 200
        eval_body = eval_res.json()
        assert eval_body["read_only_dry_run"] is True
        assert eval_body["total_cases"] >= 10
        assert eval_body["passed_count"] == eval_body["total_cases"], f"Failed eval cases: {[r for r in eval_body['results'] if not r['passed']]}"

        # Confirm Eval Lab caused zero mutations to tickets, refunds, or approvals
        assert len(store.tables["tickets"]) == tickets_before
        assert len(store.tables["refunds"]) == refunds_before
        assert len(store.tables["human_approval_requests"]) == approvals_before
    finally:
        app.dependency_overrides.clear()

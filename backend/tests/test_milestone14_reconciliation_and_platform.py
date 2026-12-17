"""Milestone 14 Comprehensive Test Suite — Modules 1-10, 12 Critical Payment/Order Cases,
Structured Section 6 APIs, Strict RBAC, Customer Isolation & Offline AI Fallback.
"""

from datetime import datetime, timedelta, timezone
import json
from typing import Any, Iterator
import uuid
import httpx
from fastapi.testclient import TestClient
import pytest

from app.core.config import Settings, get_settings
from app.core.security import AuthenticatedActor, hash_password
from app.db.supabase_client import SupabaseClient
from app.dependencies import get_db
from app.main import app
from app.services import reconciliation_service


@pytest.fixture(autouse=True)
def _offline_gemini(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Guarantee tests run offline and deterministic when GEMINI_API_KEY is unset."""
    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


class Milestone14MockStore:
    """In-memory PostgREST simulator covering core and Milestone 14 migration tables."""

    def __init__(self) -> None:
        self.cust_a_id = "30000000-0000-4000-8000-000000001001"
        self.cust_b_id = "30000000-0000-4000-8000-000000001002"
        self.admin_id = "40000000-0000-4000-8000-000000001001"
        self.prod_450_id = "20000000-0000-4000-8000-000000001001"
        self.prod_750_id = "20000000-0000-4000-8000-000000001002"

        # 12 Critical Payment/Order IDs
        self.pay_ok_id = "70000000-0000-4000-8000-000000001001"
        self.ord_ok_id = "60000000-0000-4000-8000-000000001001"

        self.pay_missing_recov_id = "70000000-0000-4000-8000-000000001002"
        self.pay_timeout_recov_id = "70000000-0000-4000-8000-000000001003"
        self.pay_dup1_id = "70000000-0000-4000-8000-000000001004"
        self.pay_dup2_id = "70000000-0000-4000-8000-000000001005"
        self.ord_dup_id = "60000000-0000-4000-8000-000000001002"

        self.pay_pending_no_order_id = "70000000-0000-4000-8000-000000001006"
        self.pay_failed_no_order_id = "70000000-0000-4000-8000-000000001007"
        self.pay_inconsistent_pending_id = "70000000-0000-4000-8000-000000001008"
        self.ord_inconsistent_id = "60000000-0000-4000-8000-000000001003"

        self.pay_unlinked_existing_ord_id = "70000000-0000-4000-8000-000000001009"
        self.ord_unlinked_existing_id = "60000000-0000-4000-8000-000000001004"

        self.pay_missing_snapshot_id = "70000000-0000-4000-8000-000000001010"
        self.pay_high_value_fallback_id = "70000000-0000-4000-8000-000000001011"
        self.pay_complaint_recover_id = "70000000-0000-4000-8000-000000001012"

        self.tkt_cust_b_id = "80000000-0000-4000-8000-000000001001"
        self.tkt_prior_a_id = "80000000-0000-4000-8000-000000001002"
        self.tkt_breached_id = "80000000-0000-4000-8000-000000001003"
        self.tkt_fraud_id = "80000000-0000-4000-8000-000000001004"

        now = datetime.now(timezone.utc)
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
                    "full_name": "Aarav M14",
                    "email": "aarav.m14@zendora.demo",
                    "password_hash": hash_password("demo1234"),
                },
                {
                    "id": self.cust_b_id,
                    "full_name": "Diya M14",
                    "email": "diya.m14@zendora.demo",
                    "password_hash": hash_password("demo1234"),
                },
            ],
            "admin_users": [
                {
                    "id": self.admin_id,
                    "full_name": "Ananya Iyer",
                    "email": "admin@zendora.demo",
                    "role": "admin",
                    "is_active": True,
                    "password_hash": hash_password("admin1234"),
                }
            ],
            "categories": [
                {
                    "id": "10000000-0000-4000-8000-000000001001",
                    "name": "Audio & Wearables",
                    "slug": "audio-wearables",
                }
            ],
            "products": [
                {
                    "id": self.prod_450_id,
                    "category_id": "10000000-0000-4000-8000-000000001001",
                    "sku": "ZND-M14-450",
                    "name": "Zendora BassPods Lite",
                    "slug": "zendora-basspods-lite",
                    "description": "Wireless earbuds.",
                    "price": 450.0,
                    "stock_quantity": 20,
                    "is_active": True,
                },
                {
                    "id": self.prod_750_id,
                    "category_id": "10000000-0000-4000-8000-000000001001",
                    "sku": "ZND-M14-750",
                    "name": "Zendora FitWatch Pro",
                    "slug": "zendora-fitwatch-pro",
                    "description": "Smartwatch.",
                    "price": 750.0,
                    "stock_quantity": 15,
                    "is_active": True,
                },
            ],
            "policies": [
                {
                    "id": "50000000-0000-4000-8000-000000000001",
                    "policy_code": "POL-REF-01",
                    "category": "refund",
                    "title": "Automatic Refund Policy (Strictly Below INR 500)",
                    "content": "Auto refund strictly below 500 INR after DB verification.",
                    "auto_refund_limit": 500.0,
                    "is_active": True,
                    "created_at": "2026-12-01T00:00:00Z",
                },
                {
                    "id": "50000000-0000-4000-8000-000000000002",
                    "policy_code": "POL-REF-02",
                    "category": "refund",
                    "title": "High-Value Refund Approval Policy (INR 500 and Above)",
                    "content": "Manual admin approval required >= 500 INR.",
                    "auto_refund_limit": 500.0,
                    "is_active": True,
                    "created_at": "2026-12-01T00:00:00Z",
                },
                {
                    "id": "50000000-0000-4000-8000-000000000003",
                    "policy_code": "POL-DEL-01",
                    "category": "delivery",
                    "title": "Delivery Delay & Address Edit Policy",
                    "content": "Address edits allowed before dispatch.",
                    "auto_refund_limit": None,
                    "is_active": True,
                    "created_at": "2026-12-01T00:00:00Z",
                },
            ],
            "orders": [
                {
                    "id": self.ord_ok_id,
                    "order_number": "ZND-ORD-OK01",
                    "customer_id": self.cust_a_id,
                    "checkout_ref": "CHK-OK-01",
                    "total_amount": 450.0,
                    "status": "confirmed",
                    "shipping_address": "10 MG Road, Kochi 682011",
                    "created_at": now.isoformat(),
                },
                {
                    "id": self.ord_dup_id,
                    "order_number": "ZND-ORD-DUP01",
                    "customer_id": self.cust_a_id,
                    "checkout_ref": "CHK-DUP-01",
                    "total_amount": 450.0,
                    "status": "confirmed",
                    "shipping_address": "10 MG Road, Kochi 682011",
                    "created_at": now.isoformat(),
                },
                {
                    "id": self.ord_inconsistent_id,
                    "order_number": "ZND-ORD-INC01",
                    "customer_id": self.cust_a_id,
                    "checkout_ref": "CHK-INC-01",
                    "total_amount": 450.0,
                    "status": "confirmed",
                    "shipping_address": "10 MG Road, Kochi 682011",
                    "created_at": now.isoformat(),
                },
                {
                    "id": self.ord_unlinked_existing_id,
                    "order_number": "ZND-ORD-EXIST01",
                    "customer_id": self.cust_a_id,
                    "checkout_ref": "CHK-EXIST-01",
                    "total_amount": 450.0,
                    "status": "confirmed",
                    "shipping_address": "10 MG Road, Kochi 682011",
                    "created_at": now.isoformat(),
                },
            ],
            "order_items": [],
            "deliveries": [],
            "payments": [
                # Case 1: Succeeded payment with linked order
                {
                    "id": self.pay_ok_id,
                    "payment_ref": "ZND-PAY-OK01",
                    "customer_id": self.cust_a_id,
                    "order_id": self.ord_ok_id,
                    "checkout_ref": "CHK-OK-01",
                    "amount": 450.0,
                    "currency": "INR",
                    "payment_method": "mock_upi",
                    "status": "succeeded",
                    "is_mock": True,
                    "created_at": now.isoformat(),
                },
                # Case 2 & 9: Succeeded payment, missing order, full snapshot -> recoverable
                {
                    "id": self.pay_missing_recov_id,
                    "payment_ref": "ZND-PAY-RECOV01",
                    "customer_id": self.cust_a_id,
                    "order_id": None,
                    "checkout_ref": "CHK-RECOV-01",
                    "amount": 450.0,
                    "currency": "INR",
                    "payment_method": "mock_upi",
                    "status": "succeeded",
                    "failure_reason": "Order record missing after capture",
                    "is_mock": True,
                    "created_at": now.isoformat(),
                },
                # Case 3: Succeeded payment with order creation timeout + full snapshot
                {
                    "id": self.pay_timeout_recov_id,
                    "payment_ref": "ZND-PAY-TIMEOUT01",
                    "customer_id": self.cust_a_id,
                    "order_id": None,
                    "checkout_ref": "CHK-TIMEOUT-01",
                    "amount": 750.0,
                    "currency": "INR",
                    "payment_method": "mock_card",
                    "status": "succeeded",
                    "failure_reason": "Order creation API timeout",
                    "is_mock": True,
                    "created_at": now.isoformat(),
                },
                # Case 4: Duplicate succeeded payment callbacks for same checkout_ref
                {
                    "id": self.pay_dup1_id,
                    "payment_ref": "ZND-PAY-DUP01",
                    "customer_id": self.cust_a_id,
                    "order_id": self.ord_dup_id,
                    "checkout_ref": "CHK-DUP-01",
                    "amount": 450.0,
                    "currency": "INR",
                    "payment_method": "mock_upi",
                    "status": "succeeded",
                    "is_mock": True,
                    "created_at": now.isoformat(),
                },
                {
                    "id": self.pay_dup2_id,
                    "payment_ref": "ZND-PAY-DUP02",
                    "customer_id": self.cust_a_id,
                    "order_id": None,
                    "checkout_ref": "CHK-DUP-01",
                    "amount": 450.0,
                    "currency": "INR",
                    "payment_method": "mock_upi",
                    "status": "succeeded",
                    "failure_reason": "Duplicate payment webhook callback",
                    "is_mock": True,
                    "created_at": now.isoformat(),
                },
                # Case 5: Pending payment with no order
                {
                    "id": self.pay_pending_no_order_id,
                    "payment_ref": "ZND-PAY-PEND01",
                    "customer_id": self.cust_a_id,
                    "order_id": None,
                    "checkout_ref": "CHK-PEND-01",
                    "amount": 450.0,
                    "currency": "INR",
                    "payment_method": "mock_upi",
                    "status": "pending",
                    "is_mock": True,
                    "created_at": now.isoformat(),
                },
                # Case 6: Failed payment with no order
                {
                    "id": self.pay_failed_no_order_id,
                    "payment_ref": "ZND-PAY-FAIL01",
                    "customer_id": self.cust_a_id,
                    "order_id": None,
                    "checkout_ref": "CHK-FAIL-01",
                    "amount": 450.0,
                    "currency": "INR",
                    "payment_method": "mock_upi",
                    "status": "failed",
                    "failure_reason": "Simulated bank decline",
                    "is_mock": True,
                    "created_at": now.isoformat(),
                },
                # Case 7: Order exists while payment is still pending
                {
                    "id": self.pay_inconsistent_pending_id,
                    "payment_ref": "ZND-PAY-INCONS01",
                    "customer_id": self.cust_a_id,
                    "order_id": None,
                    "checkout_ref": "CHK-INC-01",
                    "amount": 450.0,
                    "currency": "INR",
                    "payment_method": "mock_upi",
                    "status": "pending",
                    "is_mock": True,
                    "created_at": now.isoformat(),
                },
                # Case 8: Unlinked succeeded payment whose order already exists by checkout_ref
                {
                    "id": self.pay_unlinked_existing_ord_id,
                    "payment_ref": "ZND-PAY-EXIST01",
                    "customer_id": self.cust_a_id,
                    "order_id": None,
                    "checkout_ref": "CHK-EXIST-01",
                    "amount": 450.0,
                    "currency": "INR",
                    "payment_method": "mock_upi",
                    "status": "succeeded",
                    "is_mock": True,
                    "created_at": now.isoformat(),
                },
                # Case 10: Succeeded payment missing checkout snapshot -> recovery must fail cleanly
                {
                    "id": self.pay_missing_snapshot_id,
                    "payment_ref": "ZND-PAY-NOSNAP01",
                    "customer_id": self.cust_a_id,
                    "order_id": None,
                    "checkout_ref": "CHK-NOSNAP-01",
                    "amount": 450.0,
                    "currency": "INR",
                    "payment_method": "mock_upi",
                    "status": "succeeded",
                    "is_mock": True,
                    "created_at": now.isoformat(),
                },
                # Case 12 (high value fallback): >= 500 missing snapshot
                {
                    "id": self.pay_high_value_fallback_id,
                    "payment_ref": "ZND-PAY-HV01",
                    "customer_id": self.cust_a_id,
                    "order_id": None,
                    "checkout_ref": "CHK-HV-01",
                    "amount": 750.0,
                    "currency": "INR",
                    "payment_method": "mock_card",
                    "status": "succeeded",
                    "is_mock": True,
                    "created_at": now.isoformat(),
                },
                # Case 11: Customer complaint end-to-end 6-agent recovery
                {
                    "id": self.pay_complaint_recover_id,
                    "payment_ref": "ZND-PAY-CHATREC",
                    "customer_id": self.cust_a_id,
                    "order_id": None,
                    "checkout_ref": "CHK-CHATREC-01",
                    "amount": 450.0,
                    "currency": "INR",
                    "payment_method": "mock_upi",
                    "status": "succeeded",
                    "failure_reason": "Order write failed after capture",
                    "is_mock": True,
                    "created_at": now.isoformat(),
                },
            ],
            "refunds": [
                # Multiple refunds targeting pay_ok_id for Fraud Signal testing
                {
                    "id": "91000000-0000-4000-8000-000000001001",
                    "refund_ref": "ZND-REF-FR1",
                    "payment_id": self.pay_ok_id,
                    "order_id": self.ord_ok_id,
                    "customer_id": self.cust_a_id,
                    "amount": 200.0,
                    "refund_type": "manual_approved",
                    "status": "completed",
                    "is_mock": True,
                    "idempotency_key": "refund:fr1",
                    "created_at": now.isoformat(),
                },
                {
                    "id": "91000000-0000-4000-8000-000000001002",
                    "refund_ref": "ZND-REF-FR2",
                    "payment_id": self.pay_ok_id,
                    "order_id": self.ord_ok_id,
                    "customer_id": self.cust_a_id,
                    "amount": 200.0,
                    "refund_type": "manual_approved",
                    "status": "completed",
                    "is_mock": True,
                    "idempotency_key": "refund:fr2",
                    "created_at": now.isoformat(),
                },
            ],
            "human_approval_requests": [],
            "system_events": [
                {
                    "id": "92000000-0000-4000-8000-000000001001",
                    "event_type": "order_creation_failed",
                    "severity": "critical",
                    "customer_id": self.cust_a_id,
                    "payment_id": self.pay_missing_recov_id,
                    "checkout_ref": "CHK-RECOV-01",
                    "payload": {
                        "error": "db_write_error",
                        "checkout_snapshot": {
                            "shipping_address": "12 Park Street, Kochi 682011",
                            "items": [{"product_id": self.prod_450_id, "quantity": 1, "unit_price": 450.0}],
                        },
                    },
                    "processed_for_incident": False,
                    "created_at": now.isoformat(),
                },
                {
                    "id": "92000000-0000-4000-8000-000000001002",
                    "event_type": "order_creation_failed",
                    "severity": "critical",
                    "customer_id": self.cust_a_id,
                    "payment_id": self.pay_timeout_recov_id,
                    "checkout_ref": "CHK-TIMEOUT-01",
                    "payload": {
                        "error": "timeout waiting for order write",
                        "checkout_snapshot": {
                            "shipping_address": "12 Park Street, Kochi 682011",
                            "items": [{"product_id": self.prod_750_id, "quantity": 1, "unit_price": 750.0}],
                        },
                    },
                    "processed_for_incident": False,
                    "created_at": now.isoformat(),
                },
                {
                    "id": "92000000-0000-4000-8000-000000001003",
                    "event_type": "duplicate_payment_detected",
                    "severity": "high",
                    "customer_id": self.cust_a_id,
                    "payment_id": self.pay_dup2_id,
                    "checkout_ref": "CHK-DUP-01",
                    "payload": {"reason": "duplicate webhook callback"},
                    "processed_for_incident": False,
                    "created_at": now.isoformat(),
                },
                {
                    "id": "92000000-0000-4000-8000-000000001004",
                    "event_type": "order_creation_failed",
                    "severity": "critical",
                    "customer_id": self.cust_a_id,
                    "payment_id": self.pay_complaint_recover_id,
                    "checkout_ref": "CHK-CHATREC-01",
                    "payload": {
                        "error": "timeout during order confirmation",
                        "checkout_snapshot": {
                            "shipping_address": "44 Marine Drive, Kochi 682011",
                            "items": [{"product_id": self.prod_450_id, "quantity": 1, "unit_price": 450.0}],
                        },
                    },
                    "processed_for_incident": False,
                    "created_at": now.isoformat(),
                },
            ],
            "tickets": [
                {
                    "id": self.tkt_cust_b_id,
                    "ticket_number": "ZND-TKT-B01",
                    "customer_id": self.cust_b_id,
                    "order_id": None,
                    "payment_id": None,
                    "channel": "chat",
                    "subject": "Customer B Private Ticket",
                    "description": "Private customer B message.",
                    "category": "general_inquiry",
                    "department": "general_support",
                    "priority": "low",
                    "urgency": "low",
                    "status": "open",
                    "customer_safe_status": "Open.",
                    "customer_safe_reply": "Pending.",
                    "ai_summary": {},
                    "created_at": now.isoformat(),
                    "updated_at": now.isoformat(),
                },
                {
                    "id": self.tkt_prior_a_id,
                    "ticket_number": "ZND-TKT-A-PRIOR",
                    "customer_id": self.cust_a_id,
                    "order_id": self.ord_dup_id,
                    "payment_id": self.pay_dup2_id,
                    "channel": "chat",
                    "subject": "Prior duplicate charge",
                    "description": "Paid twice earlier.",
                    "category": "duplicate_payment",
                    "department": "payments_ops",
                    "priority": "high",
                    "urgency": "high",
                    "status": "resolved",
                    "customer_safe_status": "Resolved.",
                    "customer_safe_reply": "Refund issued.",
                    "ai_summary": {},
                    "created_at": (now - timedelta(hours=4)).isoformat(),
                    "updated_at": (now - timedelta(hours=3)).isoformat(),
                    "resolved_at": (now - timedelta(hours=3)).isoformat(),
                },
                {
                    "id": self.tkt_breached_id,
                    "ticket_number": "ZND-TKT-SLA-BREACH",
                    "customer_id": self.cust_a_id,
                    "order_id": self.ord_ok_id,
                    "payment_id": self.pay_ok_id,
                    "channel": "chat",
                    "subject": "Breached critical SLA ticket",
                    "description": "Critical checkout issue waiting over 30 minutes.",
                    "category": "order_creation",
                    "department": "payments_ops",
                    "priority": "critical",
                    "urgency": "critical",
                    "status": "in_progress",
                    "customer_safe_status": "In progress.",
                    "customer_safe_reply": "Checking.",
                    "ai_summary": {},
                    "created_at": (now - timedelta(minutes=35)).isoformat(),
                    "updated_at": (now - timedelta(minutes=30)).isoformat(),
                },
                {
                    "id": self.tkt_fraud_id,
                    "ticket_number": "ZND-TKT-RISK01",
                    "customer_id": self.cust_a_id,
                    "order_id": self.ord_ok_id,
                    "payment_id": self.pay_ok_id,
                    "channel": "chat",
                    "subject": "Claiming refund on payment with multiple refunds",
                    "description": "Please refund ZND-PAY-OK01 again",
                    "category": "refund",
                    "department": "refunds_desk",
                    "priority": "medium",
                    "urgency": "medium",
                    "status": "open",
                    "customer_safe_status": "Under review.",
                    "customer_safe_reply": "Checking.",
                    "ai_summary": {},
                    "created_at": now.isoformat(),
                    "updated_at": now.isoformat(),
                },
            ],
            "ticket_messages": [],
            "ticket_clusters": [],
            "incidents": [
                {
                    "id": "93000000-0000-4000-8000-000000001001",
                    "incident_code": "ZND-INC-M14-SIM",
                    "incident_type": "order_creation_failure",
                    "detection_source": "silent_detector",
                    "severity": "critical",
                    "affected_transaction_count": 3,
                    "affected_customer_count": 1,
                    "evidence_summary": {"payment_refs": ["ZND-PAY-RECOV01"]},
                    "investigation_status": "verified",
                    "verified_cause": "Confirmed DB timeout during order write.",
                    "recommended_action": "Run idempotent recovery.",
                    "status": "confirmed",
                    "detected_at": now.isoformat(),
                },
                {
                    "id": "93000000-0000-4000-8000-000000001002",
                    "incident_code": "ZND-INC-M14-DUP",
                    "incident_type": "duplicate_payment_callback_spike",
                    "detection_source": "silent_detector",
                    "severity": "high",
                    "affected_transaction_count": 2,
                    "affected_customer_count": 1,
                    "evidence_summary": {"payment_refs": ["ZND-PAY-DUP02"]},
                    "investigation_status": "verified",
                    "verified_cause": "Webhook retry created duplicate capture.",
                    "recommended_action": "Refund secondary duplicate capture.",
                    "status": "confirmed",
                    "detected_at": now.isoformat(),
                },
            ],
            "ai_activity_events": [],
            "carts": [],
            "cart_items": [],
            "payment_reconciliation_cases": [],
            "recovery_attempts": [],
            "ticket_predictions": [],
            "ticket_issue_labels": [],
            "incident_evidence": [],
            "sla_policies": [],
            "sla_events": [],
            "customer_support_context": [],
            "fraud_risk_signals": [],
            "ai_evaluation_cases": [],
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
                elif str(val) != target:
                    return False
            elif raw_val.startswith("neq."):
                if str(val) == raw_val[4:]:
                    return False
            elif raw_val.startswith("is."):
                target = raw_val[3:].lower()
                if target == "null" and val is not None:
                    return False
            elif raw_val.startswith("in.(") and raw_val.endswith(")"):
                items = [s.strip() for s in raw_val[4:-1].split(",")]
                if str(val) not in items:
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


def _build_client() -> tuple[TestClient, Milestone14MockStore, SupabaseClient]:
    store = Milestone14MockStore()
    settings = Settings(
        app_name="Zendora API",
        app_env="test",
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="sb_secret_test",
        supabase_anon_key="sb_publishable_test",
    )
    mock_db = SupabaseClient(settings=settings, transport=httpx.MockTransport(store.handle))
    app.dependency_overrides[get_db] = lambda: mock_db
    return TestClient(app), store, mock_db


def test_12_critical_payment_order_reconciliation_and_idempotency() -> None:
    """Covers all 12 Critical Payment/Order Reconciliation, Recovery & Refund Fallback scenarios."""
    client, store, db = _build_client()
    try:
        admin_tok = client.post(
            "/api/auth/admin/login",
            json={"email": "admin@zendora.demo", "password": "admin1234"},
        ).json()["access_token"]
        cust_a_tok = client.post(
            "/api/auth/customer/login",
            json={"email": "aarav.m14@zendora.demo", "password": "demo1234"},
        ).json()["access_token"]
        admin_hdr = {"Authorization": f"Bearer {admin_tok}"}
        cust_a_hdr = {"Authorization": f"Bearer {cust_a_tok}"}

        # Scan all payments via Section 6 endpoint (/api/payment-reconciliation/scan)
        scan_res = client.post("/api/payment-reconciliation/scan", headers=admin_hdr)
        assert scan_res.status_code == 200
        by_pay = {c["payment_id"]: c for c in scan_res.json()["cases"]}

        # Case 1: Successful payment + linked order -> reconciled_ok / payment_verified
        assert by_pay[store.pay_ok_id]["failure_mode"] == "reconciled_ok"
        assert by_pay[store.pay_ok_id]["reconciliation_status"] == "payment_verified"

        # Case 2: Succeeded payment + missing order (DB write error) + valid snapshot -> recoverable
        assert by_pay[store.pay_missing_recov_id]["failure_mode"] == "payment_succeeded_order_db_failed"
        assert by_pay[store.pay_missing_recov_id]["reconciliation_status"] == "recovery_pending"
        assert by_pay[store.pay_missing_recov_id]["eligible_for_recovery"] is True
        assert by_pay[store.pay_missing_snapshot_id]["failure_mode"] == "payment_succeeded_order_missing"
        assert by_pay[store.pay_missing_snapshot_id]["reconciliation_status"] == "order_missing"
        assert by_pay[store.pay_missing_snapshot_id]["eligible_for_recovery"] is False

        # Case 3: Succeeded payment + order creation timeout
        assert by_pay[store.pay_timeout_recov_id]["failure_mode"] == "payment_succeeded_order_timeout"
        assert by_pay[store.pay_timeout_recov_id]["eligible_for_recovery"] is True

        # Case 4: Duplicate successful payment callbacks -> human_review_required, never auto-recovered
        assert by_pay[store.pay_dup2_id]["failure_mode"] == "duplicate_payment_callback"
        assert by_pay[store.pay_dup2_id]["reconciliation_status"] == "human_review_required"
        dup_rec = client.post(f"/api/order-recovery/{store.pay_dup2_id}", headers=admin_hdr)
        assert dup_rec.status_code == 200
        assert dup_rec.json()["ok"] is False
        assert dup_rec.json()["reconciliation_status"] == "human_review_required"

        # Case 5: Pending payment with no order -> NEVER classified as succeeded; recovery refused
        assert by_pay[store.pay_pending_no_order_id]["failure_mode"] == "payment_pending_unconfirmed"
        assert by_pay[store.pay_pending_no_order_id]["reconciliation_status"] == "human_review_required"
        pend_rec = client.post(f"/api/order-recovery/{store.pay_pending_no_order_id}", headers=admin_hdr)
        assert pend_rec.json()["ok"] is False

        # Case 6: Failed payment with no order -> recovery refused AND refund fallback refused
        assert by_pay[store.pay_failed_no_order_id]["failure_mode"] == "payment_failed_no_order"
        assert by_pay[store.pay_failed_no_order_id]["reconciliation_status"] == "recovery_failed"
        fail_rec = client.post(f"/api/order-recovery/{store.pay_failed_no_order_id}", headers=admin_hdr)
        assert fail_rec.json()["ok"] is False
        fail_ref = client.post(
            f"/api/payment-reconciliation/{store.pay_failed_no_order_id}/refund-fallback",
            json={"reason": "Should block failed payment"},
            headers=admin_hdr,
        )
        assert fail_ref.json()["ok"] is False

        # Case 7: Order exists while payment is still pending -> inconsistent / refused
        assert by_pay[store.pay_inconsistent_pending_id]["failure_mode"] == "order_exists_payment_inconsistent"
        assert by_pay[store.pay_inconsistent_pending_id]["reconciliation_status"] == "human_review_required"

        # Case 8: Reconciliation finds an existing order sharing checkout_ref (no duplicate order!)
        orders_before_exist = len(store.tables["orders"])
        exist_rec = client.post(
            f"/api/order-recovery/{store.pay_unlinked_existing_ord_id}",
            headers=admin_hdr,
        ).json()
        assert exist_rec["ok"] is True
        assert exist_rec["created_new"] is False
        assert exist_rec["order"]["id"] == store.ord_unlinked_existing_id
        assert len(store.tables["orders"]) == orders_before_exist

        # Case 9 & Case 2: Safe recovery attempted TWICE -> strictly idempotent (1 order, 0 new payments)
        orders_before_recov = len(store.tables["orders"])
        payments_before_recov = len(store.tables["payments"])
        stock_before = store.tables["products"][0]["stock_quantity"]

        rec1 = client.post(f"/api/order-recovery/{store.pay_missing_recov_id}", headers=admin_hdr).json()
        assert rec1["ok"] is True
        assert rec1["created_new"] is True
        assert rec1["reconciliation_status"] == "order_recovered"
        assert rec1["validation_outcome"] == "VERIFIED"
        assert len(store.tables["orders"]) == orders_before_recov + 1
        assert len(store.tables["payments"]) == payments_before_recov
        assert store.tables["products"][0]["stock_quantity"] == stock_before - 1

        rec2 = client.post(f"/api/order-recovery/{store.pay_missing_recov_id}", headers=admin_hdr).json()
        assert rec2["ok"] is True
        assert rec2["created_new"] is False
        assert rec2["idempotent_hit"] is True
        assert rec2["order"]["id"] == rec1["order"]["id"]
        assert len(store.tables["orders"]) == orders_before_recov + 1

        # Case 10: Recovery fails cleanly when checkout snapshot is missing (0 orders forced)
        orders_before_nosnap = len(store.tables["orders"])
        nosnap_res = client.post(
            f"/api/order-recovery/{store.pay_missing_snapshot_id}", headers=admin_hdr
        ).json()
        assert nosnap_res["ok"] is False
        assert nosnap_res["reconciliation_status"] == "recovery_failed"
        assert len(store.tables["orders"]) == orders_before_nosnap

        # Case 12: Refund fallback < INR 500 auto-executes safely once; >= INR 500 queues human approval
        refunds_before = len(store.tables["refunds"])
        fb_low1 = client.post(
            f"/api/payment-reconciliation/{store.pay_missing_snapshot_id}/refund-fallback",
            json={"reason": "Snapshot missing; refund customer"},
            headers=admin_hdr,
        ).json()
        assert fb_low1["ok"] is True
        assert fb_low1["reconciliation_status"] == "refund_pending"
        assert fb_low1["refund"]["status"] == "completed"
        assert len(store.tables["refunds"]) == refunds_before + 1

        # Second fallback request must NOT create duplicate refund
        fb_low2 = client.post(
            f"/api/payment-reconciliation/{store.pay_missing_snapshot_id}/refund-fallback",
            json={"reason": "Duplicate click"},
            headers=admin_hdr,
        ).json()
        assert fb_low2["ok"] is True
        assert fb_low2["created_new"] is False
        assert len(store.tables["refunds"]) == refunds_before + 1

        # High-value >= 500 -> Human Approval Queue
        fb_high = client.post(
            f"/api/payment-reconciliation/{store.pay_high_value_fallback_id}/refund-fallback",
            json={"reason": "High value missing snapshot"},
            headers=admin_hdr,
        ).json()
        assert fb_high["ok"] is True
        assert fb_high["reconciliation_status"] == "human_review_required"
        assert fb_high["approval"]["status"] == "pending"
        assert "POL-REF-02" in fb_high["approval"]["policy_references"]

        # Case 11: Customer Helpdesk complaint triggers 6-agent safe recovery and returns real order number
        tkt_res = client.post(
            "/api/helpdesk/tickets",
            json={
                "channel": "chat",
                "subject": "Money debited, order missing",
                "message": f"My payment ZND-PAY-CHATREC was deducted but my order was not placed.",
                "payment_id": store.pay_complaint_recover_id,
                "transaction_reference": "ZND-PAY-CHATREC",
            },
            headers=cust_a_hdr,
        )
        assert tkt_res.status_code in (200, 201)
        cust_reply = tkt_res.json()["ticket"]["customer_safe_reply"] or ""
        assert "ZND-ORD-" in cust_reply

        # Direct Case Detail check
        detail = client.get(
            f"/api/payment-reconciliation/{store.pay_missing_recov_id}", headers=admin_hdr
        ).json()
        assert detail["case"]["reconciliation_status"] == "order_recovered"
        assert detail["order"]["id"] == rec1["order"]["id"]
        assert len(detail["recovery_attempts"]) >= 2
    finally:
        app.dependency_overrides.clear()


def test_rbac_isolation_and_modules_1_to_10_platform_apis() -> None:
    """Verifies Section 6 platform APIs, RBAC, customer isolation, and Modules 1,2,4,5,6,7,8,9,10."""
    client, store, db = _build_client()
    try:
        cust_a_tok = client.post(
            "/api/auth/customer/login",
            json={"email": "aarav.m14@zendora.demo", "password": "demo1234"},
        ).json()["access_token"]
        admin_tok = client.post(
            "/api/auth/admin/login",
            json={"email": "admin@zendora.demo", "password": "admin1234"},
        ).json()["access_token"]
        cust_hdr = {"Authorization": f"Bearer {cust_a_tok}"}
        admin_hdr = {"Authorization": f"Bearer {admin_tok}"}

        # 1. Unauthenticated (401) & Customer (403) RBAC checks across all Section 6 admin endpoints
        admin_get_routes = [
            "/api/incidents",
            "/api/incidents/cross-signal",
            "/api/payment-reconciliation",
            f"/api/copilot/{store.tkt_breached_id}",
            "/api/ticket-predictions",
            "/api/sla/summary",
            "/api/customer-intelligence",
            f"/api/customer-intelligence/{store.cust_a_id}",
            "/api/fraud-signals",
            "/api/ai-evaluation/dataset",
        ]
        for path in admin_get_routes:
            assert client.get(path).status_code == 401
            assert client.get(path, headers=cust_hdr).status_code == 403

        dir_res = client.get("/api/customer-intelligence", headers=admin_hdr)
        assert dir_res.status_code == 200
        assert dir_res.json()["count"] >= 2

        assert (
            client.post("/api/knowledge/query", json={"query": "refund"}, headers=cust_hdr).status_code
            == 403
        )
        assert (
            client.post(f"/api/order-recovery/{store.pay_missing_recov_id}", headers=cust_hdr).status_code
            == 403
        )

        # 2. Customer data isolation: Customer A cannot inspect Customer B's prediction guidance
        iso_res = client.get(
            f"/api/ticket-predictions/my/{store.tkt_cust_b_id}", headers=cust_hdr
        )
        assert iso_res.status_code in (403, 404)

        # 3. Modules 1 & 5: Multi-label departments + predictive complexity + customer-safe guidance
        ml_res = client.post(
            "/api/helpdesk/tickets",
            json={
                "channel": "chat",
                "subject": "Charged twice, delivery delayed, refund pending",
                "message": (
                    "I was charged twice for my order, delivery is delayed beyond estimate, "
                    "and my refund ZND-PAY-DUP02 has not arrived."
                ),
                "transaction_reference": "ZND-PAY-DUP02",
            },
            headers=cust_hdr,
        )
        assert ml_res.status_code in (200, 201)
        ml_tkt = ml_res.json()["ticket"]
        assert ml_tkt["support_guidance"]["handling_complexity"] in ("low", "medium", "high")

        # Customer A accesses their own safe guidance & checks Admin copilot / predictions
        my_guide = client.get(
            f"/api/ticket-predictions/my/{ml_tkt['id']}", headers=cust_hdr
        )
        assert my_guide.status_code == 200
        assert "ai_summary" not in my_guide.json()

        admin_ml = client.get(f"/api/copilot/{ml_tkt['id']}", headers=admin_hdr).json()
        assert admin_ml["predictive_intelligence"]["probability_calibrated"] is False
        assert "resolution_complexity" in admin_ml["predictive_intelligence"]
        assert "prediction_result" in admin_ml["predictive_intelligence"]
        assert "explanation" in admin_ml["predictive_intelligence"]
        assert "evidence_breakdown" in admin_ml
        assert "customer_history_summary" in admin_ml
        assert len(admin_ml["suggested_followup_questions"]) >= 1
        assert len(admin_ml["previous_similar_incidents"]) >= 1

        # 4. Module 2: Cross-Signal 2.0 4-way distinction + lifecycle statuses detected..closed
        cs = client.get("/api/incidents/cross-signal", headers=admin_hdr).json()
        assert cs["summary"]["total_correlations"] >= 1
        first_corr = cs["correlations"][0]
        assert "confirmed_facts" in first_corr
        assert "observed_correlations" in first_corr
        assert "suspected_root_causes" in first_corr
        assert "confidence_level" in first_corr

        promo = client.post(
            "/api/incidents/cross-signal/promote",
            json={"signature": first_corr["signature"]},
            headers=admin_hdr,
        ).json()
        inc_id = promo["incident"]["id"]
        for st in ("detected", "investigating", "confirmed", "mitigating", "resolved", "closed"):
            st_res = client.patch(
                f"/api/incidents/{inc_id}/status",
                json={"status": st, "notes": f"Moving to {st}"},
                headers=admin_hdr,
            )
            assert st_res.status_code == 200
            assert st_res.json()["incident"]["status"] == st

        # 5. Module 6: Configurable Response + Resolution SLA & Deterministic Escalation Sweep
        sla_cfg = client.patch(
            "/api/sla/config",
            json={
                "critical": 15,
                "high": 60,
                "medium": 240,
                "low": 1440,
                "response_critical": 5,
                "response_high": 15,
                "response_medium": 60,
                "response_low": 240,
            },
            headers=admin_hdr,
        )
        assert sla_cfg.status_code == 200
        sweep = client.post("/api/sla/check-escalations", headers=admin_hdr).json()
        assert sweep["escalated_count"] >= 1

        # 6. Module 7: Customer Memory privacy opt-out enforcement
        pref_upd = client.patch(
            "/api/customer-intelligence/me/preferences",
            json={"communication_preference": "detailed_updates", "retention_opt_out": True},
            headers=cust_hdr,
        )
        assert pref_upd.status_code == 200
        assert pref_upd.json()["retention_opt_out"] is True
        mem_after = client.get(
            f"/api/customer-intelligence/{store.cust_a_id}", headers=admin_hdr
        ).json()["memory_context"]
        assert mem_after["retention_opt_out"] is True
        assert mem_after["recent_tickets"] == []

        # 7. Module 8: Customer RAG Knowledge Assistant excludes internal notes; Admin includes them
        cust_rag = client.post(
            "/api/knowledge/ask",
            json={"query": "refund policy threshold"},
            headers=cust_hdr,
        ).json()
        assert all(c["source_title"] for c in cust_rag["citations"])
        assert not any("Internal" in c["source_title"] for c in cust_rag["citations"])

        admin_rag = client.post(
            "/api/knowledge/query",
            json={"query": "duplicate payment recovery internal", "include_internal": True},
            headers=admin_hdr,
        ).json()
        assert len(admin_rag["citations"]) >= 1

        # 8. Module 9: Fraud & Abuse Risk Signal detection + neutral specialist review update
        fraud_submit = client.post(
            "/api/helpdesk/tickets",
            json={
                "channel": "chat",
                "subject": "Requesting refund again for ZND-PAY-OK01",
                "message": "Please send a refund for payment ZND-PAY-OK01 again.",
                "payment_id": store.pay_ok_id,
                "transaction_reference": "ZND-PAY-OK01",
            },
            headers=cust_hdr,
        )
        assert fraud_submit.status_code in (200, 201)
        fraud_tkt_id = fraud_submit.json()["ticket"]["id"]
        signals = client.get("/api/fraud-signals", headers=admin_hdr).json()["risk_signals"]
        risk_tkt = next((s for s in signals if s["ticket_id"] == fraud_tkt_id), None)
        assert risk_tkt is not None
        assert any(i["code"] == "multiple_refunds_same_payment" for i in risk_tkt["indicators"])
        assert risk_tkt["auto_labeled_fraud"] is False if "auto_labeled_fraud" in risk_tkt else True
        rev = client.patch(
            f"/api/fraud-signals/{fraud_tkt_id}/review",
            json={"review_status": "escalated", "review_notes": "Checking duplicate refund claims"},
            headers=admin_hdr,
        )
        assert rev.status_code == 200
        assert rev.json()["review_status"] == "escalated"

        # 9. Module 10: Eval Lab custom case save + Read-Only Dry Run zero side-effects
        orders_snap = len(store.tables["orders"])
        refunds_snap = len(store.tables["refunds"])
        save_res = client.post(
            "/api/ai-evaluation/cases",
            json={
                "title": "Custom M14 Recovery Check",
                "subject": "Money cut order missing",
                "description": "Paid ₹450 but order did not place",
                "scenario": "missing_order_450",
                "expected_category": "order_creation",
                "expected_department": "payments_ops",
            },
            headers=admin_hdr,
        )
        assert save_res.status_code == 200

        eval_run = client.post("/api/ai-evaluation/run", headers=admin_hdr).json()
        assert eval_run["read_only_dry_run"] is True
        assert eval_run["total_cases"] >= 11
        assert "actual_department" in eval_run["results"][0]
        assert "extracted_entities" in eval_run["results"][0]
        # Guarantee Eval Lab created ZERO real orders or refunds
        assert len(store.tables["orders"]) == orders_snap
        assert len(store.tables["refunds"]) == refunds_snap

        # 10. Verify N+1 batching in list_customer_tickets preserves isolation & messages cleanly
        cust_tkts = client.get("/api/helpdesk/tickets", headers=cust_hdr)
        assert cust_tkts.status_code == 200
        returned_tkts = cust_tkts.json()["tickets"]
        assert len(returned_tkts) >= 2
        assert all(t["id"] != store.tkt_cust_b_id for t in returned_tkts)
    finally:
        app.dependency_overrides.clear()


def test_chatbot_skips_redundant_llm_calls_on_clear_signals(monkeypatch: pytest.MonkeyPatch) -> None:
    """Clear catalog Q&A and ref-backed complaints must skip Understand/Classify LLM hops."""
    from app.core.config import get_settings

    monkeypatch.setenv("GEMINI_API_KEY", "fake-key-for-routing-check")
    get_settings.cache_clear()
    client, store, _ = _build_client()
    calls: list[str] = []

    def counting_gen_json(self, **kwargs):  # type: ignore[no-untyped-def]
        calls.append("generate_json")
        return None

    def counting_gen_text(self, **kwargs):  # type: ignore[no-untyped-def]
        calls.append("generate_text")
        return "Zendora BassPods Lite (ZND-M14-450) is ₹450 and currently in stock."

    monkeypatch.setattr("app.ai.gemini_client.GeminiClient.generate_json", counting_gen_json)
    monkeypatch.setattr("app.ai.gemini_client.GeminiClient.generate_text", counting_gen_text)

    try:
        cust_tok = client.post(
            "/api/auth/customer/login",
            json={"email": "aarav.m14@zendora.demo", "password": "demo1234"},
        ).json()["access_token"]
        hdr = {"Authorization": f"Bearer {cust_tok}"}

        calls.clear()
        qa_res = client.post(
            "/api/helpdesk/tickets",
            json={
                "channel": "chat",
                "subject": "Headphones stock",
                "message": "What wireless headphones or smartwatches are in stock?",
            },
            headers=hdr,
        )
        assert qa_res.status_code == 201
        assert calls == ["generate_text"]
        assert "BassPods Lite" in (qa_res.json()["ticket"]["customer_safe_reply"] or "")

        calls.clear()
        rec_res = client.post(
            "/api/helpdesk/tickets",
            json={
                "channel": "chat",
                "subject": "Money cut order missing",
                "message": "My payment ZND-PAY-CHATREC was deducted but my order was not placed.",
                "payment_id": store.pay_complaint_recover_id,
                "transaction_reference": "ZND-PAY-CHATREC",
            },
            headers=hdr,
        )
        assert rec_res.status_code == 201
        assert "generate_json" not in calls
        assert "ZND-ORD-" in (rec_res.json()["ticket"]["customer_safe_reply"] or "")
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()


def test_gemini_thinking_config_and_max_tokens_truncation_guard() -> None:
    """Verify minimal thinkingConfig for Gemini 3/2.5, 2048 text cap, and truncated MAX_TOKENS guard."""
    import json as _json
    import httpx as _httpx
    from app.ai.gemini_client import GeminiClient
    from app.core.config import Settings

    captured_payloads: list[dict] = []

    def _make_transport(finish_reason: str, reply_text: str):
        def _handler(request: _httpx.Request) -> _httpx.Response:
            body = _json.loads(request.content.decode("utf-8"))
            captured_payloads.append(body)
            return _httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "finishReason": finish_reason,
                            "content": {"parts": [{"text": reply_text}]},
                        }
                    ]
                },
            )

        return _httpx.MockTransport(_handler)

    # 1. Gemini 3 uses thinkingLevel="minimal", maxOutputTokens=2048, and drops mid-word MAX_TOKENS cutoffs
    s_g3 = Settings(
        app_name="Zendora",
        app_env="test",
        supabase_url="https://mock.supabase.co",
        supabase_service_role_key="mock-service",
        supabase_anon_key="mock-anon",
        gemini_api_key="test-key",
        gemini_model="gemini-3-flash-preview",
    )
    truncated_client = GeminiClient(
        settings=s_g3,
        transport=_make_transport(
            "MAX_TOKENS",
            "Looking at your account, I see several active orders:\n\n*   **Z",
        ),
    )
    res_truncated = truncated_client.generate_text(
        system_instruction="Help", user_prompt="Where is my order?"
    )
    assert res_truncated is None
    assert captured_payloads[0]["generationConfig"]["maxOutputTokens"] == 2048
    assert captured_payloads[0]["generationConfig"]["thinkingConfig"] == {
        "thinkingLevel": "minimal"
    }

    # 2. Gemini 2.5 uses thinkingBudget=0 and preserves complete STOP answers
    s_g25 = Settings(
        app_name="Zendora",
        app_env="test",
        supabase_url="https://mock.supabase.co",
        supabase_service_role_key="mock-service",
        supabase_anon_key="mock-anon",
        gemini_api_key="test-key",
        gemini_model="gemini-2.5-flash",
    )
    ok_client = GeminiClient(
        settings=s_g25,
        transport=_make_transport("STOP", "Your order ZND-ORD-OK01 is currently dispatched."),
    )
    res_ok = ok_client.generate_text(
        system_instruction="Help", user_prompt="Where is my order?"
    )
    assert res_ok == "Your order ZND-ORD-OK01 is currently dispatched."
    assert captured_payloads[-1]["generationConfig"]["thinkingConfig"] == {
        "thinkingBudget": 0
    }


def test_unreceived_order_phrase_returns_complete_order_and_tracking_status(monkeypatch) -> None:
    """Verify informal 'didnt recieved' routes deterministically to delivery + complete tracking status."""
    from datetime import datetime, timedelta, timezone

    client, store, _db = _build_client()
    now = datetime.now(timezone.utc)
    ord_b_id = "60000000-0000-4000-8000-000000009901"
    store.tables["orders"].append(
        {
            "id": ord_b_id,
            "order_number": "ZND-ORD-B100",
            "customer_id": store.cust_b_id,
            "checkout_ref": "CHK-B-100",
            "total_amount": 450.0,
            "status": "confirmed",
            "shipping_address": "22 Marine Drive, Kochi 682031",
            "created_at": now.isoformat(),
        }
    )
    store.tables["deliveries"].append(
        {
            "id": "70000000-0000-4000-8000-000000009901",
            "order_id": ord_b_id,
            "customer_id": store.cust_b_id,
            "tracking_number": "ZND-TRK-B100",
            "carrier": "Zendora Express",
            "status": "dispatched",
            "current_hub": "Ernakulam Sorting Hub",
            "estimated_delivery_at": (now + timedelta(days=2)).isoformat(),
            "delay_reason": None,
            "created_at": now.isoformat(),
        }
    )

    llm_calls: list[str] = []
    monkeypatch.setattr(
        "app.ai.gemini_client.GeminiClient.generate_json",
        lambda self, **kw: llm_calls.append("generate_json") or None,
    )
    monkeypatch.setattr(
        "app.ai.gemini_client.GeminiClient.generate_text",
        lambda self, **kw: llm_calls.append("generate_text") or None,
    )

    try:
        cust_tok = client.post(
            "/api/auth/customer/login",
            json={"email": "diya.m14@zendora.demo", "password": "demo1234"},
        ).json()["access_token"]
        hdr = {"Authorization": f"Bearer {cust_tok}"}
        res = client.post(
            "/api/helpdesk/tickets",
            json={
                "channel": "chat",
                "subject": "i have ordered my product but didnt recieved",
                "message": "i have ordered my product but didnt recieved",
            },
            headers=hdr,
        )
        assert res.status_code == 201
        tkt = res.json()["ticket"]
        reply = tkt["customer_safe_reply"] or ""
        assert "category" not in tkt
        assert llm_calls == []
        stored_tkt = next(row for row in store.tables["tickets"] if row["id"] == tkt["id"])
        assert stored_tkt["category"] == "delivery"
        assert "ZND-ORD-B100" in reply
        assert "ZND-TRK-B100" in reply
        assert "dispatched" in reply
        assert "Ernakulam Sorting Hub" in reply
        assert not reply.endswith("**Z")
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()


def test_admin_reconciliation_syncs_customer_ticket_messages_and_no_empty_resolve(monkeypatch) -> None:
    """Verify Reconciliation actions update linked tickets/messages and empty knowledge replies never mark resolved."""
    client, store, _db = _build_client()
    try:
        admin_tok = client.post(
            "/api/auth/admin/login",
            json={"email": "admin@zendora.demo", "password": "admin1234"},
        ).json()["access_token"]
        cust_a_tok = client.post(
            "/api/auth/customer/login",
            json={"email": "aarav.m14@zendora.demo", "password": "demo1234"},
        ).json()["access_token"]
        admin_hdr = {"Authorization": f"Bearer {admin_tok}"}
        cust_a_hdr = {"Authorization": f"Bearer {cust_a_tok}"}

        # 1. Customer submits complaint tied to missing-snapshot payment -> escalated initially
        tkt_res = client.post(
            "/api/helpdesk/tickets",
            json={
                "channel": "chat",
                "subject": "Money cut without snapshot",
                "message": "My payment ZND-PAY-NOSNAP01 was charged but no order appeared.",
                "payment_id": store.pay_missing_snapshot_id,
                "transaction_reference": "ZND-PAY-NOSNAP01",
            },
            headers=cust_a_hdr,
        )
        assert tkt_res.status_code == 201
        tkt_id = tkt_res.json()["ticket"]["id"]

        # Admin executes refund fallback in Reconciliation -> customer ticket MUST receive updated message & resolved status
        fb_res = client.post(
            f"/api/payment-reconciliation/{store.pay_missing_snapshot_id}/refund-fallback",
            json={"reason": "Confirmed missing checkout snapshot; simulated refund issued."},
            headers=admin_hdr,
        )
        assert fb_res.status_code == 200
        ref_code = fb_res.json()["refund"]["refund_ref"]

        cust_view = client.get(f"/api/helpdesk/tickets/{tkt_id}", headers=cust_a_hdr)
        assert cust_view.status_code == 200
        cust_tkt = cust_view.json()["ticket"]
        assert "resolved" in (cust_tkt["customer_safe_status"] or "").lower()
        assert ref_code in (cust_tkt["customer_safe_reply"] or "")
        assert any(
            ref_code in (m.get("message") or "")
            for m in cust_tkt["messages"]
            if m.get("sender_type") != "customer"
        )

        # 2. Empty assistant_reply on knowledge inquiry MUST escalate rather than falsely closing 'resolved'
        cust_b_tok = client.post(
            "/api/auth/customer/login",
            json={"email": "diya.m14@zendora.demo", "password": "demo1234"},
        ).json()["access_token"]
        cust_b_hdr = {"Authorization": f"Bearer {cust_b_tok}"}
        monkeypatch.setattr(
            "app.services.knowledge_assistant_service.answer_customer_question",
            lambda *a, **kw: {"reply": "", "llm_used": True, "refs": [], "rag": {}},
        )
        empty_res = client.post(
            "/api/helpdesk/tickets",
            json={
                "channel": "chat",
                "subject": "What wireless headphones are in stock?",
                "message": "What wireless headphones are in stock?",
            },
            headers=cust_b_hdr,
        )
        assert empty_res.status_code == 201
        empty_tkt = empty_res.json()["ticket"]
        stored_empty = next(row for row in store.tables["tickets"] if row["id"] == empty_tkt["id"])
        assert stored_empty["status"] == "escalated"
        assert "support specialist" in (empty_tkt["customer_safe_reply"] or "").lower()
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()

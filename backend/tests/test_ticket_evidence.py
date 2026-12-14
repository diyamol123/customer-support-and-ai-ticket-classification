"""Tests for customer screenshot attachments and transaction/refund/UTR reference handling."""

import base64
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
from app.services.ticket_evidence import (
    decode_message_evidence,
    encode_message_with_evidence,
    sanitize_attachments_list,
)

# Valid minimal 1x1 PNG & JPEG base64 fixtures
_PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "+A8AAQUBAScY42YAAAAASUVORK5CYII="
)
_PNG_DATA_URL = f"data:image/png;base64,{_PNG_B64}"
_JPG_DATA_URL = f"data:image/jpeg;base64,{base64.b64encode(b'fake-jpeg-bytes-for-test').decode('ascii')}"


class EvidenceMockStore:
    """In-memory PostgREST simulator for ticket screenshot & reference tests."""

    def __init__(self) -> None:
        self.aarav_id = "30000000-0000-4000-8000-000000000001"
        self.diya_id = "30000000-0000-4000-8000-000000000002"
        self.aarav_payment_id = "70000000-0000-4000-8000-000000000002"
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
            "orders": [],
            "payments": [
                {
                    "id": self.aarav_payment_id,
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
                    "payment_id": self.aarav_payment_id,
                    "order_id": None,
                    "customer_id": self.aarav_id,
                    "amount": 450.0,
                    "currency": "INR",
                    "reason": "Missing order recovery refund",
                    "status": "pending",
                    "is_mock": True,
                    "created_at": "2026-11-26T10:05:00Z",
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
            "products": [],
            "categories": [],
            "deliveries": [],
            "system_events": [],
            "semantic_clusters": [],
            "incidents": [],
            "tickets": [],
            "ticket_messages": [],
            "ai_activity_events": [],
            "human_approval_requests": [],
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
                    "created_at": "2026-12-02T15:30:00Z",
                    "updated_at": "2026-12-02T15:30:00Z",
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


def _build_client() -> tuple[TestClient, EvidenceMockStore]:
    store = EvidenceMockStore()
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


def test_evidence_encoding_decoding_and_validation() -> None:
    # Plain message stays completely untouched when no attachment/tx ref present
    plain = "Where is my order?"
    assert encode_message_with_evidence(plain) == plain
    assert decode_message_evidence(plain) == {
        "message": plain,
        "attachments": [],
        "transaction_reference": None,
    }

    encoded = encode_message_with_evidence(
        "Here is my payment proof",
        transaction_reference="UTR123456789",
        attachments=[
            {
                "name": "../upi/receipt.png",
                "mime_type": "image/png",
                "data_url": _PNG_DATA_URL,
            }
        ],
    )
    decoded = decode_message_evidence(encoded)
    assert decoded["message"] == "Here is my payment proof"
    assert decoded["transaction_reference"] == "UTR123456789"
    assert len(decoded["attachments"]) == 1
    assert "/" not in decoded["attachments"][0]["name"]

    # Reject unsafe SVG uploads and forged prefixes
    for bad in (
        {"name": "xss.svg", "mime_type": "image/svg+xml", "data_url": _PNG_DATA_URL},
        {"name": "mismatch.png", "mime_type": "image/png", "data_url": _JPG_DATA_URL},
    ):
        try:
            sanitize_attachments_list([bad])
            raise AssertionError("Expected ValueError for unsafe/mismatched attachment")
        except ValueError:
            pass


def test_helpdesk_screenshots_and_refund_utr_end_to_end() -> None:
    client, store = _build_client()
    try:
        aarav_headers = _login(client, "aarav@zendora.demo")
        diya_headers = _login(client, "diya@zendora.demo")
        admin_headers = _login(client, "admin@zendora.demo", "admin1234", admin=True)

        # 1. Ticket via ZND-REF-... resolves linked payment + preserves PNG screenshot cleanly
        res = client.post(
            "/api/helpdesk/tickets",
            headers=aarav_headers,
            json={
                "channel": "chat",
                "subject": "Checking pending refund receipt",
                "message": "Please verify my refund status with attached proof.",
                "transaction_reference": "ZND-REF-TEST-1",
                "attachments": [
                    {
                        "name": "upi-receipt.png",
                        "mime_type": "image/png",
                        "data_url": _PNG_DATA_URL,
                    }
                ],
            },
        )
        assert res.status_code == 201, res.text
        ticket = res.json()["ticket"]
        assert ticket["payment_id"] == store.aarav_payment_id
        assert ticket["transaction_reference"] == "ZND-REF-TEST-1"
        assert len(ticket["attachments"]) == 1
        assert ticket["attachments"][0]["name"] == "upi-receipt.png"
        assert "<!--ZND_EVIDENCE:" not in ticket["messages"][0]["message"]
        assert "ai_summary" not in ticket

        # 2. Email with external Bank/UPI UTR + screenshot never blindly auto-refunds
        initial_refund_count = len(store.tables["refunds"])
        utr_res = client.post(
            "/api/helpdesk/email",
            headers=aarav_headers,
            json={
                "sender_email": "aarav@zendora.demo",
                "subject": "External UTR debit check",
                "message": "Amount debited from my bank UPI app during checkout.",
                "transaction_reference": "UTR8844221199",
                "attachments": [
                    {
                        "name": "bank-sms.jpg",
                        "mime_type": "image/jpeg",
                        "data_url": _JPG_DATA_URL,
                    }
                ],
            },
        )
        assert utr_res.status_code == 201, utr_res.text
        utr_ticket = utr_res.json()["ticket"]
        assert utr_ticket["status"] == "escalated"
        assert utr_ticket["transaction_reference"] == "UTR8844221199"
        assert len(utr_ticket["attachments"]) == 1
        assert len(store.tables["refunds"]) == initial_refund_count

        # 3. Follow-up sending ONLY a screenshot + UTR (blank message) succeeds
        fup_res = client.post(
            f"/api/helpdesk/tickets/{utr_ticket['id']}/messages",
            headers=aarav_headers,
            json={
                "message": "",
                "transaction_reference": "UTR8844221199-REV2",
                "attachments": [
                    {
                        "name": "statement.png",
                        "mime_type": "image/png",
                        "data_url": _PNG_DATA_URL,
                    }
                ],
            },
        )
        assert fup_res.status_code == 201, fup_res.text
        updated = fup_res.json()["ticket"]
        assert updated["transaction_reference"] == "UTR8844221199-REV2"
        assert len(updated["attachments"]) == 2
        assert any("attached" in m["message"].lower() for m in updated["messages"] if m["sender_type"] == "support")

        # 4. Admin can view customer screenshots & transaction ref cleanly on ticket monitor API
        adm_res = client.get(
            f"/api/admin/tickets/{utr_ticket['id']}/events",
            headers=admin_headers,
        )
        assert adm_res.status_code == 200, adm_res.text
        adm_data = adm_res.json()
        assert adm_data["transaction_reference"] == "UTR8844221199-REV2"
        assert len(adm_data["customer_attachments"]) == 2
        assert all("<!--ZND_EVIDENCE:" not in m["message"] for m in adm_data["messages"])

        # 5. Customer isolation: Diya cannot view Aarav's ticket or link Aarav's refund ref
        assert (
            client.get(
                f"/api/helpdesk/tickets/{ticket['id']}",
                headers=diya_headers,
            ).status_code
            == 403
        )
        diya_res = client.post(
            "/api/helpdesk/tickets",
            headers=diya_headers,
            json={
                "channel": "chat",
                "subject": "Trying someone else refund ref",
                "message": "Check refund ref please",
                "transaction_reference": "ZND-REF-TEST-1",
            },
        )
        assert diya_res.status_code == 201
        assert diya_res.json()["ticket"]["payment_id"] is None

        # 6. Unsafe SVG payload rejected cleanly
        bad_res = client.post(
            "/api/helpdesk/tickets",
            headers=aarav_headers,
            json={
                "channel": "chat",
                "subject": "Invalid attachment",
                "message": "Trying svg",
                "attachments": [
                    {
                        "name": "bad.svg",
                        "mime_type": "image/svg+xml",
                        "data_url": _PNG_DATA_URL,
                    }
                ],
            },
        )
        assert bad_res.status_code == 422
    finally:
        app.dependency_overrides.clear()

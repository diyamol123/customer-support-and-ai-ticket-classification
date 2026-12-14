"""Milestone 2 automated tests covering auth, catalog, cart, checkout scenarios A-E, tracking, cancel, and isolation."""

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


class FakePostgrestStore:
    """In-memory PostgREST simulator ONLY for offline unit tests (production uses Supabase)."""

    def __init__(self) -> None:
        cat_audio = "10000000-0000-4000-8000-000000000001"
        cat_watch = "10000000-0000-4000-8000-000000000002"
        self.tables: dict[str, list[dict[str, Any]]] = {
            "categories": [
                {"id": cat_audio, "name": "Audio & Headphones", "slug": "audio-headphones"},
                {"id": cat_watch, "name": "Smart Watches & Wearables", "slug": "smart-watches"},
            ],
            "products": [
                {
                    "id": "20000000-0000-4000-8000-000000000001",
                    "category_id": cat_audio,
                    "sku": "ZND-SKU-001",
                    "name": "Zendora Pulse Wireless Headphones",
                    "slug": "zendora-pulse-wireless-headphones",
                    "description": "Wireless headphones",
                    "price": 450.0,
                    "stock_quantity": 10,
                    "image_url": "https://example.com/headphones.jpg",
                    "is_active": True,
                },
                {
                    "id": "20000000-0000-4000-8000-000000000003",
                    "category_id": cat_watch,
                    "sku": "ZND-SKU-003",
                    "name": "Zendora SmartWatch Active S2",
                    "slug": "zendora-smartwatch-active-s2",
                    "description": "Smart watch",
                    "price": 750.0,
                    "stock_quantity": 5,
                    "image_url": "https://example.com/watch.jpg",
                    "is_active": True,
                },
            ],
            "customers": [
                {
                    "id": "30000000-0000-4000-8000-000000000001",
                    "full_name": "Aarav Menon",
                    "email": "aarav@zendora.demo",
                    "phone": "+91-9847010001",
                    "password_hash": hash_password("demo1234"),
                },
                {
                    "id": "30000000-0000-4000-8000-000000000002",
                    "full_name": "Diya Nair",
                    "email": "diya@zendora.demo",
                    "phone": "+91-9847010002",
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
            "cart_items": [],
            "orders": [],
            "order_items": [],
            "payments": [],
            "deliveries": [],
            "refunds": [],
            "system_events": [],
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
            elif raw_val.startswith("gt."):
                if float(row.get(key, 0)) <= float(raw_val[3:]):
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
                record = {"id": str(uuid.uuid4()), "created_at": "2026-11-26T15:00:00Z", **item}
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
            deleted = []
            kept = []
            for r in rows:
                if self._matches(r, params):
                    deleted.append(dict(r))
                else:
                    kept.append(r)
            self.tables[table] = kept
            return httpx.Response(200, json=deleted)

        return httpx.Response(405, json={"error": "Method not allowed"})


def _build_test_client() -> tuple[TestClient, FakePostgrestStore]:
    store = FakePostgrestStore()
    settings = Settings(
        app_name="Zendora API",
        app_env="test",
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="sb_secret_test",
        supabase_anon_key="sb_publishable_test",
        auth_secret="test-auth-secret",
        token_ttl_hours=24,
        cors_origins=("http://localhost:3000",),
        auto_refund_max_amount=500.0,
        silent_incident_threshold=4,
        clustering_similarity_threshold=0.78,
    )
    mock_db = SupabaseClient(settings=settings, transport=httpx.MockTransport(store.handle))
    app.dependency_overrides[get_db] = lambda: mock_db
    return TestClient(app), store


def _login(client: TestClient, email: str, password: str = "demo1234", admin: bool = False) -> str:
    endpoint = "/api/auth/admin/login" if admin else "/api/auth/customer/login"
    resp = client.post(endpoint, json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def test_catalog_browse_and_search() -> None:
    client, _ = _build_test_client()
    try:
        cats = client.get("/api/categories")
        assert cats.status_code == 200
        assert cats.json()["count"] == 2

        prods = client.get("/api/products", params={"search": "headphones"})
        assert prods.status_code == 200
        assert prods.json()["count"] == 1
        assert prods.json()["products"][0]["price"] == 450.0

        detail = client.get("/api/products/zendora-pulse-wireless-headphones")
        assert detail.status_code == 200
        assert detail.json()["product"]["sku"] == "ZND-SKU-001"
    finally:
        app.dependency_overrides.clear()


def test_cart_validation_and_scenario_a_normal_checkout() -> None:
    client, store = _build_test_client()
    try:
        token = _login(client, "aarav@zendora.demo")
        headers = {"Authorization": f"Bearer {token}"}

        # Empty cart validation fails cleanly
        empty = client.post("/api/cart/validate", headers=headers)
        assert empty.status_code == 200
        assert empty.json()["valid"] is False

        # Add headphones (INR 450) x 2
        added = client.post(
            "/api/cart/items",
            headers=headers,
            json={"product_id": "20000000-0000-4000-8000-000000000001", "quantity": 2},
        )
        assert added.status_code == 200
        assert added.json()["total_amount"] == 900.0
        assert added.json()["valid"] is True

        # Scenario A normal checkout
        checkout = client.post(
            "/api/checkout",
            headers=headers,
            json={
                "shipping_address": "14 Marine Drive, Kochi 682011",
                "payment_method": "mock_upi",
                "demo_scenario": "scenario_a",
            },
        )
        assert checkout.status_code == 200
        data = checkout.json()
        assert data["outcome"] == "order_confirmed"
        assert data["order_created"] is True
        assert data["is_mock"] is True
        assert data["order"]["total_amount"] == 900.0
        assert data["order"]["delivery"]["status"] == "in_transit"
        assert store.tables["products"][0]["stock_quantity"] == 8
        assert store.tables["cart_items"] == []
    finally:
        app.dependency_overrides.clear()


def test_scenario_b_payment_succeeded_order_missing() -> None:
    client, store = _build_test_client()
    try:
        token = _login(client, "aarav@zendora.demo")
        headers = {"Authorization": f"Bearer {token}"}

        client.post(
            "/api/cart/items",
            headers=headers,
            json={"product_id": "20000000-0000-4000-8000-000000000001", "quantity": 1},
        )
        checkout = client.post(
            "/api/checkout",
            headers=headers,
            json={
                "shipping_address": "14 Marine Drive, Kochi 682011",
                "payment_method": "mock_upi",
                "demo_scenario": "scenario_b",
            },
        )
        assert checkout.status_code == 200
        data = checkout.json()
        assert data["outcome"] == "order_creation_failed"
        assert data["payment_status"] == "succeeded"
        assert data["order_created"] is False
        assert data["order"] is None
        assert len(store.tables["orders"]) == 0
        assert len(store.tables["payments"]) == 1
        assert store.tables["payments"][0]["order_id"] is None
        assert store.tables["system_events"][0]["event_type"] == "order_creation_failed"
    finally:
        app.dependency_overrides.clear()


def test_scenarios_c_d_e_and_order_cancel_and_isolation() -> None:
    client, store = _build_test_client()
    try:
        aarav_headers = {"Authorization": f"Bearer {_login(client, 'aarav@zendora.demo')}"}
        diya_headers = {"Authorization": f"Bearer {_login(client, 'diya@zendora.demo')}"}
        admin_headers = {"Authorization": f"Bearer {_login(client, 'admin@zendora.demo', 'admin1234', admin=True)}"}

        # Admin token must be blocked on customer endpoints
        blocked_admin = client.get("/api/orders", headers=admin_headers)
        assert blocked_admin.status_code == 403

        # Scenario C: Duplicate payment
        client.post(
            "/api/cart/items",
            headers=aarav_headers,
            json={"product_id": "20000000-0000-4000-8000-000000000001", "quantity": 1},
        )
        res_c = client.post(
            "/api/checkout",
            headers=aarav_headers,
            json={"shipping_address": "Kochi", "demo_scenario": "scenario_c"},
        )
        assert res_c.status_code == 200
        assert res_c.json()["outcome"] == "duplicate_payment_occurred"
        assert len(res_c.json()["payments"]) == 2
        order_c_id = res_c.json()["order"]["id"]

        # Customer isolation: Diya cannot view, track, or cancel Aarav's order
        assert client.get(f"/api/orders/{order_c_id}", headers=diya_headers).status_code == 403
        assert client.get(f"/api/orders/{order_c_id}/tracking", headers=diya_headers).status_code == 403
        assert (
            client.post(
                f"/api/orders/{order_c_id}/cancel",
                headers=diya_headers,
                json={"reason": "Not my order"},
            ).status_code
            == 403
        )

        # Aarav cancels order C -> stock restored and pending mock refund created
        cancel_res = client.post(
            f"/api/orders/{order_c_id}/cancel",
            headers=aarav_headers,
            json={"reason": "Changed mind"},
        )
        assert cancel_res.status_code == 200
        assert cancel_res.json()["order"]["status"] == "cancelled"
        assert cancel_res.json()["refund"]["status"] == "pending"
        assert cancel_res.json()["refund"]["is_mock"] is True
        assert store.tables["products"][0]["stock_quantity"] == 10

        # Scenario D: Delivery Delay
        client.post(
            "/api/cart/items",
            headers=diya_headers,
            json={"product_id": "20000000-0000-4000-8000-000000000003", "quantity": 1},
        )
        res_d = client.post(
            "/api/checkout",
            headers=diya_headers,
            json={"shipping_address": "Panampilly Nagar, Kochi", "demo_scenario": "scenario_d"},
        )
        assert res_d.status_code == 200
        assert res_d.json()["outcome"] == "order_delayed"
        assert res_d.json()["order"]["delivery"]["status"] == "delayed"

        # Scenario E: Refund Pending at checkout
        client.post(
            "/api/cart/items",
            headers=diya_headers,
            json={"product_id": "20000000-0000-4000-8000-000000000001", "quantity": 1},
        )
        res_e = client.post(
            "/api/checkout",
            headers=diya_headers,
            json={"shipping_address": "Panampilly Nagar, Kochi", "demo_scenario": "scenario_e"},
        )
        assert res_e.status_code == 200
        assert res_e.json()["outcome"] == "refund_pending"
        assert res_e.json()["refund"]["status"] == "pending"
        assert client.get("/api/refunds", headers=diya_headers).json()["count"] == 1
        assert client.get("/api/payments", headers=aarav_headers).json()["count"] == 2
    finally:
        app.dependency_overrides.clear()


def test_customer_register_and_auth_validation() -> None:
    client, _ = _build_test_client()
    try:
        bad_login = client.post(
            "/api/auth/customer/login",
            json={"email": "aarav@zendora.demo", "password": "wrong-password"},
        )
        assert bad_login.status_code == 401

        reg = client.post(
            "/api/auth/customer/register",
            json={
                "full_name": "Neha George",
                "email": "neha@zendora.demo",
                "phone": "+91-9847099999",
                "password": "password123",
            },
        )
        assert reg.status_code == 201
        token = reg.json()["access_token"]
        me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me.status_code == 200
        assert me.json()["email"] == "neha@zendora.demo"
    finally:
        app.dependency_overrides.clear()

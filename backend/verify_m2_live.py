"""Live Milestone 2 verification script against running FastAPI + Supabase."""

import sys
import httpx

BASE_URL = "http://127.0.0.1:8000"


def _assert(cond: bool, msg: str) -> None:
    if not cond:
        print(f"[FAIL] {msg}")
        sys.exit(1)


def main() -> int:
    print("=== Zendora Milestone 2 — Live API + Supabase Verification ===")
    try:
        client = httpx.Client(base_url=BASE_URL, timeout=15.0)
        health = client.get("/health")
    except httpx.ConnectError:
        print(f"[FAIL] Cannot reach {BASE_URL}. Start the server first:")
        print("       uvicorn app.main:app --reload --port 8000")
        return 1

    _assert(health.status_code == 200, f"/health returned {health.status_code}")

    # 1. Categories & Product Search
    cats = client.get("/api/categories").json()
    _assert(cats["count"] >= 5, f"Expected >= 5 categories, got {cats['count']}")
    print(f"  [PASS] GET /api/categories -> {cats['count']} categories")

    prods = client.get("/api/products", params={"search": "headphones"}).json()
    _assert(prods["count"] >= 1, "Headphones search returned 0 products")
    headphones = prods["products"][0]
    print(f"  [PASS] GET /api/products?search=headphones -> {headphones['sku']} (INR {headphones['price']})")

    # 2. Login as Aarav and Diya
    aarav_login = client.post(
        "/api/auth/customer/login",
        json={"email": "aarav@zendora.demo", "password": "demo1234"},
    )
    _assert(aarav_login.status_code == 200, f"Aarav login failed: {aarav_login.text}")
    aarav_headers = {"Authorization": f"Bearer {aarav_login.json()['access_token']}"}

    diya_login = client.post(
        "/api/auth/customer/login",
        json={"email": "diya@zendora.demo", "password": "demo1234"},
    )
    _assert(diya_login.status_code == 200, f"Diya login failed: {diya_login.text}")
    diya_headers = {"Authorization": f"Bearer {diya_login.json()['access_token']}"}
    print("  [PASS] POST /api/auth/customer/login -> Aarav & Diya authenticated")

    # 3. Add to Cart & Validate Cart
    cart_add = client.post(
        "/api/cart/items",
        headers=aarav_headers,
        json={"product_id": headphones["id"], "quantity": 1},
    )
    _assert(cart_add.status_code == 200, f"Add to cart failed: {cart_add.text}")
    cart_val = client.post("/api/cart/validate", headers=aarav_headers)
    _assert(cart_val.status_code == 200 and cart_val.json()["valid"] is True, "Cart validation failed")
    print(f"  [PASS] Cart add & validate -> INR {cart_val.json()['total_amount']}")

    # 4. Checkout (Scenario A)
    checkout = client.post(
        "/api/checkout",
        headers=aarav_headers,
        json={
            "shipping_address": "14 Marine Drive, Kochi 682011",
            "payment_method": "mock_upi",
            "demo_scenario": "scenario_a",
        },
    )
    _assert(checkout.status_code == 200, f"Checkout failed: {checkout.text}")
    chk_data = checkout.json()
    _assert(chk_data["outcome"] == "order_confirmed", f"Unexpected outcome: {chk_data}")
    order_id = chk_data["order"]["id"]
    print(f"  [PASS] POST /api/checkout (scenario_a) -> Order {chk_data['order']['order_number']} confirmed")

    # 5. Tracking & Customer Isolation Check
    tracking = client.get(f"/api/orders/{order_id}/tracking", headers=aarav_headers)
    _assert(tracking.status_code == 200, f"Tracking failed: {tracking.text}")
    print(f"  [PASS] GET /api/orders/{{id}}/tracking -> {tracking.json()['delivery']['status']}")

    forbidden = client.get(f"/api/orders/{order_id}", headers=diya_headers)
    _assert(forbidden.status_code == 403, f"Expected 403 isolation, got {forbidden.status_code}")
    print("  [PASS] Customer isolation -> Diya blocked (403) from Aarav's order")

    # 6. Cancel Order (restores stock + creates mock refund)
    cancel = client.post(
        f"/api/orders/{order_id}/cancel",
        headers=aarav_headers,
        json={"reason": "Milestone 2 live test cleanup"},
    )
    _assert(cancel.status_code == 200, f"Cancel failed: {cancel.text}")
    _assert(cancel.json()["order"]["status"] == "cancelled", "Order was not marked cancelled")
    _assert(cancel.json()["refund"]["is_mock"] is True, "Refund missing mock flag")
    print(f"  [PASS] POST /api/orders/{{id}}/cancel -> Cancelled & mock refund {cancel.json()['refund']['refund_ref']} created")

    # 7. Payments, Refunds & Demo Scenarios
    payments = client.get("/api/payments", headers=aarav_headers).json()
    refunds = client.get("/api/refunds", headers=aarav_headers).json()
    scenarios = client.get("/api/demo/scenarios").json()
    _assert(payments["count"] >= 1, "No payments found")
    _assert(refunds["count"] >= 1, "No refunds found")
    _assert(len(scenarios["scenarios"]) == 5, "Expected 5 demo scenarios")
    print(f"  [PASS] GET /api/payments ({payments['count']}), /api/refunds ({refunds['count']}), /api/demo/scenarios (5)")

    print("\n[SUCCESS] Milestone 2 live backend + Supabase APIs verified!")
    return 0


if __name__ == "__main__":
    sys.exit(main())

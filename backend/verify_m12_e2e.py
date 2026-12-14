"""Milestone 12 read-only live End-to-End smoke check against running FastAPI + Supabase."""

import sys
import httpx

BASE_URL = "http://127.0.0.1:8000"


def _assert(cond: bool, msg: str) -> None:
    if not cond:
        print(f"[FAIL] {msg}")
        sys.exit(1)


def main() -> int:
    print("=== Zendora Milestone 12 — Live System Smoke Check ===")
    try:
        client = httpx.Client(base_url=BASE_URL, timeout=20.0)
    except Exception as exc:
        print(f"[FAIL] Client setup error: {exc}")
        return 1

    try:
        root = client.get("/")
        _assert(root.status_code == 200, f"GET / failed: {root.status_code}")
        _assert(root.json().get("platform") == "Zendora", "Unexpected root payload")

        health = client.get("/health")
        _assert(health.status_code == 200 and health.json().get("status") == "ok", "Health check failed")

        db_health = client.get("/health/db")
        _assert(db_health.status_code == 200, f"GET /health/db failed: {db_health.text}")
        print("  [PASS] Root, /health, and /health/db verified live")
    except httpx.ConnectError:
        print(f"[FAIL] Cannot reach {BASE_URL}. Start uvicorn first.")
        return 1

    products = client.get("/api/products")
    _assert(products.status_code == 200 and len(products.json().get("products", [])) >= 10, "Catalog check failed")
    print("  [PASS] Product catalog verified (>= 10 items)")

    cust_login = client.post(
        "/api/auth/customer/login",
        json={"email": "aarav@zendora.demo", "password": "demo1234"},
    )
    _assert(cust_login.status_code == 200, "Customer login failed")
    cust_h = {"Authorization": f"Bearer {cust_login.json()['access_token']}"}
    _assert(client.get("/api/orders", headers=cust_h).status_code == 200, "Customer orders read failed")
    _assert(client.get("/api/helpdesk/tickets", headers=cust_h).status_code == 200, "Customer tickets read failed")
    print("  [PASS] Customer auth, orders, and Helpdesk verified")

    admin_login = client.post(
        "/api/auth/admin/login",
        json={"email": "admin@zendora.demo", "password": "admin1234"},
    )
    _assert(admin_login.status_code == 200, "Admin login failed")
    admin_h = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

    t_cnt = client.get("/api/admin/tickets", headers=admin_h).json()["count"]
    a_cnt = client.get("/api/admin/approvals", headers=admin_h).json()["count"]
    c_cnt = client.get("/api/admin/clusters", headers=admin_h).json()["count"]
    i_cnt = client.get("/api/admin/incidents", headers=admin_h).json()["count"]
    r_cnt = client.get("/api/admin/refunds", headers=admin_h).json()["count"]
    print(
        f"  [PASS] Admin console APIs verified live "
        f"(tickets={t_cnt}, approvals={a_cnt}, clusters={c_cnt}, incidents={i_cnt}, refunds={r_cnt})"
    )

    print("\n[SUCCESS] Zendora Milestone 12 end-to-end system check passed!")
    return 0


if __name__ == "__main__":
    sys.exit(main())

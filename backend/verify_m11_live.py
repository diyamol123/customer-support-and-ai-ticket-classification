"""Live Milestone 11 security, cross-customer isolation & boundary verification script."""

import json
import sys
import httpx

BASE_URL = "http://127.0.0.1:8000"


def _assert(cond: bool, msg: str) -> None:
    if not cond:
        print(f"[FAIL] {msg}")
        sys.exit(1)


def _login(client: httpx.Client, email: str, password: str, *, admin: bool = False) -> dict[str, str]:
    ep = "/api/auth/admin/login" if admin else "/api/auth/customer/login"
    resp = client.post(ep, json={"email": email, "password": password})
    _assert(resp.status_code == 200, f"Login failed for {email}: {resp.text}")
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def main() -> int:
    print("=== Zendora Milestone 11 — Live Security, Privacy & Boundary Verification ===")
    try:
        client = httpx.Client(base_url=BASE_URL, timeout=30.0)
        _assert(client.get("/health").status_code == 200, "Backend /health unreachable")
    except httpx.ConnectError:
        print(f"[FAIL] Cannot reach {BASE_URL}. Start uvicorn first.")
        return 1

    # 1. Invalid / missing token rejection
    _assert(client.get("/api/admin/tickets").status_code == 401, "Missing token must fail 401")
    _assert(
        client.get("/api/orders", headers={"Authorization": "Bearer invalid.jwt.here"}).status_code == 401,
        "Tampered token must fail 401",
    )
    print("  [PASS] Unauthenticated and tampered bearer tokens rejected (401)")

    aarav_h = _login(client, "aarav@zendora.demo", "demo1234")
    diya_h = _login(client, "diya@zendora.demo", "demo1234")
    admin_h = _login(client, "admin@zendora.demo", "admin1234", admin=True)

    # 2. Strict Customer <-> Admin route separation
    for method, ep in (
        ("GET", "/api/admin/tickets"),
        ("GET", "/api/admin/approvals"),
        ("GET", "/api/admin/clusters"),
        ("GET", "/api/admin/incidents"),
        ("GET", "/api/admin/refunds"),
    ):
        _assert(client.request(method, ep, headers=aarav_h).status_code == 403, f"Customer allowed on {ep}")

    _assert(client.get("/api/orders", headers=admin_h).status_code == 403, "Admin allowed on customer /api/orders")
    print("  [PASS] Strict customer vs admin route isolation enforced (403)")

    # 3. Cross-customer order/ticket access blocked (Diya order 60000000-0000-4000-8000-000000000002 vs Aarav)
    _assert(
        client.get("/api/orders/60000000-0000-4000-8000-000000000002", headers=aarav_h).status_code == 403,
        "Aarav was able to view Diya's order!",
    )
    print("  [PASS] Cross-customer order isolation blocked (403)")

    # 4. Customer ticket history leakage check
    tickets = client.get("/api/helpdesk/tickets", headers=diya_h).json().get("tickets", [])
    raw_dump = json.dumps(tickets).lower()
    for hidden_field in (
        "cluster_id",
        "incident_id",
        "embedding",
        "ai_summary",
        "frustration_score",
        "understand_agent",
        "investigation_agent",
        "validation_agent",
    ):
        _assert(hidden_field not in raw_dump, f"Customer ticket payload leaked '{hidden_field}'")
    print("  [PASS] Zero internal AI/cluster/incident fields leaked to customer endpoints")

    # 5. Whitespace input validation check
    _assert(
        client.post(
            "/api/helpdesk/tickets",
            headers=aarav_h,
            json={"channel": "chat", "subject": "   ", "message": "     "},
        ).status_code == 422,
        "Whitespace-only ticket should return 422",
    )
    print("  [PASS] Empty/whitespace complaint input rejected cleanly (422)")

    print("\n[SUCCESS] Milestone 11 Security, Privacy & Edge-Case Hardening verified live!")
    return 0


if __name__ == "__main__":
    sys.exit(main())

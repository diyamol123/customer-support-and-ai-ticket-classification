"""Live Milestone 5 verification script against running FastAPI + Supabase."""

import sys
import httpx

BASE_URL = "http://127.0.0.1:8000"


def _assert(cond: bool, msg: str) -> None:
    if not cond:
        print(f"[FAIL] {msg}")
        sys.exit(1)


def main() -> int:
    print("=== Zendora Milestone 5 — Live Orchestrator & Event Trace Verification ===")
    try:
        client = httpx.Client(base_url=BASE_URL, timeout=30.0)
        _assert(client.get("/health").status_code == 200, "Backend /health unreachable")
    except httpx.ConnectError:
        print(f"[FAIL] Cannot reach {BASE_URL}. Start uvicorn first.")
        return 1

    cust_tok = client.post(
        "/api/auth/customer/login",
        json={"email": "aarav@zendora.demo", "password": "demo1234"},
    ).json()["access_token"]
    admin_tok = client.post(
        "/api/auth/admin/login",
        json={"email": "admin@zendora.demo", "password": "admin1234"},
    ).json()["access_token"]
    cust_h = {"Authorization": f"Bearer {cust_tok}"}
    admin_h = {"Authorization": f"Bearer {admin_tok}"}

    # 1. Submit ticket -> Orchestrator runs automatically
    res = client.post(
        "/api/helpdesk/tickets",
        headers=cust_h,
        json={
            "channel": "chat",
            "subject": "Milestone 5 orchestration check",
            "message": "I paid ₹450 but my order isn't showing up.",
            "order_reference": "ZND-PAY-B101",
        },
    )
    _assert(res.status_code == 201, f"Ticket creation failed: {res.text}")
    ticket = res.json()["ticket"]
    print(f"  [PASS] Ticket {ticket['ticket_number']} -> status={ticket['status']}, safe_status='{ticket['customer_safe_status']}'")

    # 2. Verify customer cannot view internal admin event timeline
    blocked = client.get(f"/api/admin/tickets/{ticket['id']}/events", headers=cust_h)
    _assert(blocked.status_code == 403, f"Expected 403 for customer, got {blocked.status_code}")
    print("  [PASS] Customer blocked (403) from /api/admin/tickets/{id}/events")

    # 3. Verify admin inspects real persisted events from all 6 agents
    events_res = client.get(f"/api/admin/tickets/{ticket['id']}/events", headers=admin_h)
    _assert(events_res.status_code == 200, f"Admin events failed: {events_res.text}")
    events = events_res.json()["events"]
    agents_seen = [e["agent_name"] for e in events]
    for required in (
        "orchestrator",
        "understand_agent",
        "classification_agent",
        "retrieve_agent",
        "investigation_agent",
        "resolution_agent",
        "validation_agent",
    ):
        _assert(required in agents_seen, f"Missing event for {required}")
    print(f"  [PASS] Admin trace recorded {len(events)} real events across Orchestrator + 6 agents")

    # 4. Duplicate run prevention check
    dup = client.post(f"/api/admin/tickets/{ticket['id']}/orchestrate", headers=admin_h)
    _assert(dup.status_code == 200 and dup.json()["status"] == "skipped_duplicate", f"Duplicate guard failed: {dup.text}")
    print("  [PASS] Duplicate orchestration safely prevented (skipped_duplicate)")

    print("\n[SUCCESS] Milestone 5 Orchestrator, workflow & Supabase logging verified!")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Live Milestone 6 verification script against running FastAPI + Supabase."""

import sys
import httpx

BASE_URL = "http://127.0.0.1:8000"


def _assert(cond: bool, msg: str) -> None:
    if not cond:
        print(f"[FAIL] {msg}")
        sys.exit(1)


def main() -> int:
    print("=== Zendora Milestone 6 — Live 6 Functional AI Agents Verification ===")
    try:
        client = httpx.Client(base_url=BASE_URL, timeout=30.0)
        _assert(client.get("/health").status_code == 200, "Backend /health unreachable")
    except httpx.ConnectError:
        print(f"[FAIL] Cannot reach {BASE_URL}. Start uvicorn first.")
        return 1

    aarav_tok = client.post(
        "/api/auth/customer/login",
        json={"email": "aarav@zendora.demo", "password": "demo1234"},
    ).json()["access_token"]
    admin_tok = client.post(
        "/api/auth/admin/login",
        json={"email": "admin@zendora.demo", "password": "admin1234"},
    ).json()["access_token"]
    aarav_h = {"Authorization": f"Bearer {aarav_tok}"}
    admin_h = {"Authorization": f"Bearer {admin_tok}"}

    # Submit Demo 1 complaint WITHOUT manually selecting payment_id -> Investigation Agent finds ZND-PAY-B101!
    tkt_450 = client.post(
        "/api/helpdesk/tickets",
        headers=aarav_h,
        json={
            "channel": "chat",
            "subject": "Paid ₹450 for headphones, order missing",
            "message": "I paid ₹450 but my order isn't showing. I tried twice.",
        },
    ).json()["ticket"]
    events_450 = client.get(f"/api/admin/tickets/{tkt_450['id']}/events", headers=admin_h).json()["events"]
    by_agent = {e["agent_name"]: e for e in events_450}

    _assert(by_agent["understand_agent"]["evidence"]["extracted_amount"] == 450.0, "Understand Agent missed 450")
    _assert(by_agent["classification_agent"]["evidence"]["category"] == "order_creation", "Classification mismatch")
    _assert("POL-REF-01" in by_agent["retrieve_agent"]["retrieved_record_refs"], "Retrieve Agent missed POL-REF-01")
    _assert("ZND-PAY-B101" in by_agent["investigation_agent"]["retrieved_record_refs"], "Investigation Agent missed ZND-PAY-B101")
    _assert(by_agent["resolution_agent"]["decision"] == "auto_refund_eligible", "Resolution Agent should plan auto_refund_eligible")
    _assert(by_agent["validation_agent"]["validation_outcome"] == "PENDING", "Validation Agent should report PENDING")
    print(f"  [PASS] Demo 1 (INR 450) -> 6 agents investigated ZND-PAY-B101 & planned auto_refund_eligible")

    # Submit Demo 3 complaint (INR 750) -> Resolution Agent blocks auto-refund under POL-REF-02
    tkt_750 = client.post(
        "/api/helpdesk/tickets",
        headers=aarav_h,
        json={
            "channel": "chat",
            "subject": "Paid ₹750 for SmartWatch",
            "message": "₹750 was deducted but no order appeared.",
        },
    ).json()["ticket"]
    events_750 = client.get(f"/api/admin/tickets/{tkt_750['id']}/events", headers=admin_h).json()["events"]
    res_750 = next(e for e in events_750 if e["agent_name"] == "resolution_agent")
    _assert(res_750["decision"] == "requires_human_approval", f"Expected requires_human_approval, got {res_750['decision']}")
    print("  [PASS] Demo 3 (INR 750) -> Auto-refund blocked under POL-REF-02 (requires_human_approval)")

    print("\n[SUCCESS] Milestone 6 Six Functional AI Agents verified live against Supabase!")
    return 0


if __name__ == "__main__":
    sys.exit(main())

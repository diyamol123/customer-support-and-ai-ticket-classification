"""Live Milestone 4 verification script against running FastAPI + Supabase."""

import sys
import httpx

BASE_URL = "http://127.0.0.1:8000"


def _assert(cond: bool, msg: str) -> None:
    if not cond:
        print(f"[FAIL] {msg}")
        sys.exit(1)


def main() -> int:
    print("=== Zendora Milestone 4 — Live Helpdesk Verification ===")
    try:
        client = httpx.Client(base_url=BASE_URL, timeout=30.0)
        _assert(client.get("/health").status_code == 200, "Backend /health not reachable")
    except httpx.ConnectError:
        print(f"[FAIL] Cannot reach {BASE_URL}. Start uvicorn first.")
        return 1

    # 1. Authenticate Aarav & Diya
    aarav_tok = client.post(
        "/api/auth/customer/login",
        json={"email": "aarav@zendora.demo", "password": "demo1234"},
    ).json()["access_token"]
    diya_tok = client.post(
        "/api/auth/customer/login",
        json={"email": "diya@zendora.demo", "password": "demo1234"},
    ).json()["access_token"]
    aarav_h = {"Authorization": f"Bearer {aarav_tok}"}
    diya_h = {"Authorization": f"Bearer {diya_tok}"}

    # 2. Fetch Helpdesk Context
    ctx = client.get("/api/helpdesk/context", headers=aarav_h)
    _assert(ctx.status_code == 200, f"Context failed: {ctx.text}")
    print(f"  [PASS] GET /api/helpdesk/context -> {len(ctx.json()['payments'])} payments loaded")

    # 3. Create Chat Ticket referencing ZND-PAY-B101
    chat = client.post(
        "/api/helpdesk/tickets",
        headers=aarav_h,
        json={
            "channel": "chat",
            "subject": "Paid INR 450 but order not created",
            "message": "I paid ₹450 via UPI for headphones, money deducted but order missing.",
            "order_reference": "ZND-PAY-B101",
        },
    )
    _assert(chat.status_code == 201, f"Chat ticket failed: {chat.text}")
    chat_tkt = chat.json()["ticket"]
    _assert(chat_tkt["ticket_number"].startswith("ZND-TKT-"), "Missing ticket_number")
    print(f"  [PASS] POST /api/helpdesk/tickets -> {chat_tkt['ticket_number']} created")

    # 4. Submit Simulated Email through unified pipeline
    email = client.post(
        "/api/helpdesk/email",
        headers=aarav_h,
        json={
            "sender_email": "aarav@zendora.demo",
            "subject": "Order inquiry via email",
            "message": "Following up by email regarding order ZND-ORD-A101.",
            "order_reference": "ZND-ORD-A101",
        },
    )
    _assert(email.status_code == 201, f"Email ticket failed: {email.text}")
    email_tkt = email.json()["ticket"]
    _assert(email_tkt["channel"] == "email_sim", "Unexpected channel")
    print(f"  [PASS] POST /api/helpdesk/email -> {email_tkt['ticket_number']} (email_sim)")

    # 5. Follow-up message + strict privacy check + customer isolation
    follow = client.post(
        f"/api/helpdesk/tickets/{chat_tkt['id']}/messages",
        headers=aarav_h,
        json={"message": "Checking back for an update."},
    )
    _assert(follow.status_code == 201, f"Follow-up failed: {follow.text}")
    safe_keys = set(follow.json()["ticket"].keys())
    for forbidden in ("ai_summary", "frustration_score", "embedding", "cluster_id", "incident_id"):
        _assert(forbidden not in safe_keys, f"Privacy leak: {forbidden} exposed!")

    isolated = client.get(f"/api/helpdesk/tickets/{chat_tkt['id']}", headers=diya_h)
    _assert(isolated.status_code == 403, f"Expected 403 isolation, got {isolated.status_code}")
    print("  [PASS] Customer-safe fields verified & Diya blocked (403) from Aarav's ticket")

    print("\n[SUCCESS] Milestone 4 live Helpdesk APIs + Supabase verified!")
    return 0


if __name__ == "__main__":
    sys.exit(main())

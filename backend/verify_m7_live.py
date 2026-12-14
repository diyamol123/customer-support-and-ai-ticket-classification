"""Live Milestone 7 verification script against running FastAPI + Supabase."""

import sys
import httpx

BASE_URL = "http://127.0.0.1:8000"


def _assert(cond: bool, msg: str) -> None:
    if not cond:
        print(f"[FAIL] {msg}")
        sys.exit(1)


def main() -> int:
    print("=== Zendora Milestone 7 — Live Investigation & Resolution Verification ===")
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

    # 1. Create a fresh Scenario B (INR 450 Headphones) via checkout so seeded records remain intact
    prods = client.get("/api/products", params={"search": "headphones"}).json()["products"]
    headphones = next(p for p in prods if p["sku"] == "ZND-SKU-001")
    client.post(
        "/api/cart/items",
        headers=aarav_h,
        json={"product_id": headphones["id"], "quantity": 1},
    )
    chk_450 = client.post(
        "/api/checkout",
        headers=aarav_h,
        json={"shipping_address": "14 Marine Drive, Kochi", "demo_scenario": "scenario_b"},
    ).json()
    pay_450_ref = chk_450["payments"][0]["payment_ref"]
    pay_450_id = chk_450["payments"][0]["id"]

    tkt_450 = client.post(
        "/api/helpdesk/tickets",
        headers=aarav_h,
        json={
            "channel": "chat",
            "subject": "Paid ₹450 but order missing",
            "message": "I paid ₹450 for headphones, money deducted but order not showing.",
            "payment_id": pay_450_id,
        },
    ).json()["ticket"]
    _assert(tkt_450["status"] == "resolved", f"Expected resolved for < 500, got {tkt_450}")
    _assert("verified" in tkt_450["customer_safe_status"].lower(), "Missing verified message")
    print(f"  [PASS] Auto-Refund (< 500) -> {pay_450_ref} refunded, verified & ticket {tkt_450['ticket_number']} resolved")

    # 2. Create a fresh Scenario B (INR 750 SmartWatch) -> must enter Human Approval Queue
    watches = client.get("/api/products", params={"search": "SmartWatch"}).json()["products"]
    watch = next(p for p in watches if p["sku"] == "ZND-SKU-003")
    client.post(
        "/api/cart/items",
        headers=aarav_h,
        json={"product_id": watch["id"], "quantity": 1},
    )
    chk_750 = client.post(
        "/api/checkout",
        headers=aarav_h,
        json={"shipping_address": "14 Marine Drive, Kochi", "demo_scenario": "scenario_b"},
    ).json()
    pay_750_id = chk_750["payments"][0]["id"]

    tkt_750 = client.post(
        "/api/helpdesk/tickets",
        headers=aarav_h,
        json={
            "channel": "chat",
            "subject": "Paid ₹750 for SmartWatch, order missing",
            "message": "Money deducted ₹750 and order failed.",
            "payment_id": pay_750_id,
        },
    ).json()["ticket"]
    _assert(tkt_750["status"] == "pending_approval", f"Expected pending_approval for 750, got {tkt_750}")

    # Customer must be blocked from Admin approvals
    _assert(client.get("/api/admin/approvals", headers=aarav_h).status_code == 403, "Customer accessed admin approvals!")

    approvals = client.get("/api/admin/approvals", params={"status": "pending"}, headers=admin_h).json()["approvals"]
    matching_approval = next((a for a in approvals if a["ticket_id"] == tkt_750["id"]), None)
    _assert(matching_approval is not None, "Approval request not found in Admin queue")
    print(f"  [PASS] High-Value (>= 500) -> {tkt_750['ticket_number']} queued for human approval (no auto-payout)")

    # 3. Admin approves INR 750 -> executes simulated refund -> Validation Agent verifies!
    dec = client.post(
        f"/api/admin/approvals/{matching_approval['id']}/decision",
        headers=admin_h,
        json={"decision": "approved", "admin_notes": "Milestone 7 live verification approval"},
    )
    _assert(dec.status_code == 200, f"Admin approval failed: {dec.text}")
    dec_data = dec.json()
    _assert(dec_data["validation_outcome"] == "VERIFIED", f"Unexpected validation: {dec_data}")
    _assert(dec_data["ticket"]["status"] == "resolved", "Ticket not resolved after approval")
    print(f"  [PASS] Admin Approval -> {dec_data['refund']['refund_ref']} (INR 750) executed & independently VERIFIED")

    print("\n[SUCCESS] Milestone 7 Strict INR 500 Rule, Auto-Refund, Human Approval & Validation verified live!")
    return 0


if __name__ == "__main__":
    sys.exit(main())

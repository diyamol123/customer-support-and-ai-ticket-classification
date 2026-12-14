"""Live Milestone 9 verification script against running FastAPI + Supabase."""

import sys
import httpx

BASE_URL = "http://127.0.0.1:8000"
SMARTWATCH_PRODUCT_ID = "20000000-0000-4000-8000-000000000003"


def _assert(cond: bool, msg: str) -> None:
    if not cond:
        print(f"[FAIL] {msg}")
        sys.exit(1)


def _login(client: httpx.Client, email: str, password: str, *, admin: bool = False) -> dict[str, str]:
    endpoint = "/api/auth/admin/login" if admin else "/api/auth/customer/login"
    resp = client.post(endpoint, json={"email": email, "password": password})
    _assert(resp.status_code == 200, f"Login failed for {email}: {resp.text}")
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _create_scenario_b_payment(client: httpx.Client, headers: dict[str, str]) -> str:
    cart = client.get("/api/cart", headers=headers).json()
    for item in cart.get("items", []):
        client.delete(f"/api/cart/items/{item['id']}", headers=headers)
    add_res = client.post(
        "/api/cart/items",
        headers=headers,
        json={"product_id": SMARTWATCH_PRODUCT_ID, "quantity": 1},
    )
    _assert(add_res.status_code in (200, 201), f"Cart add failed: {add_res.text}")
    chk = client.post(
        "/api/checkout",
        headers=headers,
        json={
            "shipping_address": "MG Road, Kochi 682016",
            "payment_method": "mock_upi",
            "demo_scenario": "scenario_b",
        },
    )
    _assert(chk.status_code == 200, f"Scenario B checkout failed: {chk.text}")
    return chk.json()["payments"][0]["id"]


def main() -> int:
    print("=== Zendora Milestone 9 — Live Semantic Complaint Clustering Verification ===")
    try:
        client = httpx.Client(base_url=BASE_URL, timeout=60.0)
        _assert(client.get("/health").status_code == 200, "Backend /health unreachable")
    except httpx.ConnectError:
        print(f"[FAIL] Cannot reach {BASE_URL}. Start uvicorn first.")
        return 1

    admin_h = _login(client, "admin@zendora.demo", "admin1234", admin=True)
    aarav_h = _login(client, "aarav@zendora.demo", "demo1234")

    # 1. Customer blocked (403) from all semantic cluster admin routes
    _assert(client.get("/api/admin/clusters", headers=aarav_h).status_code == 403, "Customer must get 403 on GET /api/admin/clusters")
    _assert(client.post("/api/admin/clusters/run", headers=aarav_h).status_code == 403, "Customer must get 403 on POST /api/admin/clusters/run")
    print("  [PASS] Customer blocked (403) from admin clustering endpoints")

    # 2. Cluster any pre-existing unclustered tickets cleanly first
    pre_run = client.post("/api/admin/clusters/run", headers=admin_h)
    _assert(pre_run.status_code == 200, f"Pre-run clustering failed: {pre_run.text}")

    # 3. Have 3 distinct customers hit Scenario B and submit semantic paraphrases
    test_cases = [
        (
            "sneha@zendora.demo",
            "Paid via UPI, order missing",
            "I paid via UPI at checkout and money was deducted, yet no order appeared in my orders list.",
        ),
        (
            "karthik@zendora.demo",
            "Amount debited without creating order",
            "My checkout payment succeeded and amount was debited, however the order was never created.",
        ),
        (
            "meera@zendora.demo",
            "Money charged on checkout, order not showing",
            "Money was taken from my account after checkout completed without creating an order.",
        ),
    ]
    created_ticket_ids: list[str] = []
    for email, subject, message in test_cases:
        cust_h = _login(client, email, "demo1234")
        pay_id = _create_scenario_b_payment(client, cust_h)
        tkt_res = client.post(
            "/api/helpdesk/tickets",
            headers=cust_h,
            json={
                "channel": "chat",
                "subject": subject,
                "message": message,
                "payment_id": pay_id,
            },
        )
        _assert(tkt_res.status_code == 201, f"Ticket submission failed for {email}: {tkt_res.text}")
        ticket = tkt_res.json()["ticket"]
        _assert("cluster_id" not in ticket and "embedding" not in ticket, "Customer response leaked internal cluster/embedding field")
        created_ticket_ids.append(ticket["id"])

    # 4. Also submit an unrelated delivery-delay ticket (Scenario D) to confirm cluster separation
    diya_h = _login(client, "diya@zendora.demo", "demo1234")
    del_tkt = client.post(
        "/api/helpdesk/tickets",
        headers=diya_h,
        json={
            "channel": "chat",
            "subject": "Delivery delayed beyond ETA",
            "message": "My parcel shipment is stuck in transit at Kochi hub.",
            "order_id": "60000000-0000-4000-8000-000000000003",
        },
    ).json()["ticket"]

    # 5. Verify via Admin Cluster APIs that all 3 paraphrases share one verified root-cause cluster
    clusters = client.get("/api/admin/clusters", headers=admin_h).json()["clusters"]
    _assert(len(clusters) >= 2, f"Expected >= 2 separate clusters, got {len(clusters)}")

    missing_order_cluster = None
    delivery_cluster_id = None
    for clu in clusters:
        detail = client.get(f"/api/admin/clusters/{clu['id']}", headers=admin_h).json()
        member_ids = {m["id"] for m in detail["member_tickets"]}
        if set(created_ticket_ids).issubset(member_ids):
            missing_order_cluster = detail
        if del_tkt["id"] in member_ids:
            delivery_cluster_id = clu["id"]

    _assert(
        missing_order_cluster is not None,
        "The 3 semantic paraphrase complaints did not group into the same cluster",
    )
    _assert(
        delivery_cluster_id is not None and delivery_cluster_id != missing_order_cluster["cluster"]["id"],
        "Delivery-delay complaint should be in a separate cluster from payment-without-order",
    )
    c_obj = missing_order_cluster["cluster"]
    _assert(c_obj["complaint_count"] >= 3, f"Expected cluster size >= 3, got {c_obj['complaint_count']}")
    _assert(
        c_obj["investigation_status"] == "root_cause_verified",
        f"Expected root_cause_verified, got {c_obj['investigation_status']}",
    )
    _assert(
        missing_order_cluster["linked_incident"] is not None
        and missing_order_cluster["linked_incident"]["detection_source"] == "cluster_trigger",
        "Expected linked cluster_trigger incident on verified cluster",
    )
    print(
        f"  [PASS] Cluster {c_obj['cluster_code']} grouped {c_obj['complaint_count']} paraphrases -> "
        f"root_cause_verified ({missing_order_cluster['linked_incident']['incident_code']})"
    )
    print(f"  [PASS] Delivery delay complaint placed in separate cluster ({delivery_cluster_id})")

    # 6. Verify repeat /api/admin/clusters/run is idempotent
    rerun = client.post("/api/admin/clusters/run", headers=admin_h).json()
    _assert(rerun["processed_ticket_count"] == 0, f"Expected 0 unprocessed tickets on rerun, got {rerun['processed_ticket_count']}")
    print("  [PASS] Idempotent cluster scan processed 0 duplicate tickets")

    print("\n[SUCCESS] Milestone 9 Semantic Complaint Clustering verified live against Supabase!")
    return 0


if __name__ == "__main__":
    sys.exit(main())

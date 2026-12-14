"""Live Milestone 8 verification script against running FastAPI + Supabase."""

import sys
import httpx

BASE_URL = "http://127.0.0.1:8000"
EXPECTED_SILENT_PAYMENT_REFS = {
    "ZND-PAY-SIL-01",
    "ZND-PAY-SIL-02",
    "ZND-PAY-SIL-03",
    "ZND-PAY-SIL-04",
}


def _assert(cond: bool, msg: str) -> None:
    if not cond:
        print(f"[FAIL] {msg}")
        sys.exit(1)


def main() -> int:
    print("=== Zendora Milestone 8 — Live Silent Issue Detection Verification ===")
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

    # 1. Verify customers are blocked (403) from all silent incident admin endpoints
    _assert(
        client.post("/api/admin/incidents/scan", headers=aarav_h).status_code == 403,
        "Customer must be blocked from POST /api/admin/incidents/scan",
    )
    _assert(
        client.get("/api/admin/incidents", headers=aarav_h).status_code == 403,
        "Customer must be blocked from GET /api/admin/incidents",
    )
    print("  [PASS] Customer blocked (403) from silent incident admin endpoints")

    # 2. Trigger Silent Issue Detection scan
    scan_resp = client.post("/api/admin/incidents/scan", headers=admin_h)
    _assert(scan_resp.status_code == 200, f"Scan failed: {scan_resp.text}")
    scan_data = scan_resp.json()
    _assert("thresholds" in scan_data, "Missing thresholds in scan response")

    # 3. Verify Demo 2 incident appears with confirmed evidence across 4 payments & 4 customers
    list_resp = client.get("/api/admin/incidents", headers=admin_h)
    _assert(list_resp.status_code == 200, f"GET /api/admin/incidents failed: {list_resp.text}")
    incidents = list_resp.json().get("incidents", [])
    _assert(len(incidents) >= 1, "Expected at least 1 detected silent incident")

    target_incident = None
    target_detail = None
    for inc in incidents:
        detail_resp = client.get(f"/api/admin/incidents/{inc['id']}", headers=admin_h)
        _assert(detail_resp.status_code == 200, f"Detail fetch failed for {inc['id']}")
        detail = detail_resp.json()
        refs = {p.get("payment_ref") for p in detail.get("affected_payments", [])}
        if EXPECTED_SILENT_PAYMENT_REFS.issubset(refs):
            target_incident = inc
            target_detail = detail
            break

    _assert(
        target_incident is not None and target_detail is not None,
        "Demo 2 silent incident covering ZND-PAY-SIL-01..04 was not found",
    )
    _assert(
        target_incident["affected_transaction_count"] >= 4,
        f"Expected >= 4 transactions, got {target_incident['affected_transaction_count']}",
    )
    _assert(
        target_incident["affected_customer_count"] >= 4,
        f"Expected >= 4 customers, got {target_incident['affected_customer_count']}",
    )
    _assert(
        len(target_detail.get("ai_events", [])) >= 1,
        "Expected AI activity trace events linked to silent incident",
    )
    print(
        f"  [PASS] Incident {target_incident['incident_code']} verified: "
        f"{target_incident['affected_transaction_count']} payments across "
        f"{target_incident['affected_customer_count']} customers (0 complaints needed)"
    )

    # 4. Re-run scan to verify idempotency (zero duplicate incidents created)
    rescan_resp = client.post("/api/admin/incidents/scan", headers=admin_h)
    _assert(rescan_resp.status_code == 200, f"Rescan failed: {rescan_resp.text}")
    _assert(
        rescan_resp.json()["incident_count"] == 0,
        f"Expected 0 duplicate incidents on rescan, got {rescan_resp.json()['incident_count']}",
    )
    print("  [PASS] Repeat scan safely created 0 duplicate incidents (idempotent)")

    # 5. Verify status update lifecycle and restore original status
    orig_status = target_incident.get("status", "open")
    ack_resp = client.patch(
        f"/api/admin/incidents/{target_incident['id']}/status",
        headers=admin_h,
        json={"status": "acknowledged", "notes": "Verified by live Milestone 8 check"},
    )
    _assert(ack_resp.status_code == 200, f"Status patch failed: {ack_resp.text}")
    _assert(ack_resp.json()["incident"]["status"] == "acknowledged", "Status did not update")
    client.patch(
        f"/api/admin/incidents/{target_incident['id']}/status",
        headers=admin_h,
        json={"status": orig_status, "notes": "Restored after verification"},
    )
    print("  [PASS] Admin incident status lifecycle update verified")

    print("\n[SUCCESS] Milestone 8 Silent Issue Detection verified live against Supabase!")
    return 0


if __name__ == "__main__":
    sys.exit(main())

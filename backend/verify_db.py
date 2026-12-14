"""Milestone 1 verification script: tests Supabase connection and seed data."""

import sys

from app.core.config import get_settings
from app.db.supabase_client import (
    SupabaseClient,
    SupabaseConfigError,
    SupabaseQueryError,
)


EXPECTED_MINIMUMS = {
    "system_config": 3,
    "categories": 5,
    "products": 10,
    "customers": 7,
    "admin_users": 2,
    "policies": 6,
    "orders": 4,
    "payments": 11,
    "deliveries": 4,
    "refunds": 1,
    "system_events": 6,
}


def main() -> int:
    print("=== Zendora Milestone 1 — Supabase Verification ===")
    settings = get_settings()

    try:
        db = SupabaseClient(settings)
    except SupabaseConfigError as exc:
        print(f"[FAIL] Configuration error: {exc}")
        return 1

    print(f"Connecting to Supabase: {settings.supabase_url}")

    try:
        counts = db.verify_foundation()
    except SupabaseQueryError as exc:
        print(f"[FAIL] Database query error: {exc}")
        print("Hint: Run database/01_schema.sql and database/02_seed.sql in Supabase SQL Editor.")
        return 1

    all_ok = True
    for table, minimum in EXPECTED_MINIMUMS.items():
        actual = counts.get(table, 0)
        ok = actual >= minimum
        status_label = "PASS" if ok else "FAIL"
        print(f"  [{status_label}] {table:<16} -> {actual} rows (expected >= {minimum})")
        if not ok:
            all_ok = False

    # Verify deterministic demo scenario records
    headphones = db.select("products", columns="sku,name,price", filters={"sku": "eq.ZND-SKU-001"})
    silent_failures = db.select(
        "system_events",
        columns="id,checkout_ref,processed_for_incident",
        filters={"event_type": "eq.order_creation_failed", "processed_for_incident": "eq.false"},
    )
    high_value_payment = db.select(
        "payments",
        columns="payment_ref,amount,order_id,status",
        filters={"payment_ref": "eq.ZND-PAY-H101"},
    )

    print("\nDemo Scenario Seed Checks:")
    print(f"  Demo 1 Product (ZND-SKU-001, INR 450): {headphones}")
    print(f"  Demo 2 Silent Failures (expected 4): {len(silent_failures)} unprocessed events")
    print(f"  Demo 3 High-Value Payment (INR 750, order missing): {high_value_payment}")

    if not all_ok or not headphones or len(silent_failures) < 4 or not high_value_payment:
        print("\n[FAIL] Some expected seed records are missing. Re-run database/02_seed.sql.")
        return 1

    print("\n[SUCCESS] Milestone 1 Supabase connection and seed data verified!")
    return 0


if __name__ == "__main__":
    sys.exit(main())

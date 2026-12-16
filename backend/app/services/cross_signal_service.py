"""Cross-Signal Incident Intelligence 2.0 (Innovation 3).

Connects operational signals across tickets, failed payments, succeeded payments
without orders, delivery delays, refund problems, checkout events, and system_events,
explicitly distinguishing a Confirmed Technical Cause from a Suspected Correlation.
"""

from datetime import datetime, timezone
import secrets
from typing import Any

from app.db.supabase_client import SupabaseClient
from app.orchestrator.event_logger import build_ai_event_payload, flush_ai_events


def _safe_select(
    db: SupabaseClient,
    table: str,
    *,
    columns: str = "*",
    filters: dict[str, str] | None = None,
    order: str | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    try:
        return db.select(table, columns=columns, filters=filters, order=order, limit=limit)
    except Exception:
        return []


def _timestamp_bounds(timestamps: list[str | None]) -> tuple[str | None, str | None]:
    clean = sorted(str(ts) for ts in timestamps if ts)
    if not clean:
        return None, None
    return clean[0], clean[-1]


def _severity_from_counts(customer_count: int, has_system_error: bool, is_confirmed: bool) -> str:
    if is_confirmed and (customer_count >= 4 or (customer_count >= 2 and has_system_error)):
        return "critical" if customer_count >= 4 else "high"
    if customer_count >= 2 or has_system_error:
        return "high" if is_confirmed else "warning"
    return "warning" if is_confirmed else "info"


def _enrich_correlation(
    corr: dict[str, Any],
    *,
    incident_category: str,
    confirmed_facts: list[str],
    observed_correlations: list[str],
    verified_cause: str | None,
    all_incidents: list[dict[str, Any]],
) -> dict[str, Any]:
    """Attach Module 2 category, confidence, 4-way evidence distinction, and grouped incident IDs."""
    is_confirmed = corr.get("certainty_type") == "confirmed_technical_cause"
    src_cnt = len(corr.get("signal_sources") or [])
    confidence_level = round(
        min(0.97, (0.62 if is_confirmed else 0.38) + 0.08 * src_cnt), 2
    )
    related_ids = [
        inc["id"]
        for inc in all_incidents
        if inc.get("id")
        and inc.get("status") != "dismissed"
        and (
            inc.get("incident_type") == corr.get("signature")
            or inc.get("incident_category") == incident_category
        )
    ]
    return {
        **corr,
        "incident_category": incident_category,
        "confidence_level": confidence_level,
        "confirmed_facts": confirmed_facts,
        "observed_correlations": observed_correlations,
        "suspected_root_causes": [corr["possible_root_cause"]] if not verified_cause else [],
        "verified_root_causes": [verified_cause] if verified_cause else [],
        "related_incident_ids": related_ids,
    }


def analyze_cross_signal_incidents(db: SupabaseClient) -> dict[str, Any]:
    """Correlate operational records across 7 tables into Cross-Signal 2.0 findings."""
    tickets = _safe_select(db, "tickets", order="created_at.desc", limit=200)
    payments = _safe_select(db, "payments", order="created_at.desc", limit=200)
    orders = _safe_select(db, "orders", order="created_at.desc", limit=200)
    deliveries = _safe_select(db, "deliveries", order="updated_at.desc", limit=200)
    refunds = _safe_select(db, "refunds", order="created_at.desc", limit=200)
    sys_events = _safe_select(db, "system_events", order="created_at.desc", limit=250)
    incidents = _safe_select(db, "incidents", order="detected_at.desc", limit=100)
    customers = _safe_select(
        db, "customers", columns="id,full_name,email", limit=200
    )

    cust_by_id = {c["id"]: c for c in customers if c.get("id")}
    ord_by_id = {o["id"]: o for o in orders if o.get("id")}
    pay_by_id = {p["id"]: p for p in payments if p.get("id")}

    correlations: list[dict[str, Any]] = []

    def _customer_profiles(cust_ids: set[str]) -> list[dict[str, str]]:
        profiles: list[dict[str, str]] = []
        for cid in sorted(cust_ids):
            c = cust_by_id.get(cid)
            profiles.append(
                {
                    "id": cid,
                    "full_name": str((c or {}).get("full_name") or f"Customer {cid[:8]}"),
                    "email": str((c or {}).get("email") or ""),
                }
            )
        return profiles

    def _event_breakdown(events_list: list[dict[str, Any]]) -> list[dict[str, Any]]:
        counts: dict[tuple[str, str], int] = {}
        for ev in events_list:
            k = (str(ev.get("event_type") or "unknown"), str(ev.get("severity") or "info"))
            counts[k] = counts.get(k, 0) + 1
        return [
            {"event_type": et, "severity": sev, "count": cnt}
            for (et, sev), cnt in sorted(counts.items(), key=lambda item: item[1], reverse=True)
        ]

    def _find_linked_incident(sig_keys: tuple[str, ...]) -> dict[str, Any] | None:
        return next(
            (
                inc
                for inc in incidents
                if str(inc.get("incident_type") or "") in sig_keys
                and inc.get("status") != "dismissed"
            ),
            None,
        )

    # 1. Shared Checkout Failure: Succeeded Payments Without Orders + Order Creation Events + Tickets
    orphan_payments = [
        p for p in payments if p.get("status") == "succeeded" and not p.get("order_id")
    ]
    orphan_pay_ids = {p["id"] for p in orphan_payments}
    orphan_events = [
        ev
        for ev in sys_events
        if ev.get("event_type") in ("order_creation_failed", "checkout_failed")
        or ev.get("payment_id") in orphan_pay_ids
    ]
    orphan_tickets = [
        t
        for t in tickets
        if t.get("category") == "order_creation"
        or t.get("payment_id") in orphan_pay_ids
    ]
    orphan_refunds = [r for r in refunds if r.get("payment_id") in orphan_pay_ids]
    if orphan_payments or orphan_events or len(orphan_tickets) >= 2:
        cust_ids = {
            cid
            for cid in (
                [p.get("customer_id") for p in orphan_payments]
                + [ev.get("customer_id") for ev in orphan_events]
                + [t.get("customer_id") for t in orphan_tickets]
            )
            if isinstance(cid, str) and cid
        }
        has_db_proof = bool(orphan_payments and orphan_events) or len(orphan_payments) >= 2
        certainty = "confirmed_technical_cause" if has_db_proof else "suspected_correlation"
        first_ts, last_ts = _timestamp_bounds(
            [p.get("created_at") for p in orphan_payments]
            + [ev.get("created_at") for ev in orphan_events]
            + [t.get("created_at") for t in orphan_tickets]
        )
        linked_inc = _find_linked_incident(("payment_captured_order_missing", "order_creation_failed"))
        evidence_lines: list[str] = []
        if orphan_payments:
            evidence_lines.append(
                f"{len(orphan_payments)} succeeded payment(s) have order_id=NULL across checkout references."
            )
        if orphan_events:
            evidence_lines.append(
                f"{len(orphan_events)} backend system_events recorded order_creation_failed/checkout_failed."
            )
        if orphan_tickets:
            evidence_lines.append(
                f"{len(orphan_tickets)} customer support ticket(s) match missing-order/payment symptoms."
            )
        if orphan_refunds:
            evidence_lines.append(
                f"{len(orphan_refunds)} refund workflow(s) initiated/pending for these captured payments."
            )

        correlations.append(
            {
                "correlation_id": "cs-order-creation-mismatch",
                "signature": "payment_captured_order_missing",
                "title": "Captured Checkout Payments Missing Order Creation",
                "certainty_type": certainty,
                "certainty_label": (
                    "Confirmed Technical Cause"
                    if certainty == "confirmed_technical_cause"
                    else "Suspected Correlation"
                ),
                "severity": _severity_from_counts(len(cust_ids), bool(orphan_events), has_db_proof),
                "signal_sources": [
                    s
                    for s, present in [
                        ("payments", bool(orphan_payments)),
                        ("system_events", bool(orphan_events)),
                        ("tickets", bool(orphan_tickets)),
                        ("refunds", bool(orphan_refunds)),
                    ]
                    if present
                ],
                "affected_customer_count": len(cust_ids),
                "affected_customers": _customer_profiles(cust_ids),
                "related_transactions": {
                    "payment_refs": [p["payment_ref"] for p in orphan_payments[:12]],
                    "order_numbers": [],
                    "refund_refs": [r["refund_ref"] for r in orphan_refunds[:12]],
                    "ticket_numbers": [t["ticket_number"] for t in orphan_tickets[:12]],
                },
                "common_system_events": _event_breakdown(orphan_events),
                "connecting_evidence": evidence_lines,
                "first_observed_at": first_ts,
                "latest_observed_at": last_ts,
                "possible_root_cause": (
                    "Payment gateway capture webhook succeeded while post-payment order insertion failed or timed out."
                    if has_db_proof
                    else "Multiple customer tickets suggest missing orders without full backend failure event coverage yet."
                ),
                "recommended_investigation": (
                    "Verify checkout idempotency pipeline & recover pending orphan orders via Save-Sale or threshold-guarded refunds."
                ),
                "linked_incident_id": linked_inc.get("id") if linked_inc else None,
                "linked_incident_code": linked_inc.get("incident_code") if linked_inc else None,
            }
        )

    # 2. Duplicate Payment Gateway Charges (multiple succeeded payments sharing checkout_ref)
    by_chk: dict[str, list[dict[str, Any]]] = {}
    for p in payments:
        if p.get("status") == "succeeded" and p.get("checkout_ref"):
            by_chk.setdefault(str(p["checkout_ref"]), []).append(p)
    dup_payments = [p for plist in by_chk.values() if len(plist) >= 2 for p in plist]
    dup_pay_ids = {p["id"] for p in dup_payments}
    dup_events = [
        ev
        for ev in sys_events
        if ev.get("event_type") == "duplicate_payment_detected" or ev.get("payment_id") in dup_pay_ids
    ]
    dup_tickets = [
        t
        for t in tickets
        if t.get("category") == "duplicate_payment" or t.get("payment_id") in dup_pay_ids
    ]
    dup_refunds = [r for r in refunds if r.get("payment_id") in dup_pay_ids]
    if dup_payments or dup_events or dup_tickets:
        cust_ids = {
            cid
            for cid in (
                [p.get("customer_id") for p in dup_payments]
                + [ev.get("customer_id") for ev in dup_events]
                + [t.get("customer_id") for t in dup_tickets]
            )
            if isinstance(cid, str) and cid
        }
        has_db_proof = bool(dup_payments)
        certainty = "confirmed_technical_cause" if has_db_proof else "suspected_correlation"
        first_ts, last_ts = _timestamp_bounds(
            [p.get("created_at") for p in dup_payments]
            + [ev.get("created_at") for ev in dup_events]
            + [t.get("created_at") for t in dup_tickets]
        )
        linked_inc = _find_linked_incident(("duplicate_payment_detected", "duplicate_payment_verified"))
        evidence_lines = []
        if dup_payments:
            evidence_lines.append(
                f"{len(dup_payments)} succeeded payment rows share identical checkout_ref keys."
            )
        if dup_events:
            evidence_lines.append(
                f"{len(dup_events)} duplicate_payment_detected system_events logged."
            )
        if dup_tickets:
            evidence_lines.append(
                f"{len(dup_tickets)} customer duplicate-charge ticket(s) correlate on customer/payment records."
            )
        correlations.append(
            {
                "correlation_id": "cs-duplicate-charge",
                "signature": "duplicate_payment_detected",
                "title": "Duplicate Payment Deductions Across Checkouts",
                "certainty_type": certainty,
                "certainty_label": (
                    "Confirmed Technical Cause"
                    if certainty == "confirmed_technical_cause"
                    else "Suspected Correlation"
                ),
                "severity": _severity_from_counts(len(cust_ids), bool(dup_events), has_db_proof),
                "signal_sources": [
                    s
                    for s, present in [
                        ("payments", bool(dup_payments)),
                        ("system_events", bool(dup_events)),
                        ("tickets", bool(dup_tickets)),
                        ("refunds", bool(dup_refunds)),
                    ]
                    if present
                ],
                "affected_customer_count": len(cust_ids),
                "affected_customers": _customer_profiles(cust_ids),
                "related_transactions": {
                    "payment_refs": [p["payment_ref"] for p in dup_payments[:12]],
                    "order_numbers": [
                        ord_by_id[p["order_id"]]["order_number"]
                        for p in dup_payments
                        if p.get("order_id") in ord_by_id
                    ][:12],
                    "refund_refs": [r["refund_ref"] for r in dup_refunds[:12]],
                    "ticket_numbers": [t["ticket_number"] for t in dup_tickets[:12]],
                },
                "common_system_events": _event_breakdown(dup_events),
                "connecting_evidence": evidence_lines,
                "first_observed_at": first_ts,
                "latest_observed_at": last_ts,
                "possible_root_cause": (
                    "Double client retry or payment callback replay charged the same checkout_ref twice."
                    if has_db_proof
                    else "Customer duplicate-payment reports awaiting payment gateway settlement verification."
                ),
                "recommended_investigation": (
                    "Audit client checkout idempotency keys and reconcile duplicate captures for threshold-safe refunding."
                ),
                "linked_incident_id": linked_inc.get("id") if linked_inc else None,
                "linked_incident_code": linked_inc.get("incident_code") if linked_inc else None,
            }
        )

    # 3. Logistics / Delivery Delays
    delayed_deliveries = [
        d for d in deliveries if d.get("status") in ("delayed", "cancelled")
    ]
    delayed_order_ids = {d.get("order_id") for d in delayed_deliveries if d.get("order_id")} | {
        o["id"] for o in orders if o.get("status") == "delayed"
    }
    del_events = [
        ev
        for ev in sys_events
        if ev.get("event_type") == "delivery_delayed" or ev.get("order_id") in delayed_order_ids
    ]
    del_tickets = [
        t
        for t in tickets
        if t.get("category") == "delivery" or t.get("order_id") in delayed_order_ids
    ]
    if delayed_deliveries or del_events or len(del_tickets) >= 2:
        cust_ids = {
            cid
            for cid in (
                [ord_by_id[oid].get("customer_id") for oid in delayed_order_ids if oid in ord_by_id]
                + [ev.get("customer_id") for ev in del_events]
                + [t.get("customer_id") for t in del_tickets]
            )
            if isinstance(cid, str) and cid
        }
        has_db_proof = bool(delayed_deliveries and (del_events or del_tickets))
        certainty = "confirmed_technical_cause" if has_db_proof else "suspected_correlation"
        first_ts, last_ts = _timestamp_bounds(
            [ev.get("created_at") for ev in del_events]
            + [t.get("created_at") for t in del_tickets]
        )
        linked_inc = _find_linked_incident(("delivery_delayed", "logistics_hub_delay"))
        hubs = sorted(
            {str(d.get("current_hub")) for d in delayed_deliveries if d.get("current_hub")}
        )
        evidence_lines = []
        if delayed_deliveries:
            evidence_lines.append(
                f"{len(delayed_deliveries)} shipment record(s) marked delayed/cancelled"
                + (f" at hub(s): {', '.join(hubs)}." if hubs else ".")
            )
        if del_events:
            evidence_lines.append(f"{len(del_events)} delivery_delayed system_events recorded.")
        if del_tickets:
            evidence_lines.append(f"{len(del_tickets)} delivery support ticket(s) linked or reported.")
        correlations.append(
            {
                "correlation_id": "cs-logistics-delay",
                "signature": "delivery_delayed",
                "title": "Zendora Express Carrier / Hub Delivery Delays",
                "certainty_type": certainty,
                "certainty_label": (
                    "Confirmed Technical Cause"
                    if certainty == "confirmed_technical_cause"
                    else "Suspected Correlation"
                ),
                "severity": _severity_from_counts(len(cust_ids), bool(del_events), has_db_proof),
                "signal_sources": [
                    s
                    for s, present in [
                        ("deliveries", bool(delayed_deliveries)),
                        ("orders", bool(delayed_order_ids)),
                        ("system_events", bool(del_events)),
                        ("tickets", bool(del_tickets)),
                    ]
                    if present
                ],
                "affected_customer_count": len(cust_ids),
                "affected_customers": _customer_profiles(cust_ids),
                "related_transactions": {
                    "payment_refs": [],
                    "order_numbers": [
                        ord_by_id[oid]["order_number"]
                        for oid in delayed_order_ids
                        if oid in ord_by_id
                    ][:12],
                    "refund_refs": [],
                    "ticket_numbers": [t["ticket_number"] for t in del_tickets[:12]],
                },
                "common_system_events": _event_breakdown(del_events),
                "connecting_evidence": evidence_lines,
                "first_observed_at": first_ts,
                "latest_observed_at": last_ts,
                "possible_root_cause": (
                    f"Transit bottleneck detected at carrier hub(s): {', '.join(hubs)}."
                    if hubs
                    else "Correlated shipment tracking delays across recent deliveries and customer reports."
                ),
                "recommended_investigation": (
                    "Inspect courier dispatch manifests for delayed tracking IDs and proactively notify customers beyond SLA."
                ),
                "linked_incident_id": linked_inc.get("id") if linked_inc else None,
                "linked_incident_code": linked_inc.get("incident_code") if linked_inc else None,
            }
        )

    # 4. Failed Payment Attempts + Backlog Refunds
    failed_payments = [p for p in payments if p.get("status") == "failed"]
    pending_refunds = [r for r in refunds if r.get("status") in ("pending_approval", "failed")]
    if failed_payments or len(pending_refunds) >= 2:
        failed_pay_ids = {p["id"] for p in failed_payments}
        fail_tickets = [
            t
            for t in tickets
            if t.get("payment_id") in failed_pay_ids or t.get("category") in ("payment", "refund")
        ]
        cust_ids = {
            cid
            for cid in (
                [p.get("customer_id") for p in failed_payments]
                + [r.get("customer_id") for r in pending_refunds]
            )
            if isinstance(cid, str) and cid
        }
        has_db_proof = len(failed_payments) >= 2
        certainty = "confirmed_technical_cause" if has_db_proof else "suspected_correlation"
        first_ts, last_ts = _timestamp_bounds(
            [p.get("created_at") for p in failed_payments]
            + [r.get("created_at") for r in pending_refunds]
        )
        correlations.append(
            {
                "correlation_id": "cs-payment-failures-refunds",
                "signature": "payment_gateway_friction",
                "title": "Failed Checkout Payments & Approval-Gated Refund Queue",
                "certainty_type": certainty,
                "certainty_label": (
                    "Confirmed Technical Cause"
                    if certainty == "confirmed_technical_cause"
                    else "Suspected Correlation"
                ),
                "severity": _severity_from_counts(len(cust_ids), False, has_db_proof),
                "signal_sources": [
                    s
                    for s, present in [
                        ("payments", bool(failed_payments)),
                        ("refunds", bool(pending_refunds)),
                        ("tickets", bool(fail_tickets)),
                    ]
                    if present
                ],
                "affected_customer_count": len(cust_ids),
                "affected_customers": _customer_profiles(cust_ids),
                "related_transactions": {
                    "payment_refs": [
                        p["payment_ref"]
                        for p in failed_payments[:8]
                    ] + [
                        pay_by_id[r["payment_id"]]["payment_ref"]
                        for r in pending_refunds
                        if r.get("payment_id") in pay_by_id
                    ][:6],
                    "order_numbers": [],
                    "refund_refs": [r["refund_ref"] for r in pending_refunds[:10]],
                    "ticket_numbers": [t["ticket_number"] for t in fail_tickets[:10]],
                },
                "common_system_events": [],
                "connecting_evidence": [
                    f"{len(failed_payments)} failed payment transaction(s) and {len(pending_refunds)} pending_approval/failed refund(s) tracked."
                ],
                "first_observed_at": first_ts,
                "latest_observed_at": last_ts,
                "possible_root_cause": (
                    "Payment gateway decline spikes or high-value refund backlog requiring manual review."
                ),
                "recommended_investigation": (
                    "Review failed payment failure_reasons and clear pending high-value refund queue."
                ),
                "linked_incident_id": None,
                "linked_incident_code": None,
            }
        )

    confirmed_cnt = sum(1 for c in correlations if c["certainty_type"] == "confirmed_technical_cause")
    suspected_cnt = sum(1 for c in correlations if c["certainty_type"] == "suspected_correlation")

    # Apply uniform Module 2 enrichment across every correlation finding
    cat_map = {
        "payment_captured_order_missing": "checkout_order_pipeline",
        "duplicate_payment_detected": "payment_gateway",
        "delivery_delayed": "logistics_delivery",
        "payment_gateway_friction": "refund_payment_ops",
    }
    enriched: list[dict[str, Any]] = []
    for c in correlations:
        ev_lines = list(c.get("connecting_evidence") or [])
        facts = [line for line in ev_lines if "ticket" not in line.lower()]
        corrs = [line for line in ev_lines if "ticket" in line.lower()]
        linked = next((inc for inc in incidents if inc.get("id") == c.get("linked_incident_id")), None)
        verified_cause = (
            str(linked.get("verified_cause"))
            if linked and linked.get("investigation_status") in ("confirmed", "resolved") and linked.get("verified_cause")
            else None
        )
        enriched.append(
            _enrich_correlation(
                c,
                incident_category=cat_map.get(c["signature"], "operational_incident"),
                confirmed_facts=facts,
                observed_correlations=corrs or ev_lines,
                verified_cause=verified_cause,
                all_incidents=incidents,
            )
        )

    return {
        "correlations": enriched,
        "summary": {
            "total_correlations": len(enriched),
            "confirmed_technical_causes": confirmed_cnt,
            "suspected_correlations": suspected_cnt,
            "signals_evaluated": {
                "tickets": len(tickets),
                "payments": len(payments),
                "orders": len(orders),
                "deliveries": len(deliveries),
                "refunds": len(refunds),
                "system_events": len(sys_events),
                "incidents": len(incidents),
            },
        },
    }


def promote_cross_signal_to_incident(
    db: SupabaseClient, *, signature: str, admin_email: str
) -> dict[str, Any]:
    """Promote a Cross-Signal 2.0 finding into the persistent incidents table safely."""
    report = analyze_cross_signal_incidents(db)
    match = next(
        (c for c in report["correlations"] if c["signature"] == signature or c["correlation_id"] == signature),
        None,
    )
    if not match:
        raise ValueError(f"Cross-signal correlation '{signature}' not found.")

    if match.get("linked_incident_id"):
        existing = db.select_one("incidents", filters={"id": f"eq.{match['linked_incident_id']}"})
        if existing:
            return {"created_new": False, "incident": existing, "correlation": match}

    stamp = datetime.now(timezone.utc).strftime("%y%m%d%H%M%S")
    inc_code = f"ZND-INC-{stamp}-{secrets.token_hex(2).upper()}"
    tx_count = (
        len(match["related_transactions"].get("payment_refs") or [])
        + len(match["related_transactions"].get("order_numbers") or [])
        + len(match["related_transactions"].get("ticket_numbers") or [])
    )
    inserted = db.insert(
        "incidents",
        {
            "incident_code": inc_code,
            "incident_type": match["signature"],
            "detection_source": "manual_admin",
            "severity": match["severity"],
            "affected_transaction_count": max(1, tx_count),
            "affected_customer_count": match["affected_customer_count"],
            "evidence_summary": {
                "source": "cross_signal_2_0",
                "incident_category": match.get("incident_category"),
                "confidence_level": match.get("confidence_level"),
                "certainty_type": match["certainty_type"],
                "confirmed_facts": match.get("confirmed_facts", []),
                "observed_correlations": match.get("observed_correlations", []),
                "suspected_root_causes": match.get("suspected_root_causes", []),
                "verified_root_causes": match.get("verified_root_causes", []),
                "connecting_evidence": match["connecting_evidence"],
                "related_transactions": match["related_transactions"],
                "promoted_by": admin_email,
                "status_history": [
                    {
                        "status": "open",
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "by": admin_email,
                        "note": "Promoted from Cross-Signal Intelligence 2.0",
                    }
                ],
            },
            "investigation_status": (
                "confirmed"
                if match["certainty_type"] == "confirmed_technical_cause"
                else "investigating"
            ),
            "verified_cause": match["possible_root_cause"],
            "recommended_action": match["recommended_investigation"],
            "status": "open",
        },
    )
    incident = inserted[0]
    for kind, items in (
        ("confirmed_fact", match.get("confirmed_facts") or []),
        ("observed_correlation", match.get("observed_correlations") or []),
        ("suspected_root_cause", match.get("suspected_root_causes") or []),
    ):
        for text_item in items:
            try:
                db.insert(
                    "incident_evidence",
                    {
                        "incident_id": incident["id"],
                        "evidence_kind": kind,
                        "source_table": ",".join(match.get("signal_sources") or []),
                        "summary": str(text_item),
                        "recorded_by": admin_email,
                    },
                )
            except Exception:
                break
    try:
        flush_ai_events(
            db,
            [
                build_ai_event_payload(
                    orchestrator_run_id=incident["id"],
                    incident_id=incident["id"],
                    agent_name="orchestrator",
                    operation="cross_signal_incident_promoted",
                    input_summary=f"{match['title']} ({match['certainty_label']})",
                    findings=" | ".join(match["connecting_evidence"]),
                    decision=match["certainty_type"],
                    human_handover=True,
                )
            ],
        )
    except Exception:
        pass
    return {"created_new": True, "incident": incident, "correlation": match}

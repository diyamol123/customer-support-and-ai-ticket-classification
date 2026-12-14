"""Proactive Silent Issue Detection service (independent of customer complaints).

Prototype execution model:
This is an on-demand / scheduled backend scanner that inspects persisted
system_events (where processed_for_incident=false), payments, and orders in
Supabase Hosted PostgreSQL. It does NOT depend on customer tickets.
"""

from datetime import datetime, timezone
import secrets
from typing import Any
import uuid

from fastapi import HTTPException, status

from app.core.config import get_settings
from app.db.supabase_client import SupabaseClient
from app.orchestrator.event_logger import (
    build_ai_event_payload,
    flush_ai_events,
    log_ai_event,
)

FAILURE_EVENT_TYPES = {
    "order_creation_failed",
    "checkout_failed",
    "duplicate_payment_detected",
    "delivery_delayed",
}


def _gen_incident_code() -> str:
    stamp = datetime.now(timezone.utc).strftime("%y%m%d%H%M%S")
    suffix = secrets.token_hex(2).upper()
    return f"ZND-INC-{stamp}-{suffix}"


def get_silent_detection_thresholds(db: SupabaseClient) -> dict[str, int]:
    """Load configurable threshold tiers from system_config (default 1/2/3/4)."""
    cfg = db.select_one(
        "system_config",
        columns="key,value_json",
        filters={"key": "eq.silent_detection_thresholds"},
    )
    default_inc = int(get_settings().silent_incident_threshold)
    defaults = {
        "individual": 1,
        "monitor": 2,
        "warning": 3,
        "incident": default_inc,
    }
    if cfg and isinstance(cfg.get("value_json"), dict):
        v = cfg["value_json"]
        return {
            "individual": int(v.get("individual", 1)),
            "monitor": int(v.get("monitor", 2)),
            "warning": int(v.get("warning", 3)),
            "incident": int(v.get("incident", default_inc)),
        }
    return defaults


def _verify_candidate_records(
    db: SupabaseClient, event_type: str, events: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Proactive Investigation Agent verification: confirm each failure in actual DB records."""
    verified: list[dict[str, Any]] = []

    for evt in events:
        payment_id = evt.get("payment_id")
        order_id = evt.get("order_id")
        checkout_ref = evt.get("checkout_ref")

        if event_type == "order_creation_failed":
            if not payment_id:
                continue
            payment = db.select_one("payments", filters={"id": f"eq.{payment_id}"})
            if not payment or payment.get("status") != "succeeded":
                continue
            if payment.get("order_id") is not None:
                continue
            # Ensure no order row exists for that checkout_ref either
            cref = checkout_ref or payment.get("checkout_ref")
            if cref:
                existing_order = db.select_one(
                    "orders", filters={"checkout_ref": f"eq.{cref}"}
                )
                if existing_order:
                    continue
            verified.append(
                {
                    "event": evt,
                    "payment": payment,
                    "customer_id": payment["customer_id"],
                    "payment_ref": payment["payment_ref"],
                    "amount": float(payment["amount"]),
                }
            )
        else:
            # Verify referenced payment or order actually exists in DB
            payment = (
                db.select_one("payments", filters={"id": f"eq.{payment_id}"})
                if payment_id
                else None
            )
            order = (
                db.select_one("orders", filters={"id": f"eq.{order_id}"})
                if order_id
                else None
            )
            if payment or order:
                verified.append(
                    {
                        "event": evt,
                        "payment": payment,
                        "order": order,
                        "customer_id": evt.get("customer_id")
                        or (payment["customer_id"] if payment else order["customer_id"]),
                        "payment_ref": payment["payment_ref"] if payment else None,
                        "amount": float(payment["amount"]) if payment else 0.0,
                    }
                )

    return verified


def scan_silent_issues(
    db: SupabaseClient, *, triggered_by: str = "manual_scan"
) -> dict[str, Any]:
    """Scan unprocessed backend system_events, verify records, and create justified incidents."""
    thresholds = get_silent_detection_thresholds(db)
    unprocessed = db.select(
        "system_events",
        filters={"processed_for_incident": "eq.false"},
        order="created_at.asc",
    )

    # Group failure events by event_type
    grouped: dict[str, list[dict[str, Any]]] = {}
    for evt in unprocessed:
        etype = evt.get("event_type", "")
        if etype in FAILURE_EVENT_TYPES:
            grouped.setdefault(etype, []).append(evt)

    run_id = str(uuid.uuid4())
    event_buffer: list[dict[str, Any]] = []
    incidents_created: list[dict[str, Any]] = []
    group_summaries: list[dict[str, Any]] = []

    event_buffer.append(
        build_ai_event_payload(
            orchestrator_run_id=run_id,
            agent_name="silent_detector",
            operation="scan_backend_system_events",
            input_summary=f"Scanned {len(unprocessed)} unprocessed system events ({triggered_by})",
            tool_invoked="supabase.select(system_events)",
            evidence={"thresholds": thresholds, "failure_groups": {k: len(v) for k, v in grouped.items()}},
            findings=f"Found {len(grouped)} failure group(s) without requiring customer complaints.",
            decision="evaluate_thresholds",
        )
    )

    for etype, candidates in grouped.items():
        raw_count = len(candidates)
        if raw_count >= thresholds["incident"]:
            tier = "incident_threshold_reached"
        elif raw_count >= thresholds["warning"]:
            tier = "warning"
        elif raw_count >= thresholds["monitor"]:
            tier = "monitor"
        else:
            tier = "individual"

        if raw_count < thresholds["incident"]:
            event_buffer.append(
                build_ai_event_payload(
                    orchestrator_run_id=run_id,
                    agent_name="silent_detector",
                    operation="threshold_evaluated",
                    input_summary=f"Group {etype}: {raw_count} failure(s)",
                    evidence={"event_type": etype, "count": raw_count, "tier": tier},
                    findings=f"{raw_count} matching {etype} failure(s) classified as '{tier}' (< {thresholds['incident']} incident threshold).",
                    decision=f"tier:{tier}",
                )
            )
            group_summaries.append(
                {
                    "event_type": etype,
                    "candidate_count": raw_count,
                    "confirmed_count": 0,
                    "tier": tier,
                    "incident_created": False,
                }
            )
            continue

        # Raw threshold reached -> trigger Investigation Agent verification against real records
        verified = _verify_candidate_records(db, etype, candidates)
        confirmed_count = len(verified)
        refs = [v["payment_ref"] for v in verified if v.get("payment_ref")]

        if confirmed_count < thresholds["incident"]:
            event_buffer.append(
                build_ai_event_payload(
                    orchestrator_run_id=run_id,
                    agent_name="investigation_agent",
                    operation="verify_silent_failure_evidence",
                    input_summary=f"Verify {raw_count} candidate {etype} events",
                    tool_invoked="supabase.select(payments,orders)",
                    retrieved_record_refs=refs,
                    evidence={"raw_count": raw_count, "confirmed_count": confirmed_count},
                    findings=(
                        f"Only {confirmed_count}/{raw_count} failures confirmed in actual DB records "
                        f"(below incident threshold {thresholds['incident']}); no incident created."
                    ),
                    decision="rejected_insufficient_evidence",
                    validation_outcome="INCONCLUSIVE",
                )
            )
            group_summaries.append(
                {
                    "event_type": etype,
                    "candidate_count": raw_count,
                    "confirmed_count": confirmed_count,
                    "tier": "evidence_below_threshold",
                    "incident_created": False,
                }
            )
            continue

        # Confirmed incident supported by evidence!
        customer_ids = sorted({v["customer_id"] for v in verified if v.get("customer_id")})
        total_affected_amount = round(sum(v.get("amount", 0.0) for v in verified), 2)
        error_codes = sorted(
            {
                str((v["event"].get("payload") or {}).get("error", "ORDER_PIPELINE_ERROR"))
                for v in verified
            }
        )

        incident_payload = {
            "incident_code": _gen_incident_code(),
            "incident_type": etype,
            "detection_source": "silent_detector",
            "severity": "critical" if confirmed_count >= thresholds["incident"] else "high",
            "affected_transaction_count": confirmed_count,
            "affected_customer_count": len(customer_ids),
            "evidence_summary": {
                "payment_refs": refs,
                "customer_ids": customer_ids,
                "total_affected_amount_inr": total_affected_amount,
                "error_signatures": error_codes,
                "complaint_count_at_detection": 0,
            },
            "investigation_status": "confirmed",
            "verified_cause": (
                f"Verified {confirmed_count} succeeded payments with missing orders "
                f"({', '.join(error_codes)}) across {len(customer_ids)} customer(s) with zero complaints."
                if etype == "order_creation_failed"
                else f"Verified {confirmed_count} backend {etype} records."
            ),
            "recommended_action": (
                "Inspect checkout order-creation service logs, reconcile affected payments, "
                "and initiate proactive refunds or order recovery via Admin Approval Queue."
            ),
            "status": "open",
        }
        created_incident = db.insert("incidents", incident_payload)[0]
        incidents_created.append(created_incident)

        # Link affected payment & system_event records and mark events processed
        record_links: list[dict[str, Any]] = []
        for item in verified:
            evt = item["event"]
            record_links.append(
                {
                    "incident_id": created_incident["id"],
                    "record_type": "system_event",
                    "record_id": evt["id"],
                    "notes": f"Event {evt['event_type']} ({evt.get('checkout_ref')})",
                }
            )
            if item.get("payment"):
                record_links.append(
                    {
                        "incident_id": created_incident["id"],
                        "record_type": "payment",
                        "record_id": item["payment"]["id"],
                        "notes": f"Captured payment {item['payment']['payment_ref']} (INR {item['amount']:.2f}, order missing)",
                    }
                )
            db.update(
                "system_events",
                filters={"id": f"eq.{evt['id']}"},
                payload={
                    "processed_for_incident": True,
                    "incident_id": created_incident["id"],
                },
            )

        if record_links:
            db.insert("incident_records", record_links)

        event_buffer.append(
            build_ai_event_payload(
                orchestrator_run_id=run_id,
                incident_id=created_incident["id"],
                agent_name="investigation_agent",
                operation="verify_silent_failure_evidence",
                input_summary=f"Investigated {raw_count} candidate {etype} records",
                tool_invoked="supabase.select(payments,orders) + _verify_candidate_records",
                retrieved_record_refs=refs,
                evidence=created_incident["evidence_summary"],
                findings=created_incident["verified_cause"],
                decision="incident_confirmed",
                action_attempted="create_incident",
                action_result=created_incident["incident_code"],
                validation_outcome="VERIFIED",
            )
        )
        group_summaries.append(
            {
                "event_type": etype,
                "candidate_count": raw_count,
                "confirmed_count": confirmed_count,
                "tier": tier,
                "incident_created": True,
                "incident_code": created_incident["incident_code"],
            }
        )

    flush_ai_events(db, event_buffer)
    return {
        "detector_mode": "on_demand_or_scheduled_scan",
        "orchestrator_run_id": run_id,
        "thresholds": thresholds,
        "scanned_unprocessed_events": len(unprocessed),
        "groups": group_summaries,
        "incidents_created": incidents_created,
        "incident_count": len(incidents_created),
    }


def list_incidents(db: SupabaseClient) -> list[dict[str, Any]]:
    """Return all detected incidents sorted newest first (admin-only)."""
    return db.select("incidents", order="detected_at.desc", limit=100)


def get_incident_detail(db: SupabaseClient, incident_id: str) -> dict[str, Any]:
    """Return full incident evidence, affected records, linked customers, and AI events."""
    incident = db.select_one("incidents", filters={"id": f"eq.{incident_id}"})
    if not incident:
        return {}

    records = db.select(
        "incident_records",
        filters={"incident_id": f"eq.{incident_id}"},
        order="created_at.asc",
    )
    events = db.select(
        "ai_activity_events",
        filters={"incident_id": f"eq.{incident_id}"},
        order="created_at.asc",
    )
    payment_ids = [r["record_id"] for r in records if r["record_type"] == "payment"]
    affected_payments = [
        p
        for pid in payment_ids
        if (p := db.select_one("payments", filters={"id": f"eq.{pid}"})) is not None
    ]
    affected_customers: list[dict[str, Any]] = []
    seen_cust: set[str] = set()
    for p in affected_payments:
        cid = p["customer_id"]
        if cid not in seen_cust:
            seen_cust.add(cid)
            cust = db.select_one(
                "customers",
                columns="id,full_name,email,phone",
                filters={"id": f"eq.{cid}"},
            )
            if cust:
                affected_customers.append(cust)

    linked_tickets = db.select(
        "tickets",
        columns="id,ticket_number,customer_id,subject,status,created_at",
        filters={"incident_id": f"eq.{incident_id}"},
    )

    return {
        "incident": incident,
        "affected_records": records,
        "affected_payments": affected_payments,
        "affected_customers": affected_customers,
        "linked_tickets": linked_tickets,
        "ai_events": events,
    }


def _gen_proactive_ticket_number() -> str:
    stamp = datetime.now(timezone.utc).strftime("%y%m%d%H%M%S")
    suffix = secrets.token_hex(2).upper()
    return f"ZND-TKT-{stamp}-{suffix}"


def remediate_silent_incident(
    db: SupabaseClient,
    incident_id: str,
    *,
    admin_email: str,
    remediation_note: str = "",
) -> dict[str, Any]:
    """Proactively resolve/queue silent incident payments before customers even complain."""
    from app.orchestrator.orchestrator import ZendoraOrchestrator

    incident = db.select_one("incidents", filters={"id": f"eq.{incident_id}"})
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found",
        )
    if incident.get("investigation_status") == "false_positive":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot remediate an incident marked false_positive.",
        )

    records = db.select("incident_records", filters={"incident_id": f"eq.{incident_id}"})
    payment_ids = list(
        dict.fromkeys(r["record_id"] for r in records if r.get("record_type") == "payment")
    )
    affected_payments = [
        p
        for pid in payment_ids
        if (p := db.select_one("payments", filters={"id": f"eq.{pid}"})) is not None
    ]

    orchestrator = ZendoraOrchestrator()
    auto_refunded = 0
    pending_approval = 0
    already_handled = 0
    escalated = 0
    proactive_tickets_created = 0
    outcomes: list[dict[str, Any]] = []

    for payment in affected_payments:
        existing_refund = db.select_one(
            "refunds", filters={"payment_id": f"eq.{payment['id']}"}
        )
        if existing_refund:
            r_status = existing_refund.get("status", "")
            if r_status == "pending_approval":
                pending_approval += 1
            else:
                already_handled += 1
            outcomes.append(
                {
                    "payment_ref": payment["payment_ref"],
                    "amount": float(payment["amount"]),
                    "ticket_number": None,
                    "outcome": f"existing_refund:{r_status}",
                }
            )
            continue

        existing_ticket = db.select_one(
            "tickets", filters={"payment_id": f"eq.{payment['id']}"}
        )
        if existing_ticket:
            ticket = existing_ticket
        else:
            ticket_number = _gen_proactive_ticket_number()
            safe_init_reply = (
                f"We noticed an interruption while processing your recent payment ({payment['payment_ref']}) "
                f"and logged proactive review ticket {ticket_number} for you."
            )
            ticket = db.insert(
                "tickets",
                {
                    "ticket_number": ticket_number,
                    "customer_id": payment["customer_id"],
                    "order_id": payment.get("order_id"),
                    "payment_id": payment["id"],
                    "channel": "chat",
                    "subject": f"Proactive payment review ({payment['payment_ref']})",
                    "description": f"Automatic review triggered for payment {payment['payment_ref']}.",
                    "status": "open",
                    "customer_safe_status": "We noticed a checkout issue and are reviewing it proactively.",
                    "customer_safe_reply": safe_init_reply,
                    "incident_id": incident["id"],
                },
            )[0]
            db.insert(
                "ticket_messages",
                {
                    "ticket_id": ticket["id"],
                    "sender_type": "support",
                    "message": safe_init_reply,
                    "is_customer_visible": True,
                },
            )
            proactive_tickets_created += 1

        existing_link = db.select_one(
            "incident_records",
            filters={
                "incident_id": f"eq.{incident['id']}",
                "record_type": "eq.ticket",
                "record_id": f"eq.{ticket['id']}",
            },
        )
        if not existing_link:
            db.insert(
                "incident_records",
                {
                    "incident_id": incident["id"],
                    "record_type": "ticket",
                    "record_id": ticket["id"],
                    "notes": f"Proactive remediation ticket {ticket['ticket_number']}",
                },
            )

        if ticket.get("status") in ("resolved", "closed"):
            already_handled += 1
            outcomes.append(
                {
                    "payment_ref": payment["payment_ref"],
                    "amount": float(payment["amount"]),
                    "ticket_number": ticket["ticket_number"],
                    "outcome": "already_resolved",
                }
            )
            continue

        res = orchestrator.process_ticket(
            db,
            ticket["id"],
            ticket_obj=ticket,
            trigger_source=f"proactive_silent:{incident['incident_code']}:{admin_email}",
            force_rerun=True,
        )
        final_ticket = res.get("ticket") or ticket
        final_status = final_ticket.get("status") or res.get("status")
        if final_status == "resolved":
            auto_refunded += 1
        elif final_status == "pending_approval":
            pending_approval += 1
        elif final_status == "escalated":
            escalated += 1

        outcomes.append(
            {
                "payment_ref": payment["payment_ref"],
                "amount": float(payment["amount"]),
                "ticket_number": final_ticket.get("ticket_number"),
                "outcome": final_status,
            }
        )

    now_iso = datetime.now(timezone.utc).isoformat()
    all_done = pending_approval == 0 and escalated == 0
    inc_patch: dict[str, Any] = (
        {
            "status": "resolved",
            "investigation_status": "resolved",
            "resolved_at": now_iso,
        }
        if all_done
        else {"status": "mitigated", "resolved_at": None}
    )
    updated_rows = db.update("incidents", {"id": f"eq.{incident_id}"}, inc_patch)
    updated_incident = updated_rows[0] if updated_rows else {**incident, **inc_patch}

    log_ai_event(
        db,
        orchestrator_run_id=str(uuid.uuid4()),
        incident_id=incident["id"],
        agent_name="silent_detector",
        operation="proactive_silent_remediation",
        input_summary=f"Proactive remediation for {incident['incident_code']} by {admin_email}",
        tool_invoked="ZendoraOrchestrator.process_ticket (zero-complaint remediation)",
        retrieved_record_refs=[p["payment_ref"] for p in affected_payments],
        evidence={
            "total_affected_payments": len(affected_payments),
            "proactive_tickets_created": proactive_tickets_created,
            "auto_refunded_count": auto_refunded,
            "pending_approval_count": pending_approval,
            "already_handled_count": already_handled,
            "escalated_count": escalated,
            "remediation_note": remediation_note,
        },
        findings=(
            f"Proactively processed {len(affected_payments)} silent failure payments: "
            f"{auto_refunded} auto-refunded & verified (<₹500), {pending_approval} queued for >=₹500 approval, "
            f"{proactive_tickets_created} customer notices sent."
        ),
        decision="incident_resolved" if all_done else "incident_mitigated_pending_approval",
        action_attempted="remediate_silent_incident",
        action_result=updated_incident["status"],
        human_handover=pending_approval > 0 or escalated > 0,
    )

    return {
        "incident": updated_incident,
        "total_affected_payments": len(affected_payments),
        "proactive_tickets_created": proactive_tickets_created,
        "auto_refunded_count": auto_refunded,
        "pending_approval_count": pending_approval,
        "already_handled_count": already_handled,
        "escalated_count": escalated,
        "outcomes": outcomes,
        "executed_by": admin_email,
    }

"""Protected internal Admin/Support APIs for Orchestrator execution & AI Activity traceability."""

from datetime import datetime, timezone
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.security import AuthenticatedActor, get_current_admin
from app.db.supabase_client import SupabaseClient
from app.dependencies import get_db
from app.orchestrator.event_logger import list_ticket_ai_events
from app.orchestrator.orchestrator import ZendoraOrchestrator
from app.services.ticket_evidence import decode_message_evidence
from app.schemas.admin import (
    ApprovalDecisionRequest,
    ClusterGroupResolveRequest,
    CopilotReplyRequest,
    CrossSignalPromoteRequest,
    CustomerMemoryUpdateRequest,
    EvalCaseSaveRequest,
    EvalLabRunRequest,
    FraudReviewUpdateRequest,
    IncidentRemediateRequest,
    IncidentStatusUpdateRequest,
    KnowledgeQueryRequest,
    RefundFallbackRequest,
    SlaPolicyUpdateRequest,
)
from app.services.overview_service import get_admin_overview
from app.services.resolution_service import process_admin_approval_decision
from app.services.silent_detector_service import (
    get_incident_detail,
    list_incidents,
    remediate_silent_incident,
    scan_silent_issues,
)
from app.services.clustering_service import (
    get_cluster_detail,
    list_clusters,
    resolve_cluster_group,
    run_semantic_clustering,
)

router = APIRouter(prefix="/api/admin", tags=["Internal Admin Workflow"])


def _validate_uuid(raw_id: str, label: str = "ID") -> None:
    try:
        UUID(raw_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid {label} format.",
        ) from exc


@router.get("/tickets")
def admin_list_tickets(
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Internal-only list of all customer tickets with classification & AI summaries."""
    tickets = db.select("tickets", order="created_at.desc", limit=100)
    return {"tickets": tickets, "count": len(tickets), "requested_by": admin.email}


@router.get("/tickets/{ticket_id}/events")
def admin_get_ticket_events(
    ticket_id: str,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Internal-only timeline of real Orchestrator and 6-agent activity events."""
    _validate_uuid(ticket_id, "ticket_id")
    ticket = db.select_one("tickets", filters={"id": f"eq.{ticket_id}"})
    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ticket not found.",
        )
    events = list_ticket_ai_events(db, ticket_id)
    raw_messages = db.select(
        "ticket_messages",
        filters={"ticket_id": f"eq.{ticket_id}"},
        order="created_at.asc",
    )
    cleaned_messages: list[dict[str, object]] = []
    customer_attachments: list[dict[str, object]] = []
    latest_tx_ref: str | None = None
    for row in raw_messages:
        decoded = decode_message_evidence(row.get("message"))
        msg_obj: dict[str, object] = {
            "id": row["id"],
            "ticket_id": row["ticket_id"],
            "sender_type": row["sender_type"],
            "message": decoded["message"],
            "is_customer_visible": row.get("is_customer_visible", True),
            "created_at": row["created_at"],
        }
        if decoded.get("transaction_reference"):
            msg_obj["transaction_reference"] = decoded["transaction_reference"]
            latest_tx_ref = decoded["transaction_reference"]
        if decoded.get("attachments"):
            msg_obj["attachments"] = decoded["attachments"]
            customer_attachments.extend(decoded["attachments"])
        cleaned_messages.append(msg_obj)

    summary = ticket.get("ai_summary") if isinstance(ticket.get("ai_summary"), dict) else {}
    res_meta = summary.get("resolution_result") if isinstance(summary.get("resolution_result"), dict) else {}
    inv_meta = summary.get("investigation_findings") if isinstance(summary.get("investigation_findings"), dict) else {}
    linked_order_id = (
        ticket.get("order_id")
        or res_meta.get("updated_order_id")
        or res_meta.get("recovered_order_id")
        or inv_meta.get("target_order_id")
    )
    customer_orders = db.select(
        "orders",
        columns="id,order_number,status,total_amount,shipping_address,created_at",
        filters={"customer_id": f"eq.{ticket['customer_id']}"},
        order="created_at.desc",
        limit=5,
    )
    linked_order = next((o for o in customer_orders if o.get("id") == linked_order_id), None)
    if linked_order_id and not linked_order:
        linked_order = db.select_one(
            "orders",
            columns="id,order_number,status,total_amount,shipping_address,created_at",
            filters={"id": f"eq.{linked_order_id}"},
        )

    return {
        "ticket_id": ticket_id,
        "ticket_number": ticket["ticket_number"],
        "ticket_status": ticket["status"],
        "events": events,
        "count": len(events),
        "messages": cleaned_messages,
        "customer_attachments": customer_attachments,
        "transaction_reference": latest_tx_ref,
        "linked_order": linked_order,
        "customer_orders": customer_orders,
    }


@router.post("/tickets/{ticket_id}/orchestrate")
def admin_run_orchestrator(
    ticket_id: str,
    force_rerun: bool = Query(
        default=False,
        description="Re-run orchestration even if status is currently in_progress",
    ),
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Protected endpoint to invoke Zendora's single AI Orchestrator on a ticket."""
    _validate_uuid(ticket_id, "ticket_id")
    try:
        outcome = ZendoraOrchestrator().process_ticket(
            db,
            ticket_id,
            trigger_source=f"admin:{admin.email}",
            force_rerun=force_rerun,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    return outcome


@router.get("/approvals")
def admin_list_approvals(
    status_filter: str | None = Query(default=None, alias="status"),
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """List human approval requests for high-value (>= INR 500) or uncertain refunds."""
    filters = {"status": f"eq.{status_filter}"} if status_filter else None
    approvals = db.select(
        "human_approval_requests", filters=filters, order="created_at.desc", limit=100
    )
    return {"approvals": approvals, "count": len(approvals), "requested_by": admin.email}


@router.post("/approvals/{approval_id}/decision")
def admin_decide_approval(
    approval_id: str,
    payload: ApprovalDecisionRequest,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Approve or reject a pending refund request and trigger independent validation."""
    _validate_uuid(approval_id, "approval_id")
    return process_admin_approval_decision(
        db,
        approval_id=approval_id,
        admin=admin,
        decision=payload.decision,
        admin_notes=payload.admin_notes,
    )


from app.schemas.admin import OrderRecoveryRequest
from app.services.resolution_service import recover_missing_order_for_approval


@router.post("/approvals/{approval_id}/recover-order")
def admin_recover_missing_order(
    approval_id: str,
    payload: OrderRecoveryRequest | None = None,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Save-Sale recovery: fulfill the missing order for a captured orphan payment instead of refunding."""
    _validate_uuid(approval_id, "approval_id")
    note = payload.admin_notes if payload else ""
    return recover_missing_order_for_approval(
        db,
        approval_id=approval_id,
        admin=admin,
        admin_notes=note,
    )


@router.get("/refunds")
def admin_list_refunds(
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Internal refund monitor listing all simulated automatic & human-approved refunds."""
    refunds = db.select("refunds", order="created_at.desc", limit=100)
    return {"refunds": refunds, "count": len(refunds), "requested_by": admin.email}


@router.post("/incidents/scan")
def admin_scan_silent_incidents(
    triggered_by: str = Query(default="manual_scan", max_length=64),
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Run proactive on-demand silent issue detection across unprocessed failure telemetry."""
    result = scan_silent_issues(db, triggered_by=triggered_by)
    return {
        **result,
        "requested_by": admin.email,
    }


@router.get("/incidents")
def admin_list_incidents(
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """List detected silent issue incidents for internal engineering & support review."""
    incidents = list_incidents(db)
    return {
        "incidents": incidents,
        "count": len(incidents),
        "requested_by": admin.email,
    }


@router.get("/incidents/{incident_id}")
def admin_get_incident_detail(
    incident_id: str,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Fetch complete incident evidence: affected payments, customers, linked tickets, and AI trace."""
    try:
        UUID(incident_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid incident ID format",
        ) from exc

    detail = get_incident_detail(db, incident_id)
    if not detail:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found",
        )
    return {
        **detail,
        "requested_by": admin.email,
    }


@router.patch("/incidents/{incident_id}/status")
def admin_update_incident_status(
    incident_id: str,
    payload: IncidentStatusUpdateRequest,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Update silent incident lifecycle status inside the protected admin workflow."""
    try:
        UUID(incident_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid incident ID format",
        ) from exc

    incident = db.select_one("incidents", filters={"id": f"eq.{incident_id}"})
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found",
        )

    update_payload: dict[str, object] = {"status": payload.status}
    if payload.status in {"resolved", "closed", "dismissed"}:
        update_payload["resolved_at"] = datetime.now(timezone.utc).isoformat()
    else:
        update_payload["resolved_at"] = None

    if payload.status in {"detected", "investigating", "confirmed", "mitigating", "resolved", "closed"}:
        inv_map = {"mitigating": "investigating", "closed": "resolved"}
        update_payload["investigation_status"] = inv_map.get(payload.status, payload.status)

    ev_sum = dict(incident.get("evidence_summary") or {}) if isinstance(incident.get("evidence_summary"), dict) else {}
    hist = list(ev_sum.get("status_history") or [])
    hist.append(
        {
            "status": payload.status,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "by": admin.email,
            "note": payload.notes.strip(),
        }
    )
    ev_sum["lifecycle_status"] = payload.status
    ev_sum["status_history"] = hist
    update_payload["evidence_summary"] = ev_sum

    try:
        updated_rows = db.update("incidents", {"id": f"eq.{incident_id}"}, update_payload)
    except Exception:
        # Backward compatibility when DB has not yet applied 03_milestone14_migrations.sql
        legacy_status_map = {
            "detected": "open",
            "investigating": "acknowledged",
            "confirmed": "open",
            "mitigating": "mitigated",
            "closed": "resolved",
        }
        legacy_inv_map = {
            "mitigating": "investigating",
            "closed": "resolved",
        }
        fallback_payload = {
            **update_payload,
            "status": legacy_status_map.get(payload.status, payload.status),
            "investigation_status": legacy_inv_map.get(
                str(update_payload.get("investigation_status") or "investigating"),
                str(update_payload.get("investigation_status") or "investigating"),
            ),
        }
        updated_rows = db.update("incidents", {"id": f"eq.{incident_id}"}, fallback_payload)
    updated = updated_rows[0] if updated_rows else {**incident, **update_payload}
    try:
        db.insert(
            "incident_evidence",
            {
                "incident_id": incident_id,
                "evidence_kind": "status_change",
                "source_table": "incidents",
                "source_ref": incident.get("incident_code"),
                "summary": f"Status updated to '{payload.status}'" + (f": {payload.notes.strip()}" if payload.notes.strip() else ""),
                "recorded_by": admin.email,
            },
        )
    except Exception:
        pass
    return {
        "incident": updated,
        "notes_recorded": payload.notes.strip(),
        "updated_by": admin.email,
    }


@router.post("/clusters/run")
def admin_run_semantic_clustering(
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Embed unassigned complaints, group semantic clusters, and verify common root causes."""
    result = run_semantic_clustering(db)
    return {
        **result,
        "requested_by": admin.email,
    }


@router.get("/clusters")
def admin_list_clusters(
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """List semantic complaint clusters for internal Admin/Support review only."""
    clusters = list_clusters(db)
    return {
        "clusters": clusters,
        "count": len(clusters),
        "requested_by": admin.email,
    }


@router.get("/clusters/{cluster_id}")
def admin_get_cluster_detail(
    cluster_id: str,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Fetch cluster details: member tickets, growth history, linked incident, and AI trace."""
    try:
        UUID(cluster_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid cluster ID format",
        ) from exc

    detail = get_cluster_detail(db, cluster_id)
    if not detail:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Semantic cluster not found",
        )
    return {
        **detail,
        "requested_by": admin.email,
    }


@router.post("/clusters/{cluster_id}/resolve-group")
def admin_resolve_cluster_group(
    cluster_id: str,
    payload: ClusterGroupResolveRequest | None = None,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Batch-resolve unresolved tickets in a verified semantic cluster with full policy guards."""
    _validate_uuid(cluster_id, "cluster_id")
    note = payload.resolution_note if payload else ""
    return resolve_cluster_group(
        db,
        cluster_id,
        admin_email=admin.email,
        resolution_note=note,
    )


@router.post("/incidents/{incident_id}/remediate")
def admin_remediate_silent_incident(
    incident_id: str,
    payload: IncidentRemediateRequest | None = None,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Proactively remediate silent failure customers before complaints are submitted."""
    _validate_uuid(incident_id, "incident_id")
    note = payload.remediation_note if payload else ""
    return remediate_silent_incident(
        db,
        incident_id,
        admin_email=admin.email,
        remediation_note=note,
    )


from fastapi import Query
from app.services.overview_service import simulate_policy_threshold


@router.get("/overview")
def admin_get_overview(
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Return real Guardrail Scorecard KPIs and 2D semantic cluster map coordinates."""
    return {
        **get_admin_overview(db),
        "requested_by": admin.email,
    }


@router.get("/policy-simulation")
def admin_policy_simulation(
    threshold: float = Query(default=500.0, ge=50.0, le=5000.0),
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Read-only counterfactual simulation across real refunds for a candidate auto-refund threshold."""
    return {
        **simulate_policy_threshold(db, threshold=threshold),
        "requested_by": admin.email,
    }


@router.get("/tickets/{ticket_id}/copilot")
def admin_get_ticket_copilot(
    ticket_id: str,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Generate evidence-grounded AI Support Copilot brief (advisory draft requiring human review)."""
    from app.services.copilot_service import build_ticket_copilot_brief

    _validate_uuid(ticket_id, "ticket_id")
    brief = build_ticket_copilot_brief(db, ticket_id)
    if not brief:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ticket not found.",
        )
    return {**brief, "requested_by": admin.email}


@router.post("/tickets/{ticket_id}/copilot/send-reply")
def admin_send_copilot_reply(
    ticket_id: str,
    payload: CopilotReplyRequest,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Send a human-reviewed Copilot reply directly to the customer thread."""
    from app.services.copilot_service import send_copilot_reviewed_reply

    _validate_uuid(ticket_id, "ticket_id")
    try:
        res = send_copilot_reviewed_reply(
            db,
            ticket_id=ticket_id,
            admin=admin,
            reply_text=payload.reply_text,
            next_status=payload.next_status,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    return {**res, "requested_by": admin.email}


@router.patch("/customers/{customer_id}/memory")
def admin_update_customer_memory(
    customer_id: str,
    payload: CustomerMemoryUpdateRequest,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Update or correct authorized customer memory preferences and notes."""
    from app.services.intelligence_service import update_customer_memory_prefs

    _validate_uuid(customer_id, "customer_id")
    customer = db.select_one("customers", columns="id", filters={"id": f"eq.{customer_id}"})
    if not customer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Customer not found.",
        )
    updated = update_customer_memory_prefs(
        db,
        customer_id,
        communication_preference=payload.communication_preference,
        corrected_notes=payload.corrected_notes,
        retention_opt_out=payload.retention_opt_out,
        updated_by=admin.email,
    )
    return {"customer_id": customer_id, **updated, "updated_by": admin.email}


@router.get("/cross-signal-incidents")
def admin_get_cross_signal_incidents(
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Cross-Signal Incident Intelligence 2.0 connecting operational tables."""
    from app.services.cross_signal_service import analyze_cross_signal_incidents

    return {**analyze_cross_signal_incidents(db), "requested_by": admin.email}


@router.post("/cross-signal-incidents/promote")
def admin_promote_cross_signal(
    payload: CrossSignalPromoteRequest,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Promote a correlated Cross-Signal 2.0 finding into the persistent incidents table."""
    from app.services.cross_signal_service import promote_cross_signal_to_incident

    try:
        res = promote_cross_signal_to_incident(
            db, signature=payload.signature, admin_email=admin.email
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    return {**res, "requested_by": admin.email}


@router.get("/sla/summary")
def admin_get_sla_summary(
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Live SLA countdown watch, breach warnings, and department workload distribution."""
    from app.services.intelligence_service import get_sla_and_workload_summary

    return {**get_sla_and_workload_summary(db), "requested_by": admin.email}


@router.patch("/sla/config")
def admin_update_sla_config(
    payload: SlaPolicyUpdateRequest,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Update configurable SLA targets (in minutes) per ticket priority."""
    from app.services.intelligence_service import update_sla_policy_config

    resp_targets: dict[str, int] = {}
    for prio, val in (
        ("critical", payload.response_critical),
        ("high", payload.response_high),
        ("medium", payload.response_medium),
        ("low", payload.response_low),
    ):
        if val is not None:
            resp_targets[prio] = val

    updated = update_sla_policy_config(
        db,
        {
            "critical": payload.critical,
            "high": payload.high,
            "medium": payload.medium,
            "low": payload.low,
        },
        response_targets=resp_targets or None,
        updated_by=admin.email,
    )
    return {"sla_targets_minutes": updated, "updated_by": admin.email}


@router.post("/sla/check-escalations")
def admin_run_sla_check(
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Enforce deterministic SLA breach escalations on active overdue tickets."""
    from app.services.intelligence_service import run_deterministic_sla_escalation_sweep

    return {
        **run_deterministic_sla_escalation_sweep(db, triggered_by=admin.email),
        "requested_by": admin.email,
    }


@router.get("/risk-signals")
def admin_list_risk_signals(
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Neutral fraud/abuse risk indicator queue requiring human specialist review."""
    from app.services.intelligence_service import list_risk_signals_for_admin

    signals = list_risk_signals_for_admin(db)
    return {
        "risk_signals": signals,
        "count": len(signals),
        "requested_by": admin.email,
    }


@router.get("/eval-lab/dataset")
def admin_get_eval_dataset(
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Return built-in versioned + saved evaluation cases for Automated Regression Lab."""
    from app.services.eval_lab_service import list_eval_cases

    return {**list_eval_cases(db), "requested_by": admin.email}


@router.post("/eval-lab/cases")
def admin_save_eval_case(
    payload: EvalCaseSaveRequest,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Persist a custom regression case without affecting live orders or refunds."""
    from app.services.eval_lab_service import create_saved_eval_case

    saved = create_saved_eval_case(db, payload=payload.model_dump(), created_by=admin.email)
    return {"case": saved, "requested_by": admin.email}


@router.post("/eval-lab/run")
def admin_run_eval_lab(
    payload: EvalLabRunRequest | None = None,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Execute regression suite or ad-hoc complaint through 6-agent dry-run without DB writes."""
    from app.services.eval_lab_service import run_eval_lab

    custom_case = None
    if payload and payload.description:
        custom_case = {
            "case_id": "CUSTOM-SANDBOX",
            "suite_tag": "custom",
            "title": payload.subject or "Custom Admin Eval Case",
            "subject": payload.subject or payload.description[:80],
            "description": payload.description,
            "scenario": payload.scenario,
            "expected_category": payload.expected_category,
            "expected_department": payload.expected_department,
            "expected_priority": payload.expected_priority,
        }
    return {
        **run_eval_lab(
            db,
            custom_case=custom_case,
            use_live_llm=bool(payload and payload.use_live_llm),
        ),
        "requested_by": admin.email,
    }


@router.get("/reconciliation")
def admin_list_reconciliation(
    status_filter: str | None = Query(default=None, alias="status"),
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """List real DB-backed Payment-to-Order reconciliation summary and cases."""
    from app.services.reconciliation_service import scan_and_list_reconciliation_cases

    return {
        **scan_and_list_reconciliation_cases(db, persist_scan=False, status_filter=status_filter),
        "requested_by": admin.email,
    }


@router.post("/reconciliation/scan")
def admin_scan_reconciliation(
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Run an active reconciliation scan across payments, orders, refunds, and system_events."""
    from app.services.reconciliation_service import scan_and_list_reconciliation_cases

    return {
        **scan_and_list_reconciliation_cases(db, persist_scan=True),
        "requested_by": admin.email,
    }


@router.get("/reconciliation/{payment_id}")
def admin_get_reconciliation_detail(
    payment_id: str,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Return full case investigation detail for a payment reconciliation case."""
    from app.services.reconciliation_service import get_reconciliation_case_detail

    _validate_uuid(payment_id, "payment_id")
    detail = get_reconciliation_case_detail(db, payment_id)
    if not detail:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reconciliation case not found.")
    return {**detail, "requested_by": admin.email}


@router.post("/reconciliation/{payment_id}/recover")
def admin_recover_payment_order(
    payment_id: str,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Trigger idempotent safe order recovery for a captured orphan payment."""
    from app.services.reconciliation_service import recover_order_for_payment

    _validate_uuid(payment_id, "payment_id")
    res = recover_order_for_payment(db, payment_id=payment_id, initiated_by=f"admin:{admin.email}")
    return {**res, "requested_by": admin.email}


@router.post("/reconciliation/{payment_id}/refund-fallback")
def admin_trigger_refund_fallback(
    payment_id: str,
    payload: RefundFallbackRequest | None = None,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Trigger policy-governed refund fallback when order recovery cannot safely proceed."""
    from app.services.reconciliation_service import trigger_refund_fallback_for_payment

    _validate_uuid(payment_id, "payment_id")
    res = trigger_refund_fallback_for_payment(
        db,
        payment_id=payment_id,
        admin=admin,
        reason=payload.reason if payload else "",
    )
    return {**res, "requested_by": admin.email}


@router.patch("/risk-signals/{ticket_id}/review")
def admin_review_fraud_signal(
    ticket_id: str,
    payload: FraudReviewUpdateRequest,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Update specialist review status for a neutral fraud/abuse risk signal."""
    from app.services.intelligence_service import update_fraud_signal_review

    _validate_uuid(ticket_id, "ticket_id")
    res = update_fraud_signal_review(
        db,
        ticket_id=ticket_id,
        admin_id=admin.id,
        review_status=payload.review_status,
        review_notes=payload.review_notes,
    )
    if not res:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found.")
    return {**res, "reviewed_by": admin.email}


@router.post("/knowledge/query")
def admin_query_knowledge_assistant(
    payload: KnowledgeQueryRequest,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Query the verified RAG Knowledge Assistant with versioned citations & sufficiency."""
    from app.services.rag_knowledge_service import retrieve_grounded_knowledge

    rag_res = retrieve_grounded_knowledge(
        db,
        payload.query,
        include_internal=payload.include_internal,
        top_k=5,
    )
    return {
        "query": payload.query,
        **rag_res,
        "requested_by": admin.email,
    }

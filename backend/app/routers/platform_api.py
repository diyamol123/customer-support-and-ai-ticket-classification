"""Modular Section 6 Platform REST Endpoints (/api/incidents, /api/payment-reconciliation, /api/order-recovery, etc.).

Delegates directly to Zendora's canonical service layer and enforces strict customer/admin RBAC.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.security import AuthenticatedActor, get_current_admin, get_current_customer
from app.db.supabase_client import SupabaseClient
from app.dependencies import get_db
from app.routers.admin_workflow import (
    admin_decide_approval,
    admin_get_eval_dataset,
    admin_get_incident_detail,
    admin_get_reconciliation_detail,
    admin_get_sla_summary,
    admin_get_ticket_copilot,
    admin_list_incidents,
    admin_list_reconciliation,
    admin_list_risk_signals,
    admin_promote_cross_signal,
    admin_query_knowledge_assistant,
    admin_recover_missing_order,
    admin_recover_payment_order,
    admin_review_fraud_signal,
    admin_run_eval_lab,
    admin_run_sla_check,
    admin_save_eval_case,
    admin_scan_reconciliation,
    admin_scan_silent_incidents,
    admin_send_copilot_reply,
    admin_trigger_refund_fallback,
    admin_update_customer_memory,
    admin_update_incident_status,
    admin_update_sla_config,
    admin_get_cross_signal_incidents,
)
from app.schemas.admin import (
    CopilotReplyRequest,
    CrossSignalPromoteRequest,
    CustomerMemoryUpdateRequest,
    EvalCaseSaveRequest,
    EvalLabRunRequest,
    FraudReviewUpdateRequest,
    IncidentStatusUpdateRequest,
    KnowledgeQueryRequest,
    OrderRecoveryRequest,
    RefundFallbackRequest,
    SlaPolicyUpdateRequest,
)
from app.schemas.helpdesk import CustomerPrivacyUpdateRequest
from app.services import helpdesk_service
from app.services.intelligence_service import build_customer_memory_context

router = APIRouter(prefix="/api", tags=["Platform Intelligence APIs"])


# --- /api/incidents ---
@router.get("/incidents")
def list_incidents_endpoint(
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    return admin_list_incidents(admin=admin, db=db)


@router.get("/incidents/cross-signal")
def cross_signal_endpoint(
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    return admin_get_cross_signal_incidents(admin=admin, db=db)


@router.post("/incidents/cross-signal/promote")
def promote_cross_signal_endpoint(
    payload: CrossSignalPromoteRequest,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    return admin_promote_cross_signal(payload=payload, admin=admin, db=db)


@router.post("/incidents/scan")
def scan_incidents_endpoint(
    triggered_by: str = Query(default="manual_scan", max_length=64),
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    return admin_scan_silent_incidents(triggered_by=triggered_by, admin=admin, db=db)


@router.get("/incidents/{incident_id}")
def get_incident_endpoint(
    incident_id: str,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    return admin_get_incident_detail(incident_id=incident_id, admin=admin, db=db)


@router.patch("/incidents/{incident_id}/status")
def update_incident_status_endpoint(
    incident_id: str,
    payload: IncidentStatusUpdateRequest,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    return admin_update_incident_status(incident_id=incident_id, payload=payload, admin=admin, db=db)


# --- /api/payment-reconciliation & /api/order-recovery ---
@router.get("/payment-reconciliation")
def list_reconciliation_endpoint(
    status_filter: str | None = Query(default=None, alias="status"),
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    return admin_list_reconciliation(status_filter=status_filter, admin=admin, db=db)


@router.post("/payment-reconciliation/scan")
def scan_reconciliation_endpoint(
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    return admin_scan_reconciliation(admin=admin, db=db)


@router.get("/payment-reconciliation/{payment_id}")
def detail_reconciliation_endpoint(
    payment_id: str,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    return admin_get_reconciliation_detail(payment_id=payment_id, admin=admin, db=db)


@router.post("/payment-reconciliation/{payment_id}/refund-fallback")
def refund_fallback_endpoint(
    payment_id: str,
    payload: RefundFallbackRequest | None = None,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    return admin_trigger_refund_fallback(payment_id=payment_id, payload=payload, admin=admin, db=db)


@router.post("/order-recovery/{payment_id}")
def recover_order_endpoint(
    payment_id: str,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    return admin_recover_payment_order(payment_id=payment_id, admin=admin, db=db)


@router.post("/order-recovery/approval/{approval_id}")
def recover_approval_order_endpoint(
    approval_id: str,
    payload: OrderRecoveryRequest | None = None,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    return admin_recover_missing_order(approval_id=approval_id, payload=payload, admin=admin, db=db)


# --- /api/copilot ---
@router.get("/copilot/{ticket_id}")
def get_copilot_endpoint(
    ticket_id: str,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    return admin_get_ticket_copilot(ticket_id=ticket_id, admin=admin, db=db)


@router.post("/copilot/{ticket_id}/send-reply")
def send_copilot_endpoint(
    ticket_id: str,
    payload: CopilotReplyRequest,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    return admin_send_copilot_reply(ticket_id=ticket_id, payload=payload, admin=admin, db=db)


# --- /api/ticket-predictions ---
@router.get("/ticket-predictions")
def list_ticket_predictions_admin(
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    tickets = db.select("tickets", order="created_at.desc", limit=100)
    preds = []
    for t in tickets:
        summary = t.get("ai_summary") if isinstance(t.get("ai_summary"), dict) else {}
        pred = summary.get("predictive_intelligence")
        if pred:
            preds.append(
                {
                    "ticket_id": t["id"],
                    "ticket_number": t["ticket_number"],
                    "customer_id": t.get("customer_id"),
                    "subject": t.get("subject"),
                    "category": t.get("category"),
                    "department": t.get("department"),
                    "priority": t.get("priority"),
                    "frustration_score": t.get("frustration_score"),
                    "status": t["status"],
                    "created_at": t.get("created_at"),
                    "prediction": pred,
                }
            )
    return {"predictions": preds, "count": len(preds), "requested_by": admin.email}


@router.get("/ticket-predictions/my/{ticket_id}")
def get_my_ticket_guidance(
    ticket_id: str,
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Customer-safe predictive handling guidance strictly scoped to the owning customer."""
    safe_tkt = helpdesk_service.get_customer_ticket(db, customer.id, ticket_id)
    return {
        "ticket_id": safe_tkt["id"],
        "ticket_number": safe_tkt["ticket_number"],
        "support_guidance": safe_tkt.get("support_guidance"),
    }


# --- /api/sla ---
@router.get("/sla/summary")
def sla_summary_endpoint(
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    return admin_get_sla_summary(admin=admin, db=db)


@router.patch("/sla/config")
def sla_config_endpoint(
    payload: SlaPolicyUpdateRequest,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    return admin_update_sla_config(payload=payload, admin=admin, db=db)


@router.post("/sla/check-escalations")
def sla_sweep_endpoint(
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    return admin_run_sla_check(admin=admin, db=db)


# --- /api/customer-intelligence ---
@router.get("/customer-intelligence")
def list_customer_intelligence_directory(
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """List customer accounts with live ticket, order, and refund summary counts."""
    customers = db.select("customers", columns="id,full_name,email,created_at", limit=200)
    tickets = db.select("tickets", columns="id,customer_id,status,category", limit=500)
    orders = db.select("orders", columns="id,customer_id,status", limit=500)
    refunds = db.select("refunds", columns="id,customer_id,status", limit=500)

    tkt_by_cust: dict[str, list[dict[str, object]]] = {}
    for t in tickets:
        tkt_by_cust.setdefault(str(t.get("customer_id") or ""), []).append(t)
    ord_cnt: dict[str, int] = {}
    for o in orders:
        cid = str(o.get("customer_id") or "")
        ord_cnt[cid] = ord_cnt.get(cid, 0) + 1
    ref_cnt: dict[str, int] = {}
    for r in refunds:
        cid = str(r.get("customer_id") or "")
        ref_cnt[cid] = ref_cnt.get(cid, 0) + 1

    directory = []
    for c in customers:
        cid = str(c["id"])
        ct = tkt_by_cust.get(cid, [])
        directory.append(
            {
                "id": cid,
                "full_name": c.get("full_name"),
                "email": c.get("email"),
                "ticket_count": len(ct),
                "order_count": ord_cnt.get(cid, 0),
                "refund_count": ref_cnt.get(cid, 0),
                "repeat_signal": len(ct) >= 2,
                "created_at": c.get("created_at"),
            }
        )
    directory.sort(key=lambda r: (r["ticket_count"], r["order_count"]), reverse=True)
    return {"customers": directory, "count": len(directory), "requested_by": admin.email}


@router.get("/customer-intelligence/me/preferences")
def my_customer_preferences(
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    return helpdesk_service.get_customer_privacy_preferences(db, customer.id)


@router.patch("/customer-intelligence/me/preferences")
def update_my_customer_preferences(
    payload: CustomerPrivacyUpdateRequest,
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    return helpdesk_service.update_customer_privacy_preferences(
        db,
        customer_id=customer.id,
        customer_email=customer.email,
        communication_preference=payload.communication_preference,
        retention_opt_out=payload.retention_opt_out,
    )


@router.get("/customer-intelligence/{customer_id}")
def get_customer_intelligence_admin(
    customer_id: str,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    customer = db.select_one("customers", columns="id,full_name,email", filters={"id": f"eq.{customer_id}"})
    if not customer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found.")
    mem = build_customer_memory_context(
        db,
        customer_id=customer_id,
        current_ticket_id="00000000-0000-0000-0000-000000000000",
        subject="",
        description="",
    )
    return {"customer": customer, "memory_context": mem, "requested_by": admin.email}


@router.patch("/customer-intelligence/{customer_id}/memory")
def patch_customer_intelligence_admin(
    customer_id: str,
    payload: CustomerMemoryUpdateRequest,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    return admin_update_customer_memory(customer_id=customer_id, payload=payload, admin=admin, db=db)


# --- /api/knowledge ---
@router.post("/knowledge/query")
def admin_knowledge_endpoint(
    payload: KnowledgeQueryRequest,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    return admin_query_knowledge_assistant(payload=payload, admin=admin, db=db)


@router.post("/knowledge/ask")
def customer_knowledge_endpoint(
    payload: KnowledgeQueryRequest,
    customer: AuthenticatedActor = Depends(get_current_customer),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Authenticated customer-safe RAG assistant endpoint (strictly excludes internal policies)."""
    from app.services.knowledge_assistant_service import answer_customer_question

    res = answer_customer_question(db, customer_id=customer.id, question=payload.query)
    safe_citations = [
        {
            "source_title": c.get("source_title"),
            "section": c.get("section"),
            "last_updated": c.get("last_updated"),
            "version": c.get("version", "v1.0"),
        }
        for c in (res.get("rag") or {}).get("citations", [])
    ]
    return {
        "reply": res["reply"],
        "citations": safe_citations,
        "evidence_sufficiency": (res.get("rag") or {}).get("evidence_sufficiency"),
    }


# --- /api/fraud-signals ---
@router.get("/fraud-signals")
def list_fraud_signals_endpoint(
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    return admin_list_risk_signals(admin=admin, db=db)


@router.patch("/fraud-signals/{ticket_id}/review")
def review_fraud_signal_endpoint(
    ticket_id: str,
    payload: FraudReviewUpdateRequest,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    return admin_review_fraud_signal(ticket_id=ticket_id, payload=payload, admin=admin, db=db)


# --- /api/ai-evaluation ---
@router.get("/ai-evaluation/dataset")
def eval_dataset_endpoint(
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    return admin_get_eval_dataset(admin=admin, db=db)


@router.post("/ai-evaluation/cases")
def eval_save_case_endpoint(
    payload: EvalCaseSaveRequest,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    return admin_save_eval_case(payload=payload, admin=admin, db=db)


@router.post("/ai-evaluation/run")
def eval_run_endpoint(
    payload: EvalLabRunRequest | None = None,
    admin: AuthenticatedActor = Depends(get_current_admin),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    return admin_run_eval_lab(payload=payload, admin=admin, db=db)

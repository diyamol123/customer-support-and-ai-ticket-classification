"""Intelligent AI Support Copilot Service (Innovation 4).

Generates evidence-grounded admin case summaries, verified backend record panels,
suggested next steps, and review-required customer reply drafts (strictly
separated from autonomous execution until an admin approves and sends).
"""

from typing import Any

from app.ai.gemini_client import GeminiClient, get_gemini_client
from app.core.security import AuthenticatedActor
from app.db.supabase_client import SupabaseClient
from app.orchestrator.event_logger import build_ai_event_payload, flush_ai_events
from app.orchestrator.workflow import transition_ticket_status
from app.services.intelligence_service import (
    build_customer_memory_context,
    compute_predictive_intelligence,
    compute_ticket_sla_state,
    evaluate_ticket_fraud_signals,
    get_sla_policy_config,
)
from app.services.knowledge_assistant_service import sanitize_customer_assistant_text
from app.services.rag_knowledge_service import retrieve_grounded_knowledge
from app.services.ticket_evidence import decode_message_evidence


def _safe_select(
    db: SupabaseClient,
    table: str,
    *,
    filters: dict[str, str] | None = None,
    order: str | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    try:
        return db.select(table, filters=filters, order=order, limit=limit)
    except Exception:
        return []


def build_ticket_copilot_brief(
    db: SupabaseClient,
    ticket_id: str,
    *,
    gemini: GeminiClient | None = None,
) -> dict[str, Any] | None:
    """Build an evidence-grounded AI Copilot brief for internal support specialists."""
    ticket = db.select_one("tickets", filters={"id": f"eq.{ticket_id}"})
    if not ticket:
        return None

    customer_id = ticket["customer_id"]
    summary = ticket.get("ai_summary") if isinstance(ticket.get("ai_summary"), dict) else {}
    cls_meta = summary.get("classification") if isinstance(summary.get("classification"), dict) else {}
    inv = summary.get("investigation_findings") if isinstance(summary.get("investigation_findings"), dict) else {}
    res = summary.get("resolution_result") if isinstance(summary.get("resolution_result"), dict) else {}

    # Live verified records for this ticket/customer
    target_payment_id = res.get("target_payment_id") or inv.get("target_payment_id") or ticket.get("payment_id")
    target_order_id = (
        res.get("updated_order_id")
        or res.get("recovered_order_id")
        or inv.get("target_order_id")
        or ticket.get("order_id")
    )
    payment = (
        db.select_one("payments", filters={"id": f"eq.{target_payment_id}"})
        if target_payment_id
        else None
    )
    order = (
        db.select_one("orders", filters={"id": f"eq.{target_order_id}"})
        if target_order_id
        else None
    )
    deliveries = (
        _safe_select(db, "deliveries", filters={"order_id": f"eq.{target_order_id}"}, limit=1)
        if target_order_id
        else []
    )
    delivery = deliveries[0] if deliveries else None
    refunds = (
        _safe_select(db, "refunds", filters={"payment_id": f"eq.{target_payment_id}"}, limit=5)
        if target_payment_id
        else []
    )
    refund = refunds[0] if refunds else None

    understanding = summary.get("understanding") if isinstance(summary.get("understanding"), dict) else {}
    raw_msgs = _safe_select(db, "ticket_messages", filters={"ticket_id": f"eq.{ticket_id}"}, order="created_at.asc")
    latest_customer_msg = ""
    for m in raw_msgs:
        if m.get("sender_type") == "customer":
            latest_customer_msg = decode_message_evidence(m.get("message"))["message"]

    # Ensure memory, SLA, predictive risk, fraud risk, and RAG citations are always populated
    sla_targets = get_sla_policy_config(db)
    customer_memory = summary.get("customer_memory") if isinstance(summary.get("customer_memory"), dict) else (
        build_customer_memory_context(
            db,
            customer_id=customer_id,
            current_ticket_id=ticket_id,
            subject=ticket.get("subject", ""),
            description=ticket.get("description", ""),
            category_hint=ticket.get("category"),
            order_id=target_order_id,
            payment_id=target_payment_id,
        )
    )
    predictive = summary.get("predictive_intelligence") if isinstance(summary.get("predictive_intelligence"), dict) else (
        compute_predictive_intelligence(
            db,
            ticket=ticket,
            understanding=understanding,
            classification={**cls_meta, "priority": ticket.get("priority", "medium")},
            customer_memory=customer_memory,
            sla_info=compute_ticket_sla_state(ticket, sla_targets),
        )
    )
    sla_state = compute_ticket_sla_state(
        ticket,
        sla_targets,
        ai_escalation_recommended=predictive.get("escalation_risk") in ("elevated", "high", "critical"),
    )
    fraud_signals = summary.get("fraud_signals") if isinstance(summary.get("fraud_signals"), dict) else (
        evaluate_ticket_fraud_signals(
            db,
            customer_id=customer_id,
            ticket=ticket,
            understanding=understanding,
            investigation_findings=inv,
        )
    )
    rag = retrieve_grounded_knowledge(
        db,
        f"{ticket.get('subject', '')} {ticket.get('description', '')} {latest_customer_msg}",
        include_internal=True,
        top_k=3,
    )

    confirmed_issue = str(inv.get("confirmed_issue") or "")
    pay_status = str((payment or {}).get("status") or ("not found" if target_payment_id is None else "unknown"))
    ord_status = (
        str(order.get("status"))
        if order
        else ("Not found for checkout reference" if confirmed_issue == "payment_captured_order_missing" else "Not linked")
    )
    ref_status = str((refund or {}).get("status") or "Not found")

    verified_evidence = {
        "confirmed_issue": confirmed_issue or "under_review",
        "payment_ref": (payment or {}).get("payment_ref"),
        "payment_status": pay_status,
        "payment_amount": (payment or {}).get("amount"),
        "order_number": (order or {}).get("order_number"),
        "order_status": ord_status,
        "delivery_tracking": (delivery or {}).get("tracking_number"),
        "delivery_status": (delivery or {}).get("status"),
        "refund_ref": (refund or {}).get("refund_ref"),
        "refund_status": ref_status,
        "conflicts_detected": bool(inv.get("conflicts_detected")),
        "policy_codes": summary.get("policy_codes") or [],
    }

    # Evidence-grounded case summary & next steps
    if confirmed_issue == "payment_captured_order_missing":
        case_summary = (
            f"Customer reports a missing order after payment. Backend verified payment "
            f"{(payment or {}).get('payment_ref', 'N/A')} (INR {(payment or {}).get('amount', 'N/A')}) succeeded "
            f"with no linked order record."
        )
        next_steps = [
            "Verify checkout processing events and confirm no delayed order was created.",
            "If refund is >= INR 500, decide between 'Approve Simulated Refund' or 'Recover Missing Order (Save Sale)' in Human Approval Queue.",
            "Confirm customer receives either verified tracking or simulated refund status.",
        ]
        default_reply = (
            f"We have verified your payment ({(payment or {}).get('payment_ref', 'on file')}) and confirmed no corresponding "
            "order was created yet. Our support team is finalizing either direct order recovery or your verified refund update."
        )
    elif confirmed_issue == "duplicate_payment_verified":
        case_summary = (
            f"Customer reported a duplicate charge. Verified multiple succeeded payments sharing checkout reference "
            f"{(payment or {}).get('checkout_ref', 'N/A')}."
        )
        next_steps = [
            "Verify only one order exists for the shared checkout reference.",
            "Confirm duplicate payment refund is completed or approved in Human Approval Queue.",
        ]
        default_reply = (
            "We confirmed a duplicate charge on your checkout reference and ensured only the single valid order remains active "
            "while your duplicate payment refund completes."
        )
    elif confirmed_issue.startswith("delivery_address_"):
        case_summary = (
            f"Customer requested a delivery address correction ({confirmed_issue}). "
            f"Target order: {(order or {}).get('order_number', 'needs customer order number')}."
        )
        next_steps = [
            "Verify order is still pre-dispatch (created/confirmed/packed) before editing shipping_address.",
            "Do NOT trigger a financial refund for address mistakes.",
            "Coordinate directly with Zendora Express if already shipped.",
        ]
        default_reply = (
            f"We are handling your delivery address update for order {(order or {}).get('order_number', 'on your account')} "
            "directly (no refund needed) and will ensure Zendora Express reflects the verified shipping destination."
        )
    elif confirmed_issue == "delivery_delay_verified":
        case_summary = (
            f"Verified shipment {(delivery or {}).get('tracking_number', '')} is delayed "
            f"at {(delivery or {}).get('current_hub') or 'transit hub'} ({(delivery or {}).get('delay_reason') or 'carrier delay'})."
        )
        next_steps = [
            "Share current hub & tracking number with customer.",
            "Escalate to logistics desk if delay exceeds 72 hours per POL-DEL-01.",
        ]
        default_reply = (
            f"We checked shipment {(delivery or {}).get('tracking_number', '')}: it is currently held at "
            f"{(delivery or {}).get('current_hub') or 'our transit hub'} due to a carrier delay, and our logistics team is prioritizing dispatch."
        )
    else:
        case_summary = (
            f"Ticket '{ticket.get('subject')}' is classified under {ticket.get('category') or 'general support'} "
            f"(confidence {cls_meta.get('confidence', 'N/A')}). "
            + ("Records contain conflicting/insufficient evidence requiring specialist review." if inv.get("conflicts_detected") or not inv.get("evidence_sufficient") else "")
        ).strip()
        next_steps = [
            "Inspect Customer Submitted Evidence (UTR / screenshot) alongside Orders & Payments.",
            "Escalate or request missing order/payment reference if records conflict.",
        ]
        if fraud_signals.get("requires_human_review"):
            next_steps.append("Review flagged risk indicators carefully before approving any payout.")
        default_reply = (
            f"Thank you for your patience on ticket {ticket.get('ticket_number')}. "
            "Our support specialist is checking your transaction and order records and will share a verified update shortly."
        )

    if fraud_signals.get("requires_human_review") and "Review flagged risk indicators" not in " ".join(next_steps):
        next_steps.append("Review neutral risk indicators in the Risk panel prior to refund release.")
    if cls_meta.get("needs_low_confidence_review"):
        next_steps.append("Confirm primary/secondary classification labels (flagged low confidence).")

    # Optional Gemini polish strictly grounded in verified DB facts
    llm_used = False
    llm_client = gemini or get_gemini_client()
    if llm_client.is_configured:
        llm_out = llm_client.generate_json(
            system_instruction=(
                "You are Zendora's Internal AI Support Copilot assisting a human agent. "
                "ONLY cite facts present in verified_evidence. Return JSON with keys: "
                "case_summary (str), suggested_next_steps (array of max 4 strings), "
                "suggested_customer_reply (str, customer-safe: NEVER include policy codes like POL-*, SQL tables, or agent names)."
            ),
            user_prompt=(
                f"Ticket subject: {ticket.get('subject')}\n"
                f"Customer message: {ticket.get('description')}\n"
                f"Verified evidence: {verified_evidence}\n"
                f"RAG citations: {rag.get('citations')}\n"
                f"Customer memory: prior={customer_memory.get('prior_ticket_count')}, repeat={customer_memory.get('repeat_issue_detected')}"
            ),
        )
        if llm_out:
            llm_used = True
            if isinstance(llm_out.get("case_summary"), str) and llm_out["case_summary"].strip():
                case_summary = llm_out["case_summary"].strip()[:400]
            if isinstance(llm_out.get("suggested_next_steps"), list):
                cleaned_steps = [str(s).strip() for s in llm_out["suggested_next_steps"] if str(s).strip()]
                if cleaned_steps:
                    next_steps = cleaned_steps[:4]
            if isinstance(llm_out.get("suggested_customer_reply"), str) and llm_out["suggested_customer_reply"].strip():
                default_reply = llm_out["suggested_customer_reply"].strip()

    safe_reply_draft = sanitize_customer_assistant_text(default_reply)

    # Module 4: customer history summary, previous similar incidents, follow-up questions & explicit evidence separation
    recent_t_list = customer_memory.get("recent_tickets") or []
    customer_history_summary = (
        f"Account has {customer_memory.get('prior_ticket_count', 0)} prior ticket(s)"
        + (
            f"; repeat issue detected ({customer_memory.get('matching_prior_count', 0)} similar)."
            if customer_memory.get("repeat_issue_detected")
            else "."
        )
        + (
            f" Prior refunds recorded: {len(customer_memory.get('previous_resolutions') or [])}."
            if customer_memory.get("previous_resolutions")
            else ""
        )
    )

    all_incidents = _safe_select(db, "incidents", order="detected_at.desc", limit=20)
    ticket_cat = str(ticket.get("category") or "").lower()
    similar_incidents = [
        {
            "id": inc["id"],
            "incident_code": inc["incident_code"],
            "incident_type": inc["incident_type"],
            "severity": inc["severity"],
            "status": inc["status"],
            "verified_cause": inc.get("verified_cause"),
        }
        for inc in all_incidents
        if (
            (ticket.get("incident_id") and inc["id"] == ticket.get("incident_id"))
            or (ticket_cat in ("order_creation", "payment") and "order" in str(inc.get("incident_type") or ""))
            or (ticket_cat == "duplicate_payment" and "duplicate" in str(inc.get("incident_type") or ""))
            or (ticket_cat == "delivery" and "delivery" in str(inc.get("incident_type") or ""))
        )
    ][:4]

    suggested_followups: list[str] = []
    if not target_payment_id and ticket_cat in ("payment", "order_creation", "duplicate_payment", "refund"):
        suggested_followups.append("Could you share your Payment Ref (ZND-PAY-...) or UPI UTR number for exact verification?")
    if confirmed_issue == "delivery_address_needs_details":
        suggested_followups.append("Please confirm the Order Number (ZND-ORD-...) and complete delivery address with pincode.")
    if not suggested_followups:
        suggested_followups.append("Has this issue recurred after your most recent checkout or delivery update?")

    verified_facts_list: list[str] = [
        f"Payment: {verified_evidence['payment_ref'] or 'none'} ({verified_evidence['payment_status']})",
        f"Order: {verified_evidence['order_number'] or 'none'} ({verified_evidence['order_status']})",
        f"Refund: {verified_evidence['refund_ref'] or 'none'} ({verified_evidence['refund_status']})",
    ]
    if verified_evidence["delivery_tracking"]:
        verified_facts_list.append(
            f"Delivery: {verified_evidence['delivery_tracking']} ({verified_evidence['delivery_status']})"
        )

    customer_statements = [
        f"Subject claimed: {ticket.get('subject', '')}",
        f"Latest message: {latest_customer_msg or ticket.get('description', '')}"[:240],
    ]
    actions_requiring_approval: list[str] = []
    if refund and refund.get("status") == "pending_approval":
        actions_requiring_approval.append(
            f"Refund {refund.get('refund_ref')} >= INR 500 requires Human Approval Queue review (or Save-Sale recovery)."
        )
    if fraud_signals.get("requires_human_review"):
        actions_requiring_approval.append("Risk indicator review required before releasing funds.")
    actions_requiring_approval.append("Sending the reviewed Copilot draft reply requires explicit human click.")

    return {
        "ticket_id": ticket_id,
        "ticket_number": ticket["ticket_number"],
        "case_summary": case_summary,
        "customer_history_summary": customer_history_summary,
        "verified_evidence": verified_evidence,
        "evidence_breakdown": {
            "verified_database_facts": verified_facts_list,
            "customer_statements": customer_statements,
            "ai_recommendations": next_steps,
            "actions_requiring_approval": actions_requiring_approval,
        },
        "previous_similar_incidents": similar_incidents,
        "suggested_followup_questions": suggested_followups,
        "suggested_next_steps": next_steps,
        "suggested_customer_reply": safe_reply_draft,
        "requires_agent_review": True,
        "execution_status": "advisory_draft_only",
        "llm_used": llm_used,
        "predictive_intelligence": predictive,
        "sla": sla_state,
        "customer_memory": customer_memory,
        "fraud_signals": fraud_signals,
        "rag": rag,
    }


def send_copilot_reviewed_reply(
    db: SupabaseClient,
    *,
    ticket_id: str,
    admin: AuthenticatedActor,
    reply_text: str,
    next_status: str | None = None,
) -> dict[str, Any]:
    """Persist an admin-reviewed Copilot reply to the customer thread and audit timeline."""
    ticket = db.select_one("tickets", filters={"id": f"eq.{ticket_id}"})
    if not ticket:
        raise ValueError(f"Ticket {ticket_id} not found.")

    clean_reply = sanitize_customer_assistant_text(reply_text.strip())
    if not clean_reply:
        raise ValueError("Reviewed reply text cannot be empty.")

    target_status = next_status or ticket["status"]
    db.insert(
        "ticket_messages",
        {
            "ticket_id": ticket_id,
            "sender_type": "admin",
            "message": clean_reply,
            "is_customer_visible": True,
        },
    )
    if target_status == ticket["status"]:
        updated_rows = db.update(
            "tickets",
            {"id": f"eq.{ticket_id}"},
            {"customer_safe_reply": clean_reply},
        )
        updated = updated_rows[0] if updated_rows else {**ticket, "customer_safe_reply": clean_reply}
    else:
        updated = transition_ticket_status(
            db,
            ticket,
            target_status,  # type: ignore[arg-type]
            customer_safe_status=ticket.get("customer_safe_status"),
            customer_safe_reply=clean_reply,
            append_support_message=False,
        )

    summary = ticket.get("ai_summary") if isinstance(ticket.get("ai_summary"), dict) else {}
    run_id = str(summary.get("orchestrator_run_id") or ticket_id)
    try:
        flush_ai_events(
            db,
            [
                build_ai_event_payload(
                    orchestrator_run_id=run_id,
                    ticket_id=ticket_id,
                    agent_name="orchestrator",
                    operation="copilot_reviewed_reply_sent",
                    input_summary=f"Reviewed & approved by {admin.email}",
                    findings=f"Support agent sent reviewed Copilot reply ({len(clean_reply)} chars).",
                    decision=f"admin_reply_sent|status:{updated['status']}",
                    action_attempted="send_copilot_reviewed_reply",
                    action_result="sent_to_customer",
                    human_handover=True,
                )
            ],
        )
    except Exception:
        pass

    return {
        "ticket": updated,
        "sent_reply": clean_reply,
        "sent_by": admin.email,
    }

"""Zendora's single AI Orchestrator controlling the 6 functional AI agents."""

from typing import Any, Sequence
import uuid

from app.agents.registry import get_functional_agents
from app.db.supabase_client import SupabaseClient
from app.orchestrator.contracts import (
    AgentHandler,
    AgentStepResult,
    OrchestratorContext,
)
from app.orchestrator.event_logger import (
    build_ai_event_payload,
    flush_ai_events,
    log_ai_event,
)
from app.orchestrator.workflow import transition_ticket_status
from app.services.clustering_service import cluster_single_ticket


class ZendoraOrchestrator:
    """Single Orchestrator managing ticket workflow, 6 agents, retries, and escalation."""

    def __init__(self, agents: Sequence[AgentHandler] | None = None, max_retries: int = 2):
        self.agents = (
            list(agents) if agents is not None else get_functional_agents(execute_mutations=True)
        )
        if len(self.agents) != 6:
            raise ValueError(
                f"ZendoraOrchestrator requires exactly 6 functional agents, got {len(self.agents)}."
            )
        self.max_retries = max_retries

    def _determine_final_outcome(
        self, ctx: OrchestratorContext
    ) -> tuple[str, str, str | None, bool]:
        """Determine truthful customer-safe status and reply from verified backend results."""
        res = ctx.resolution_result
        val = ctx.validation_result
        plan = res.get("plan", "")
        val_outcome = val.get("outcome")
        ticket_number = ctx.ticket.get("ticket_number", "")
        payment_ref = res.get("target_payment_ref") or "your payment"
        refund_ref = res.get("executed_refund_ref") or ""
        amt = res.get("refund_amount")
        amt_str = (
            f"₹{int(amt)}"
            if isinstance(amt, (int, float)) and float(amt).is_integer()
            else f"₹{float(amt):.2f}"
            if isinstance(amt, (int, float))
            else ""
        )

        if plan == "auto_refund_executed":
            if val_outcome == "VERIFIED":
                return (
                    "resolved",
                    f"Your issue has been resolved. Your eligible refund of {amt_str} has been verified.",
                    (
                        f"Good news! We verified payment {payment_ref} and completed your simulated "
                        f"refund of {amt_str} (Refund Ref: {refund_ref}). Independent verification "
                        f"confirmed your refund is complete for ticket {ticket_number}."
                    ),
                    True,
                )
            return (
                "escalated",
                "Your issue has been escalated to a support specialist.",
                (
                    f"Your request under ticket {ticket_number} has been routed to a Zendora "
                    "support specialist for verification."
                ),
                True,
            )

        if plan == "duplicate_refund_prevented":
            return (
                "resolved" if val_outcome == "VERIFIED" else "in_progress",
                f"Your refund ({refund_ref}) is already recorded on your account.",
                (
                    f"We checked payment {payment_ref} and confirmed simulated refund {refund_ref} "
                    f"for {amt_str} is already recorded (no duplicate action was taken)."
                ),
                True,
            )

        if plan == "human_approval_created":
            return (
                "pending_approval",
                "Your refund request is awaiting final approval.",
                (
                    f"We verified your payment ({payment_ref}) for {amt_str}. "
                    "Your refund request has been submitted for final approval by our support team, "
                    "and we will update you as soon as it is reviewed."
                ),
                True,
            )

        if plan == "provide_delivery_delay_update" and val_outcome == "VERIFIED":
            d = res.get("delivery") or {}
            trk = d.get("tracking_number", "your shipment")
            hub = d.get("current_hub") or "transit hub"
            delay_reason = d.get("delay_reason") or "carrier transit delay"
            return (
                "resolved",
                "We checked your shipment and shared the latest delivery status.",
                (
                    f"We checked your shipment ({trk}). Current status: delayed at {hub} "
                    f"({delay_reason}). You can view live tracking updates anytime on your Orders page."
                ),
                True,
            )

        if plan == "provide_existing_refund_status":
            r = res.get("existing_refund") or {}
            r_ref = r.get("refund_ref") or refund_ref or "your refund"
            r_status = r.get("status", "pending")
            r_amt = r.get("amount")
            r_amt_str = f"₹{int(r_amt)}" if isinstance(r_amt, (int, float)) and float(r_amt).is_integer() else ""
            return (
                "resolved" if r_status == "completed" else "in_progress",
                f"Your simulated refund ({r_ref}) is currently {r_status}.",
                (
                    f"We checked your simulated refund {r_ref}"
                    f"{f' for {r_amt_str}' if r_amt_str else ''}. "
                    f"Its current status is: {r_status}."
                ),
                True,
            )

        if plan == "provide_order_verification_status" and val_outcome == "VERIFIED":
            ord_num = ctx.investigation_findings.get("target_order_number") or "your order"
            return (
                "resolved",
                f"We verified your order ({ord_num}) in our system.",
                (
                    f"We checked your account records and confirmed order {ord_num} is already "
                    "recorded normally. You can view full details anytime on your Orders page."
                ),
                True,
            )

        if plan == "update_delivery_address" and val_outcome == "VERIFIED":
            ord_num = res.get("updated_order_number") or "your order"
            new_addr = res.get("updated_shipping_address") or ""
            return (
                "resolved",
                f"Delivery address updated for order {ord_num}.",
                (
                    f"We updated the delivery address for order {ord_num} to: {new_addr} "
                    "(no refund was needed or issued). You can check the updated address anytime on your Orders page."
                ),
                True,
            )

        if plan == "provide_delivery_address_guidance":
            subcase = res.get("address_subcase")
            ord_num = res.get("target_order_number")
            ord_status = res.get("target_order_status")
            new_addr = res.get("new_shipping_address")
            if subcase == "delivery_address_already_dispatched" and ord_num:
                return (
                    "escalated",
                    f"Your delivery address request for order {ord_num} has been assigned to a delivery specialist.",
                    (
                        f"Order {ord_num} is already {ord_status}, so it cannot be edited automatically online. "
                        "We've forwarded your address-change request to our delivery team to assist with courier coordination "
                        "(no refund issued)."
                        + (
                            ""
                            if new_addr
                            else " Please reply here with your new delivery address so our team can proceed right away."
                        )
                    ),
                    True,
                )
            if subcase == "delivery_address_already_delivered" and ord_num:
                return (
                    "resolved",
                    f"Order {ord_num} has already been delivered.",
                    (
                        f"Order {ord_num} is already marked {ord_status}, so its delivery address cannot be changed "
                        "(no refund is needed). For your next purchase, you can enter your new shipping address directly at Checkout."
                    ),
                    True,
                )
            if ord_num:
                return (
                    "awaiting_customer",
                    f"Please reply with your new delivery address for order {ord_num}.",
                    (
                        f"No refund is needed for a delivery address mistake — we can change the delivery address "
                        f"directly on your order {ord_num} before dispatch. Please reply here with your **new full delivery address** "
                        "and we will update it right away!"
                    ),
                    True,
                )
            return (
                "awaiting_customer",
                "Please share your new delivery address so we can update an active order.",
                (
                    "No refund is needed for a delivery address mistake — we update the shipping address directly on "
                    "pre-dispatch orders (`created`, `confirmed`, `packed`). Please reply here with your **Order Number (`ZND-ORD-...`)** "
                    "and your **new full delivery address**, and we will update it right away."
                ),
                True,
            )

        if plan == "answer_knowledge_inquiry" and val_outcome == "VERIFIED":
            assistant_reply = str(res.get("assistant_reply") or "").strip()
            return (
                "resolved",
                "Here is the information you requested.",
                assistant_reply,
                True,
            )

        return (
            ctx.final_ticket_status,
            ctx.customer_safe_status,
            ctx.customer_safe_reply,
            False,
        )

    def _apply_context_updates(
        self, ctx: OrchestratorContext, result: AgentStepResult
    ) -> None:
        for key, value in result.context_updates.items():
            if hasattr(ctx, key):
                setattr(ctx, key, value)
        if result.action_attempted:
            ctx.action_attempted = True

    def _run_agent_with_retry(
        self,
        db: SupabaseClient,
        ctx: OrchestratorContext,
        agent: AgentHandler,
        event_buffer: list[dict[str, Any]],
    ) -> AgentStepResult:
        """Execute a single agent with bounded retries and buffered failure logging."""
        attempts = 0
        last_error: str | None = None

        while attempts <= ctx.max_retries:
            attempts += 1
            try:
                result = agent.run(db, ctx)
            except Exception as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                will_retry = attempts <= ctx.max_retries
                if will_retry:
                    ctx.retry_count += 1
                event_buffer.append(
                    build_ai_event_payload(
                        orchestrator_run_id=ctx.orchestrator_run_id,
                        ticket_id=ctx.ticket["id"],
                        agent_name=agent.agent_name,
                        operation="agent_execution_error",
                        input_summary=f"Attempt {attempts}/{ctx.max_retries + 1}",
                        findings=last_error,
                        decision="retry_scheduled" if will_retry else "escalate_after_retries",
                        action_result="exception",
                        human_handover=not will_retry,
                    )
                )
                if not will_retry:
                    return AgentStepResult(
                        agent_name=agent.agent_name,
                        operation="agent_execution_failed",
                        success=False,
                        findings=last_error,
                        decision="escalate_to_human",
                        needs_escalation=True,
                        escalation_reason=f"{agent.agent_name} failed after {attempts} attempts: {last_error}",
                        human_handover=True,
                    )
                continue

            if not result.success and result.retryable and attempts <= ctx.max_retries:
                ctx.retry_count += 1
                event_buffer.append(
                    build_ai_event_payload(
                        orchestrator_run_id=ctx.orchestrator_run_id,
                        ticket_id=ctx.ticket["id"],
                        agent_name=result.agent_name,
                        operation=result.operation,
                        input_summary=result.input_summary,
                        findings=result.findings,
                        decision="retry_scheduled",
                        action_result="retryable_failure",
                    )
                )
                continue

            event_buffer.append(
                build_ai_event_payload(
                    orchestrator_run_id=ctx.orchestrator_run_id,
                    ticket_id=ctx.ticket["id"],
                    agent_name=result.agent_name,
                    operation=result.operation,
                    input_summary=result.input_summary,
                    tool_invoked=result.tool_invoked,
                    retrieved_record_refs=result.retrieved_record_refs,
                    evidence=result.evidence,
                    findings=result.findings,
                    decision=result.decision,
                    action_attempted=result.action_attempted,
                    action_result=result.action_result,
                    validation_outcome=result.validation_outcome,
                    human_handover=result.human_handover,
                )
            )
            return result

        return AgentStepResult(
            agent_name=agent.agent_name,
            operation="agent_exhausted_retries",
            success=False,
            findings=last_error or "Unknown failure",
            decision="escalate_to_human",
            needs_escalation=True,
            escalation_reason=last_error or "Retry limit exhausted",
            human_handover=True,
        )

    def process_ticket(
        self,
        db: SupabaseClient,
        ticket_id: str,
        *,
        ticket_obj: dict[str, Any] | None = None,
        trigger_source: str = "customer_ticket",
        force_rerun: bool = False,
    ) -> dict[str, Any]:
        """Run the end-to-end 6-agent workflow on a persistent support ticket."""
        ticket = ticket_obj or db.select_one("tickets", filters={"id": f"eq.{ticket_id}"})
        if not ticket:
            raise ValueError(f"Ticket {ticket_id} not found.")

        run_id = str(uuid.uuid4())

        # Prevent duplicate execution on completed/closed or active tickets unless explicitly forced
        if ticket["status"] in ("resolved", "closed") or (
            ticket["status"] == "in_progress" and not force_rerun
        ):
            log_ai_event(
                db,
                orchestrator_run_id=run_id,
                ticket_id=ticket_id,
                agent_name="orchestrator",
                operation="duplicate_execution_prevented",
                input_summary=f"Ticket {ticket['ticket_number']} status={ticket['status']}",
                findings="Skipped orchestration to prevent duplicate actions on an active or finished ticket.",
                decision="skipped_duplicate_run",
            )
            return {
                "orchestrator_run_id": run_id,
                "status": "skipped_duplicate",
                "ticket": ticket,
            }

        ctx = OrchestratorContext(
            orchestrator_run_id=run_id,
            ticket=ticket,
            customer_id=ticket["customer_id"],
            trigger_source=trigger_source,
            max_retries=self.max_retries,
        )
        event_buffer: list[dict[str, Any]] = [
            build_ai_event_payload(
                orchestrator_run_id=run_id,
                ticket_id=ticket_id,
                agent_name="orchestrator",
                operation="orchestration_started",
                input_summary=f"Ticket {ticket['ticket_number']} ({trigger_source})",
                decision="begin_six_agent_pipeline",
            )
        ]

        try:
            if ticket["status"] != "in_progress":
                ticket = transition_ticket_status(
                    db,
                    ticket,
                    "in_progress",
                    customer_safe_status="Your issue is being reviewed.",
                )
                ctx.ticket = ticket

            for agent in self.agents:
                step_result = self._run_agent_with_retry(db, ctx, agent, event_buffer)
                self._apply_context_updates(ctx, step_result)
                if step_result.agent_name == "investigation_agent":
                    from app.agents.classification_agent import (
                        reclassify_from_investigation_evidence,
                    )

                    reclassify_from_investigation_evidence(db, ctx, event_buffer)

                if step_result.needs_escalation or not step_result.success:
                    ctx.escalated = True
                    ctx.escalation_reason = (
                        step_result.escalation_reason
                        or step_result.findings
                        or "Requires specialist review"
                    )
                    ctx.final_ticket_status = "escalated"
                    ctx.customer_safe_status = (
                        "Your issue has been escalated to a support specialist."
                    )
                    ctx.customer_safe_reply = (
                        f"Your request under ticket {ticket['ticket_number']} has been "
                        "routed to a Zendora support specialist for review. We will update you shortly."
                    )
                    event_buffer.append(
                        build_ai_event_payload(
                            orchestrator_run_id=run_id,
                            ticket_id=ticket_id,
                            agent_name="orchestrator",
                            operation="human_escalation_triggered",
                            findings=ctx.escalation_reason,
                            decision="escalate_to_human",
                            human_handover=True,
                        )
                    )
                    updated_ticket = transition_ticket_status(
                        db,
                        ctx.ticket,
                        "escalated",
                        customer_safe_status=ctx.customer_safe_status,
                        customer_safe_reply=ctx.customer_safe_reply,
                        internal_fields={
                            "ai_summary": {
                                "orchestrator_run_id": run_id,
                                "escalated": True,
                                "escalation_reason": ctx.escalation_reason,
                                "retry_count": ctx.retry_count,
                            }
                        },
                        append_support_message=True,
                    )
                    try:
                        cluster_single_ticket(
                            db,
                            updated_ticket,
                            orchestrator_run_id=run_id,
                            category_hint=ctx.classification.get("category"),
                            event_buffer=event_buffer,
                        )
                    except Exception:
                        pass
                    return {
                        "orchestrator_run_id": run_id,
                        "status": "escalated",
                        "retry_count": ctx.retry_count,
                        "ticket": updated_ticket,
                    }

            final_status, safe_status, safe_reply, append_msg = self._determine_final_outcome(
                ctx
            )
            ai_summary = {
                "orchestrator_run_id": run_id,
                "understanding": ctx.understanding,
                "classification": ctx.classification,
                "policy_codes": [p.get("policy_code") for p in ctx.policy_evidence],
                "investigation_findings": ctx.investigation_findings,
                "resolution_result": ctx.resolution_result,
                "validation_result": ctx.validation_result,
                "retry_count": ctx.retry_count,
            }
            resolved_order_link = (
                ctx.resolution_result.get("updated_order_id")
                or ctx.resolution_result.get("recovered_order_id")
                or ctx.investigation_findings.get("target_order_id")
            )
            internal_updates: dict[str, Any] = {
                "category": ctx.classification.get("category"),
                "department": ctx.classification.get("department"),
                "priority": ctx.classification.get("priority", "medium"),
                "urgency": ctx.classification.get("urgency", "normal"),
                "frustration_score": ctx.understanding.get("frustration_score"),
                "frustration_signals": ctx.understanding.get("frustration_signals", []),
                "ai_summary": ai_summary,
            }
            if resolved_order_link and not ctx.ticket.get("order_id"):
                internal_updates["order_id"] = resolved_order_link
            updated_ticket = transition_ticket_status(
                db,
                ctx.ticket,
                final_status,
                customer_safe_status=safe_status,
                customer_safe_reply=safe_reply,
                internal_fields=internal_updates,
                append_support_message=append_msg,
            )
            if ctx.resolution_result.get("plan") != "answer_knowledge_inquiry":
                try:
                    cluster_single_ticket(
                        db,
                        updated_ticket,
                        orchestrator_run_id=run_id,
                        category_hint=ctx.classification.get("category"),
                        event_buffer=event_buffer,
                    )
                except Exception:
                    pass
            event_buffer.append(
                build_ai_event_payload(
                    orchestrator_run_id=run_id,
                    ticket_id=ticket_id,
                    agent_name="orchestrator",
                    operation="orchestration_completed",
                    findings=f"Pipeline finished with ticket status={final_status}",
                    decision=f"ticket_status:{final_status}",
                    validation_outcome=ctx.validation_result.get("outcome"),
                )
            )
            return {
                "orchestrator_run_id": run_id,
                "status": final_status,
                "retry_count": ctx.retry_count,
                "ticket": updated_ticket,
            }
        finally:
            try:
                flush_ai_events(db, event_buffer)
            except Exception:
                pass

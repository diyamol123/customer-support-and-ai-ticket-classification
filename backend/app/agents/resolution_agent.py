"""Agent 5 — Resolution Agent.

Evaluates Investigation Agent evidence against Zendora policies and the strict
INR 500 threshold:
- Verified eligible refund strictly below INR 500 -> executes idempotent simulated refund.
- Verified eligible refund INR 500 or above -> creates Human Approval Queue request.
- Uncertain or conflicting records -> escalates to human regardless of amount.
"""

from typing import Any

from app.agents.tools import tool_get_auto_refund_limit
from app.ai.gemini_client import GeminiClient
from app.db.supabase_client import SupabaseClient
from app.orchestrator.contracts import AgentStepResult, OrchestratorContext
from app.services.resolution_service import (
    create_human_approval_request,
    execute_automatic_mock_refund,
)


class ResolutionAgent:
    """Determines and executes policy-authorized resolutions within safety limits."""

    agent_name = "resolution_agent"

    def __init__(
        self,
        execute_mutations: bool = True,
        gemini: GeminiClient | None = None,
    ):
        self.execute_mutations = execute_mutations
        self._gemini = gemini

    def run(self, db: SupabaseClient, ctx: OrchestratorContext) -> AgentStepResult:
        inv = ctx.investigation_findings
        auto_refund_limit = tool_get_auto_refund_limit(db)

        confirmed_issue = inv.get("confirmed_issue", "insufficient_evidence")
        evidence_sufficient = bool(inv.get("evidence_sufficient"))
        conflicts_detected = bool(inv.get("conflicts_detected"))
        eligible_for_refund = bool(inv.get("eligible_for_refund"))
        amount = inv.get("recommended_refund_amount")
        target_payment_id = inv.get("target_payment_id")
        target_payment_ref = inv.get("target_payment_ref")

        resolution: dict[str, Any] = {
            "auto_refund_limit": auto_refund_limit,
            "target_payment_id": target_payment_id,
            "target_payment_ref": target_payment_ref,
            "refund_amount": amount,
            "executed_refund_id": None,
            "executed_refund_ref": None,
            "approval_request_id": None,
            "duplicate_prevented": False,
        }

        # Pending/initiated payment must NEVER be treated as succeeded or recovered
        if confirmed_issue == "payment_pending_unconfirmed":
            resolution["plan"] = "escalate_pending_payment"
            resolution["policy_code"] = "POL-PAY-01"
            return AgentStepResult(
                agent_name=self.agent_name,
                operation="hold_pending_payment",
                input_summary=f"Payment {target_payment_ref or 'pending'} is unconfirmed",
                tool_invoked="tool_get_auto_refund_limit",
                retrieved_record_refs=[target_payment_ref] if target_payment_ref else [],
                evidence=resolution,
                findings=(
                    f"Payment {target_payment_ref or ''} is still pending/unconfirmed; "
                    "holding order creation and refund until confirmation completes."
                ),
                decision="escalate_pending_payment",
                needs_escalation=True,
                escalation_reason="Payment is pending and awaiting confirmation.",
                human_handover=True,
                context_updates={"resolution_result": resolution},
            )

        # Safety check: uncertain or conflicting records always escalate regardless of amount
        if conflicts_detected or not evidence_sufficient:
            resolution["plan"] = "escalate_uncertain_case"
            resolution["policy_code"] = "POL-ESC-01"
            return AgentStepResult(
                agent_name=self.agent_name,
                operation="evaluate_resolution_policy",
                input_summary=f"Issue={confirmed_issue}, evidence_sufficient={evidence_sufficient}",
                tool_invoked="tool_get_auto_refund_limit",
                evidence=resolution,
                findings="Records are insufficient or conflicting; escalating for human review per POL-ESC-01.",
                decision="escalate_uncertain",
                needs_escalation=True,
                escalation_reason="; ".join(
                    inv.get("notes") or ["Insufficient or conflicting evidence"]
                ),
                human_handover=True,
                context_updates={"resolution_result": resolution},
            )

        if confirmed_issue.startswith("delivery_address_"):
            target_order_id = inv.get("target_order_id")
            target_order_number = inv.get("target_order_number")
            target_order_status = inv.get("target_order_status")
            new_addr = inv.get("new_shipping_address")
            prev_addr = inv.get("target_shipping_address")

            if (
                confirmed_issue == "delivery_address_update_eligible"
                and target_order_id
                and new_addr
            ):
                if self.execute_mutations:
                    db.update(
                        "orders",
                        filters={
                            "id": f"eq.{target_order_id}",
                            "customer_id": f"eq.{ctx.customer_id}",
                        },
                        payload={"shipping_address": new_addr},
                    )
                resolution["plan"] = "update_delivery_address"
                resolution["policy_code"] = "POL-DEL-01"
                resolution["updated_order_id"] = target_order_id
                resolution["updated_order_number"] = target_order_number
                resolution["updated_shipping_address"] = new_addr
                resolution["previous_shipping_address"] = prev_addr
                return AgentStepResult(
                    agent_name=self.agent_name,
                    operation="update_order_delivery_address",
                    input_summary=f"Order {target_order_number} address change",
                    tool_invoked="update_order_shipping_address",
                    retrieved_record_refs=[target_order_number] if target_order_number else [],
                    evidence=resolution,
                    findings=(
                        f"Updated shipping address on pre-dispatch order {target_order_number} "
                        f"to '{new_addr}' instead of refunding."
                    ),
                    decision="delivery_address_updated",
                    action_attempted="update_order_shipping_address",
                    action_result="updated",
                    context_updates={"resolution_result": resolution},
                )

            resolution["plan"] = "provide_delivery_address_guidance"
            resolution["policy_code"] = "POL-DEL-01"
            resolution["address_subcase"] = confirmed_issue
            resolution["target_order_id"] = target_order_id
            resolution["target_order_number"] = target_order_number
            resolution["target_order_status"] = target_order_status
            resolution["new_shipping_address"] = new_addr
            return AgentStepResult(
                agent_name=self.agent_name,
                operation="prepare_delivery_address_guidance",
                input_summary=f"Address update guidance ({confirmed_issue})",
                retrieved_record_refs=[target_order_number] if target_order_number else [],
                evidence=resolution,
                findings=(
                    f"Handled delivery address change request ({confirmed_issue}) without triggering a refund."
                ),
                decision=confirmed_issue,
                human_handover=(confirmed_issue == "delivery_address_already_dispatched"),
                context_updates={"resolution_result": resolution},
            )

        is_proactive_silent = str(ctx.trigger_source or "").startswith("proactive_silent:")
        if (
            not is_proactive_silent
            and confirmed_issue == "payment_captured_order_missing"
            and inv.get("recovery_eligible") is True
            and target_payment_id
            and self.execute_mutations
        ):
            from app.services.reconciliation_service import recover_order_for_payment

            rec_res = recover_order_for_payment(
                db,
                payment_id=target_payment_id,
                initiated_by=f"orchestrator:{ctx.ticket['ticket_number']}",
                expected_customer_id=ctx.customer_id,
                ticket_id=ctx.ticket.get("id"),
                orchestrator_run_id=ctx.orchestrator_run_id,
            )
            if rec_res.get("ok") and rec_res.get("order"):
                rec_ord = rec_res["order"]
                rec_del = rec_res.get("delivery") or {}
                resolution["plan"] = "order_recovered_auto"
                resolution["policy_code"] = "POL-PAY-01"
                resolution["recovered_order_id"] = rec_ord["id"]
                resolution["recovered_order_number"] = rec_ord["order_number"]
                resolution["recovered_tracking_number"] = rec_del.get("tracking_number")
                refs = [
                    r
                    for r in (target_payment_ref, rec_ord.get("order_number"), rec_del.get("tracking_number"))
                    if r
                ]
                return AgentStepResult(
                    agent_name=self.agent_name,
                    operation="recover_missing_order_idempotent",
                    input_summary=f"Captured payment {target_payment_ref} -> {rec_ord['order_number']}",
                    tool_invoked="reconciliation_service.recover_order_for_payment",
                    retrieved_record_refs=refs,
                    evidence=resolution,
                    findings=(
                        f"Safely recovered order {rec_ord['order_number']} from verified checkout snapshot "
                        f"for payment {target_payment_ref}."
                    ),
                    decision="order_recovered_auto",
                    action_attempted="recover_order_for_payment",
                    action_result="order_confirmed",
                    context_updates={"resolution_result": resolution},
                )

        if eligible_for_refund and isinstance(amount, (int, float)) and target_payment_id:
            # Re-verify original payment row and policy alignment before any action
            payment = db.select_one("payments", filters={"id": f"eq.{target_payment_id}"})
            if (
                not payment
                or payment.get("status") != "succeeded"
                or float(amount) <= 0
                or float(amount) > float(payment["amount"])
            ):
                resolution["plan"] = "escalate_uncertain_case"
                resolution["policy_code"] = "POL-ESC-01"
                return AgentStepResult(
                    agent_name=self.agent_name,
                    operation="safety_check_failed",
                    findings="Payment eligibility check failed or amount mismatched; escalating to human.",
                    decision="escalate_uncertain",
                    needs_escalation=True,
                    escalation_reason="Payment verification failed safety checks.",
                    human_handover=True,
                    context_updates={"resolution_result": resolution},
                )

            reason = f"{confirmed_issue} verified for {payment['payment_ref']} (Ticket {ctx.ticket['ticket_number']})"

            # Strict threshold rule: strictly below configured limit (< 500)
            if float(amount) < auto_refund_limit:
                resolution["policy_code"] = "POL-REF-01"
                if not self.execute_mutations:
                    resolution["plan"] = "auto_refund_eligible_below_limit"
                    return AgentStepResult(
                        agent_name=self.agent_name,
                        operation="plan_automatic_refund",
                        input_summary=f"Payment {target_payment_ref}, INR {amount:.2f} < limit {auto_refund_limit:.2f}",
                        tool_invoked="tool_get_auto_refund_limit",
                        retrieved_record_refs=[target_payment_ref] if target_payment_ref else [],
                        evidence=resolution,
                        findings=f"Verified eligibility for {target_payment_ref} under POL-REF-01.",
                        decision="auto_refund_eligible",
                        action_attempted="plan_automatic_mock_refund",
                        action_result="planned_pending_execution",
                        context_updates={"resolution_result": resolution},
                    )

                refund, created_new = execute_automatic_mock_refund(
                    db,
                    payment=payment,
                    ticket_id=ctx.ticket["id"],
                    customer_id=ctx.customer_id,
                    amount=float(amount),
                    reason=reason,
                )
                resolution["plan"] = (
                    "auto_refund_executed" if created_new else "duplicate_refund_prevented"
                )
                resolution["executed_refund_id"] = refund["id"]
                resolution["executed_refund_ref"] = refund["refund_ref"]
                resolution["duplicate_prevented"] = not created_new
                return AgentStepResult(
                    agent_name=self.agent_name,
                    operation="execute_automatic_mock_refund",
                    input_summary=f"Payment {payment['payment_ref']}, INR {float(amount):.2f} < INR {auto_refund_limit:.0f}",
                    tool_invoked="execute_automatic_mock_refund",
                    retrieved_record_refs=[payment["payment_ref"], refund["refund_ref"]],
                    evidence=resolution,
                    findings=(
                        f"Executed simulated refund {refund['refund_ref']} for INR {float(amount):.2f} (strict < {auto_refund_limit:.0f} rule)."
                        if created_new
                        else f"Duplicate refund prevented; existing refund {refund['refund_ref']} ({refund['status']}) already recorded."
                    ),
                    decision=(
                        "auto_refund_executed" if created_new else "duplicate_refund_prevented"
                    ),
                    action_attempted="execute_automatic_mock_refund",
                    action_result="completed" if created_new else "idempotent_skip",
                    context_updates={"resolution_result": resolution},
                )

            # Amount >= 500: NEVER execute automatically — create Human Approval Queue entry
            resolution["policy_code"] = "POL-REF-02"
            if not self.execute_mutations:
                resolution["plan"] = "human_approval_required"
                return AgentStepResult(
                    agent_name=self.agent_name,
                    operation="plan_human_approval_refund",
                    input_summary=f"Payment {target_payment_ref}, INR {amount:.2f} >= limit {auto_refund_limit:.2f}",
                    tool_invoked="tool_get_auto_refund_limit",
                    retrieved_record_refs=[target_payment_ref] if target_payment_ref else [],
                    evidence=resolution,
                    findings="Amount >= 500 requires human approval under POL-REF-02.",
                    decision="requires_human_approval",
                    action_attempted="plan_human_approval_request",
                    action_result="queued_for_approval_workflow",
                    human_handover=True,
                    context_updates={"resolution_result": resolution},
                )

            policy_codes = [p["policy_code"] for p in ctx.policy_evidence]
            ai_recommendation = (
                f"Recommend approving refund of INR {float(amount):.2f} for payment "
                f"{payment['payment_ref']}. Confirmed issue: {confirmed_issue}."
            )
            refund, approval, created_new = create_human_approval_request(
                db,
                ticket_id=ctx.ticket["id"],
                payment=payment,
                customer_id=ctx.customer_id,
                amount=float(amount),
                reason=reason,
                ai_recommendation=ai_recommendation,
                evidence_snapshot=inv,
                policy_references=policy_codes,
            )
            resolution["plan"] = "human_approval_created"
            resolution["executed_refund_id"] = refund["id"]
            resolution["executed_refund_ref"] = refund["refund_ref"]
            resolution["approval_request_id"] = approval["id"]
            resolution["duplicate_prevented"] = not created_new
            return AgentStepResult(
                agent_name=self.agent_name,
                operation="create_human_approval_request",
                input_summary=f"Payment {payment['payment_ref']}, INR {float(amount):.2f} >= INR {auto_refund_limit:.0f}",
                tool_invoked="create_human_approval_request",
                retrieved_record_refs=[payment["payment_ref"], refund["refund_ref"]],
                evidence=resolution,
                findings=(
                    f"Created human approval request {approval['id']} and pending_approval refund {refund['refund_ref']} under POL-REF-02."
                    if created_new
                    else f"Reused existing human approval request {approval['id']}."
                ),
                decision="requires_human_approval",
                action_attempted="create_human_approval_request",
                action_result="pending_approval",
                human_handover=True,
                context_updates={"resolution_result": resolution},
            )

        if confirmed_issue == "existing_refund_found":
            refund_info = (inv.get("refunds_checked") or [{}])[0]
            resolution["plan"] = "provide_existing_refund_status"
            resolution["policy_code"] = "POL-REF-01"
            resolution["existing_refund"] = refund_info
            return AgentStepResult(
                agent_name=self.agent_name,
                operation="prepare_refund_status_update",
                input_summary=f"Existing refund {refund_info.get('refund_ref')}",
                retrieved_record_refs=[refund_info["refund_ref"]] if refund_info.get("refund_ref") else [],
                evidence={**resolution, "refund": refund_info},
                findings=(
                    f"Confirmed existing simulated refund {refund_info.get('refund_ref')} "
                    f"is currently '{refund_info.get('status')}'."
                ),
                decision="provide_refund_status",
                context_updates={"resolution_result": resolution},
            )

        if confirmed_issue == "delivery_delay_verified":
            delivery_info = (inv.get("deliveries_checked") or [{}])[0]
            resolution["plan"] = "provide_delivery_delay_update"
            resolution["policy_code"] = "POL-DEL-01"
            resolution["delivery"] = delivery_info
            return AgentStepResult(
                agent_name=self.agent_name,
                operation="prepare_delivery_delay_update",
                input_summary=f"Shipment {delivery_info.get('tracking_number')}",
                retrieved_record_refs=[delivery_info["tracking_number"]] if delivery_info.get("tracking_number") else [],
                evidence={**resolution, "delivery": delivery_info},
                findings=(
                    f"Verified delivery delay for {delivery_info.get('tracking_number')}: "
                    f"{delivery_info.get('delay_reason') or 'transit delay'}."
                ),
                decision="provide_delivery_update",
                context_updates={"resolution_result": resolution},
            )

        if confirmed_issue == "knowledge_inquiry_verified":
            from app.services.knowledge_assistant_service import answer_customer_question

            question = f"{ctx.ticket.get('subject', '')}\n{ctx.ticket.get('description', '')}".strip()
            kb_res = answer_customer_question(
                db,
                customer_id=ctx.customer_id,
                question=question,
                ticket=ctx.ticket,
                gemini=self._gemini,
            )
            resolution["plan"] = "answer_knowledge_inquiry"
            resolution["assistant_reply"] = kb_res["reply"]
            resolution["llm_used"] = kb_res["llm_used"]
            resolution["rag_trace"] = kb_res.get("rag")
            return AgentStepResult(
                agent_name=self.agent_name,
                operation="answer_knowledge_inquiry",
                input_summary=ctx.ticket.get("subject", ""),
                tool_invoked=(
                    "rag_knowledge + gemini.generate_text"
                    if kb_res["llm_used"]
                    else "rag_knowledge_assistant"
                ),
                retrieved_record_refs=kb_res["refs"],
                evidence={
                    "plan": "answer_knowledge_inquiry",
                    "llm_used": kb_res["llm_used"],
                    "refs": kb_res["refs"],
                    "rag": kb_res.get("rag"),
                },
                findings="Generated customer-safe conversational reply grounded in verified RAG knowledge, catalog, and policies.",
                decision="answer_knowledge_inquiry",
                context_updates={"resolution_result": resolution},
            )

        resolution["plan"] = "provide_order_verification_status"
        resolution["policy_code"] = "POL-PAY-01"
        return AgentStepResult(
            agent_name=self.agent_name,
            operation="prepare_status_response",
            input_summary=f"Confirmed issue={confirmed_issue}",
            evidence=resolution,
            findings="Backend records inspected; no unauthorized refund needed.",
            decision="status_verified",
            context_updates={"resolution_result": resolution},
        )

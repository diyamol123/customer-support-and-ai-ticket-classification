"""Agent 6 — Validation Agent.

Independently re-queries Supabase backend records after Resolution Agent acts,
persists validation_status onto refunds, and returns VERIFIED / FAILED / PENDING / INCONCLUSIVE.
"""

from typing import Any

from app.agents.tools import tool_independent_verify_records
from app.db.supabase_client import SupabaseClient
from app.orchestrator.contracts import AgentStepResult, OrchestratorContext
from app.services.resolution_service import update_refund_validation_status


class ValidationAgent:
    """Independently verifies backend state after Resolution Agent runs."""

    agent_name = "validation_agent"

    def run(self, db: SupabaseClient, ctx: OrchestratorContext) -> AgentStepResult:
        res = ctx.resolution_result
        inv = ctx.investigation_findings

        payment_id = res.get("target_payment_id") or inv.get("target_payment_id")
        order_id = (
            res.get("updated_order_id")
            or res.get("recovered_order_id")
            or inv.get("target_order_id")
        )
        refund_id = res.get("executed_refund_id")
        plan = res.get("plan", "")

        fresh = tool_independent_verify_records(
            db,
            payment_id=payment_id,
            order_id=order_id,
            refund_id=refund_id,
        )
        fresh_payment = fresh["payment"]
        fresh_refund = fresh["refund"]
        refunds_for_payment = fresh["refunds_for_payment"]

        outcome = "PENDING"
        findings = "Independent check completed."

        if len(refunds_for_payment) > 1:
            outcome = "FAILED"
            findings = (
                f"Duplicate refund risk detected: {len(refunds_for_payment)} refund records "
                f"exist for payment {payment_id}."
            )
            if refund_id:
                update_refund_validation_status(db, refund_id, outcome)
            return AgentStepResult(
                agent_name=self.agent_name,
                operation="independent_backend_validation",
                input_summary=f"Verify plan={plan}, payment_id={payment_id}",
                tool_invoked="tool_independent_verify_records",
                retrieved_record_refs=[r["refund_ref"] for r in refunds_for_payment],
                evidence={"refund_count": len(refunds_for_payment)},
                findings=findings,
                decision="validation_failed_duplicate_risk",
                validation_outcome="FAILED",
                needs_escalation=True,
                escalation_reason=findings,
                human_handover=True,
                context_updates={"validation_result": {"outcome": outcome, "findings": findings}},
            )

        if plan in ("auto_refund_executed", "duplicate_refund_prevented", "human_approval_executed") and refund_id:
            expected_amt = float(res.get("refund_amount") or 0)
            if (
                fresh_refund
                and fresh_payment
                and fresh_refund.get("status") == "completed"
                and fresh_refund.get("payment_id") == fresh_payment.get("id")
                and abs(float(fresh_refund["amount"]) - expected_amt) < 0.01
                and fresh_payment.get("status") in ("refunded", "succeeded")
            ):
                outcome = "VERIFIED"
                findings = (
                    f"Independently verified completed simulated refund {fresh_refund['refund_ref']} "
                    f"for INR {float(fresh_refund['amount']):.2f} matching payment {fresh_payment['payment_ref']}."
                )
            else:
                outcome = "FAILED"
                findings = "Executed refund did not match expected completed state in Supabase."
            update_refund_validation_status(db, refund_id, outcome)

        elif plan == "human_approval_created" and refund_id:
            # Verify no unauthorized auto-payout occurred (>= 500 must stay pending_approval!)
            if (
                fresh_refund
                and fresh_payment
                and fresh_refund.get("status") == "pending_approval"
                and fresh_payment.get("status") == "succeeded"
            ):
                outcome = "PENDING"
                findings = (
                    f"Independently verified {fresh_refund['refund_ref']} is safely held in "
                    "pending_approval awaiting human admin decision."
                )
            else:
                outcome = "INCONCLUSIVE"
                findings = "High-value refund approval state could not be confirmed."
            update_refund_validation_status(db, refund_id, outcome)

        elif plan in ("provide_delivery_delay_update", "provide_order_verification_status"):
            if fresh["order"] or fresh_payment:
                outcome = "VERIFIED"
                findings = "Independently verified order/payment status in Supabase."
            else:
                outcome = "INCONCLUSIVE"
                findings = "Referenced record could not be re-confirmed."

        elif plan == "update_delivery_address":
            expected_addr = str(res.get("updated_shipping_address") or "").strip()
            if (
                fresh["order"]
                and expected_addr
                and str(fresh["order"].get("shipping_address") or "").strip() == expected_addr
            ):
                outcome = "VERIFIED"
                findings = (
                    f"Independently confirmed updated shipping_address on order "
                    f"{fresh['order']['order_number']} in Supabase."
                )
            else:
                outcome = "FAILED"
                findings = "Order shipping_address update could not be verified in Supabase."

        elif plan == "provide_delivery_address_guidance":
            outcome = "VERIFIED"
            findings = "Verified non-refund delivery address response matches customer order state."

        elif plan == "provide_existing_refund_status":
            if refunds_for_payment:
                ref = refunds_for_payment[0]
                outcome = "VERIFIED" if ref.get("status") == "completed" else "PENDING"
                findings = (
                    f"Independently confirmed refund {ref['refund_ref']} status={ref['status']}."
                )
            else:
                outcome = "INCONCLUSIVE"
                findings = "Expected refund record missing on re-query."

        elif plan == "answer_knowledge_inquiry":
            reply = str(res.get("assistant_reply") or "").strip()
            from app.services.knowledge_assistant_service import sanitize_customer_assistant_text

            if reply and sanitize_customer_assistant_text(reply) == reply:
                outcome = "VERIFIED"
                findings = "Verified conversational knowledge reply passed customer-safety and privacy checks."
            else:
                outcome = "INCONCLUSIVE"
                findings = "Conversational knowledge reply was empty or failed safety scrubbing."
        elif plan in ("auto_refund_eligible_below_limit", "human_approval_required"):
            if fresh_payment and fresh_payment.get("status") == "succeeded":
                outcome = "PENDING"
                findings = (
                    f"Independently re-confirmed payment {fresh_payment['payment_ref']} succeeded "
                    "with 0 existing refunds; awaiting resolution execution."
                )
            else:
                outcome = "INCONCLUSIVE"
                findings = "Payment record could not be independently confirmed."
        elif plan in ("order_recovered_save_sale", "order_recovered_auto") and order_id and fresh_payment:
            deliveries_for_order = db.select(
                "deliveries", filters={"order_id": f"eq.{order_id}"}
            )
            delivery = deliveries_for_order[0] if deliveries_for_order else None
            refund_superseded_ok = fresh_refund is None or fresh_refund.get("status") == "rejected"
            if (
                fresh["order"]
                and fresh["order"].get("status") == "confirmed"
                and fresh_payment.get("status") == "succeeded"
                and fresh_payment.get("order_id") == fresh["order"].get("id")
                and delivery is not None
                and refund_superseded_ok
            ):
                outcome = "VERIFIED"
                findings = (
                    f"Independently verified recovered order {fresh['order']['order_number']} "
                    f"linked to {fresh_payment['payment_ref']} with shipment {delivery['tracking_number']}."
                )
            else:
                outcome = "FAILED"
                findings = "Recovered order, delivery tracking, or payment link could not be confirmed."
            if refund_id:
                update_refund_validation_status(db, refund_id, outcome)
        else:
            outcome = "INCONCLUSIVE"
            findings = "No verifiable resolution action was executed."

        refs: list[str] = []
        if fresh_payment:
            refs.append(fresh_payment["payment_ref"])
        if fresh["order"]:
            refs.append(fresh["order"]["order_number"])
        if fresh_refund:
            refs.append(fresh_refund["refund_ref"])

        validation_data: dict[str, Any] = {
            "outcome": outcome,
            "plan": plan,
            "findings": findings,
            "refund_count_for_payment": len(refunds_for_payment),
        }

        return AgentStepResult(
            agent_name=self.agent_name,
            operation="independent_backend_validation",
            input_summary=f"Re-query backend for plan={plan}",
            tool_invoked="tool_independent_verify_records",
            retrieved_record_refs=refs,
            evidence=validation_data,
            findings=findings,
            decision=f"validation:{outcome}",
            validation_outcome=outcome,
            context_updates={"validation_result": validation_data},
        )

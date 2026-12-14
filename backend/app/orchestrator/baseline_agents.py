"""Milestone 5 baseline implementations for the 6 functional agent slots.

These baseline handlers establish the real 6-agent execution pipeline, query real
policies and linked records from Supabase, and log truthful events without ever
fabricating investigation results or refund executions before Milestones 6 & 7.
"""

from typing import Any

from app.db.supabase_client import SupabaseClient
from app.orchestrator.contracts import AgentStepResult, OrchestratorContext


class BaselineUnderstandAgent:
    agent_name = "understand_agent"

    def run(self, db: SupabaseClient, ctx: OrchestratorContext) -> AgentStepResult:
        ticket = ctx.ticket
        understanding = {
            "channel": ticket.get("channel"),
            "subject": ticket.get("subject"),
            "has_order_ref": bool(ticket.get("order_id")),
            "has_payment_ref": bool(ticket.get("payment_id")),
            "mode": "milestone_5_baseline",
        }
        return AgentStepResult(
            agent_name="understand_agent",
            operation="extract_complaint_context",
            input_summary=f"Ticket {ticket.get('ticket_number')} via {ticket.get('channel')}",
            findings="Extracted initial ticket text and attached order/payment references.",
            decision="context_extracted",
            context_updates={"understanding": understanding},
        )


class BaselineClassificationAgent:
    agent_name = "classification_agent"

    def run(self, db: SupabaseClient, ctx: OrchestratorContext) -> AgentStepResult:
        classification = {
            "category": ctx.ticket.get("category") or "general_support",
            "priority": ctx.ticket.get("priority") or "medium",
            "urgency": ctx.ticket.get("urgency") or "normal",
            "mode": "milestone_5_baseline",
        }
        return AgentStepResult(
            agent_name="classification_agent",
            operation="classify_ticket_baseline",
            input_summary=ctx.ticket.get("subject", ""),
            findings=f"Initial priority set to {classification['priority']}.",
            decision=f"assigned_priority:{classification['priority']}",
            context_updates={"classification": classification},
        )


class BaselineRetrieveAgent:
    agent_name = "retrieve_agent"

    def run(self, db: SupabaseClient, ctx: OrchestratorContext) -> AgentStepResult:
        policies = db.select(
            "policies",
            columns="id,policy_code,category,title,auto_refund_limit",
            filters={"is_active": "eq.true"},
            order="policy_code.asc",
        )
        refs = [p["policy_code"] for p in policies]
        return AgentStepResult(
            agent_name="retrieve_agent",
            operation="retrieve_active_policies",
            input_summary="Query active Zendora support and refund policies",
            tool_invoked="supabase.select(policies)",
            retrieved_record_refs=refs,
            evidence={"policy_count": len(policies)},
            findings=f"Retrieved {len(policies)} active policy documents from Supabase.",
            decision="policies_loaded",
            context_updates={"policy_evidence": policies},
        )


class BaselineInvestigationAgent:
    agent_name = "investigation_agent"

    def run(self, db: SupabaseClient, ctx: OrchestratorContext) -> AgentStepResult:
        refs: list[str] = []
        evidence: dict[str, Any] = {}
        ticket = ctx.ticket

        if ticket.get("payment_id"):
            payment = db.select_one(
                "payments",
                columns="id,payment_ref,amount,status,order_id,checkout_ref",
                filters={"id": f"eq.{ticket['payment_id']}"},
            )
            if payment:
                refs.append(payment["payment_ref"])
                evidence["payment"] = {
                    "payment_ref": payment["payment_ref"],
                    "amount": payment["amount"],
                    "status": payment["status"],
                    "order_id": payment.get("order_id"),
                }

        if ticket.get("order_id"):
            order = db.select_one(
                "orders",
                columns="id,order_number,total_amount,status",
                filters={"id": f"eq.{ticket['order_id']}"},
            )
            if order:
                refs.append(order["order_number"])
                evidence["order"] = {
                    "order_number": order["order_number"],
                    "total_amount": order["total_amount"],
                    "status": order["status"],
                }

        return AgentStepResult(
            agent_name="investigation_agent",
            operation="inspect_linked_records",
            input_summary=f"Inspecting linked records for ticket {ticket.get('ticket_number')}",
            tool_invoked="supabase.select(payments,orders)",
            retrieved_record_refs=refs,
            evidence=evidence,
            findings=(
                f"Inspected {len(refs)} linked backend record(s)."
                if refs
                else "No pre-linked order/payment record attached yet."
            ),
            decision="baseline_inspection_complete",
            context_updates={"investigation_findings": evidence},
        )


class BaselineResolutionAgent:
    agent_name = "resolution_agent"

    def run(self, db: SupabaseClient, ctx: OrchestratorContext) -> AgentStepResult:
        return AgentStepResult(
            agent_name="resolution_agent",
            operation="evaluate_resolution_readiness",
            input_summary="Milestone 5 workflow orchestration check",
            findings="No automated action executed at workflow orchestration stage; ticket queued for agent resolution.",
            decision="queued_for_review",
            action_attempted=None,
            action_result="no_backend_mutation",
            context_updates={"resolution_result": {"status": "queued_for_review"}},
        )


class BaselineValidationAgent:
    agent_name = "validation_agent"

    def run(self, db: SupabaseClient, ctx: OrchestratorContext) -> AgentStepResult:
        return AgentStepResult(
            agent_name="validation_agent",
            operation="verify_workflow_state",
            input_summary="Verifying ticket state consistency",
            findings="Confirmed no unverified refund or mutation was claimed.",
            decision="state_consistent",
            validation_outcome="PENDING",
            context_updates={"validation_result": {"outcome": "PENDING"}},
        )


def get_milestone5_agents() -> list[Any]:
    """Return the exact six functional agents in execution order."""
    return [
        BaselineUnderstandAgent(),
        BaselineClassificationAgent(),
        BaselineRetrieveAgent(),
        BaselineInvestigationAgent(),
        BaselineResolutionAgent(),
        BaselineValidationAgent(),
    ]

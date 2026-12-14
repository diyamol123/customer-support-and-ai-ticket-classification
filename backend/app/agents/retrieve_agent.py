"""Agent 3 — Retrieve Agent.

Queries active Zendora refund, payment, delivery, cancellation, and escalation
policies directly from Supabase (never invents policies).
"""

from app.agents.tools import tool_fetch_policies, tool_get_auto_refund_limit
from app.db.supabase_client import SupabaseClient
from app.orchestrator.contracts import AgentStepResult, OrchestratorContext


class RetrieveAgent:
    """Retrieves authoritative Zendora policy evidence from Supabase."""

    agent_name = "retrieve_agent"

    def run(self, db: SupabaseClient, ctx: OrchestratorContext) -> AgentStepResult:
        category = ctx.classification.get("category")
        policies = tool_fetch_policies(db, category=category)
        auto_refund_limit = tool_get_auto_refund_limit(db)
        refs = [p["policy_code"] for p in policies]

        return AgentStepResult(
            agent_name=self.agent_name,
            operation="retrieve_applicable_policies",
            input_summary=f"Lookup policies for category={category or 'all'}",
            tool_invoked="tool_fetch_policies + tool_get_auto_refund_limit",
            retrieved_record_refs=refs,
            evidence={
                "policies": [
                    {
                        "policy_code": p["policy_code"],
                        "category": p["category"],
                        "title": p["title"],
                        "auto_refund_limit": p.get("auto_refund_limit"),
                    }
                    for p in policies
                ],
                "configured_auto_refund_max_amount": auto_refund_limit,
            },
            findings=(
                f"Retrieved {len(policies)} active policies ({', '.join(refs)}) "
                f"with configured auto-refund threshold INR {auto_refund_limit:.0f}."
            ),
            decision="policy_evidence_retrieved",
            context_updates={
                "policy_evidence": policies,
            },
        )

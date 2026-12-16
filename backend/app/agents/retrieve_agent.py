"""Agent 3 — Retrieve Agent.

Queries active Zendora refund, payment, delivery, cancellation, and escalation
policies directly from Supabase and retrieves grounded RAG knowledge passages
with versioned citations and sufficiency checks (never invents policies).
"""

from app.agents.tools import tool_fetch_policies, tool_get_auto_refund_limit
from app.db.supabase_client import SupabaseClient
from app.orchestrator.contracts import AgentStepResult, OrchestratorContext
from app.services.rag_knowledge_service import retrieve_grounded_knowledge


class RetrieveAgent:
    """Retrieves authoritative Zendora policy & RAG knowledge evidence."""

    agent_name = "retrieve_agent"

    def run(self, db: SupabaseClient, ctx: OrchestratorContext) -> AgentStepResult:
        category = ctx.classification.get("category")
        policies = tool_fetch_policies(db, category=category)
        auto_refund_limit = tool_get_auto_refund_limit(db)
        refs = [p["policy_code"] for p in policies]

        query_text = (
            f"{ctx.ticket.get('subject', '')} "
            f"{ctx.ticket.get('description', '')} "
            f"{category or ''}"
        ).strip()
        rag_res = retrieve_grounded_knowledge(
            db,
            query_text,
            include_internal=True,
            top_k=4,
        )
        for cit in rag_res.get("citations") or []:
            doc_id = str(cit.get("doc_id") or "")
            if doc_id and doc_id not in refs:
                refs.append(doc_id)

        return AgentStepResult(
            agent_name=self.agent_name,
            operation="retrieve_applicable_policies",
            input_summary=f"Lookup policies + RAG knowledge for category={category or 'all'}",
            tool_invoked="tool_fetch_policies + tool_get_auto_refund_limit + retrieve_grounded_knowledge",
            retrieved_record_refs=refs,
            evidence={
                "policies": [
                    {
                        "policy_code": p["policy_code"],
                        "category": p["category"],
                        "title": p["title"],
                        "auto_refund_limit": p.get("auto_refund_limit"),
                        "version": p.get("version") or "1.0",
                    }
                    for p in policies
                ],
                "configured_auto_refund_max_amount": auto_refund_limit,
                "rag_sufficiency": rag_res.get("evidence_sufficiency"),
                "rag_confidence": rag_res.get("confidence"),
                "rag_citations": rag_res.get("citations", []),
            },
            findings=(
                f"Retrieved {len(policies)} active policies ({', '.join(p['policy_code'] for p in policies)}) "
                f"and {len(rag_res.get('citations') or [])} RAG passage(s) (sufficiency={rag_res.get('evidence_sufficiency')}) "
                f"with configured auto-refund threshold INR {auto_refund_limit:.0f}."
            ),
            decision="policy_evidence_retrieved",
            context_updates={
                "policy_evidence": policies,
                "rag_context": rag_res,
            },
        )

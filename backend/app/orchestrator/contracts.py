"""Core contracts, state machine rules, and shared context for Zendora's AI Orchestrator."""

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

AgentName = Literal[
    "orchestrator",
    "understand_agent",
    "classification_agent",
    "retrieve_agent",
    "investigation_agent",
    "resolution_agent",
    "validation_agent",
]

SIX_FUNCTIONAL_AGENTS: tuple[AgentName, ...] = (
    "understand_agent",
    "classification_agent",
    "retrieve_agent",
    "investigation_agent",
    "resolution_agent",
    "validation_agent",
)

TicketStatus = Literal[
    "open",
    "in_progress",
    "awaiting_customer",
    "pending_approval",
    "escalated",
    "resolved",
    "closed",
]

ALLOWED_STATUS_TRANSITIONS: dict[str, set[str]] = {
    "open": {"in_progress", "awaiting_customer", "pending_approval", "escalated", "resolved", "closed"},
    "in_progress": {"awaiting_customer", "pending_approval", "escalated", "resolved", "closed"},
    "awaiting_customer": {"in_progress", "pending_approval", "escalated", "resolved", "closed"},
    "pending_approval": {"in_progress", "escalated", "resolved", "closed"},
    "escalated": {"in_progress", "pending_approval", "resolved", "closed"},
    "resolved": {"closed", "open"},
    "closed": {"open"},
}


@dataclass
class AgentStepResult:
    """Standard structured result returned by each of the six functional agents."""

    agent_name: AgentName
    operation: str
    success: bool = True
    input_summary: str = ""
    tool_invoked: str | None = None
    retrieved_record_refs: list[str] = field(default_factory=list)
    evidence: dict[str, Any] = field(default_factory=dict)
    findings: str = ""
    decision: str = ""
    action_attempted: str | None = None
    action_result: str | None = None
    validation_outcome: Literal["VERIFIED", "FAILED", "PENDING", "INCONCLUSIVE"] | None = None
    needs_escalation: bool = False
    escalation_reason: str | None = None
    human_handover: bool = False
    retryable: bool = False
    context_updates: dict[str, Any] = field(default_factory=dict)


@dataclass
class OrchestratorContext:
    """Mutable workflow context passed sequentially across the six agents."""

    orchestrator_run_id: str
    ticket: dict[str, Any]
    customer_id: str
    trigger_source: str = "customer_ticket"
    max_retries: int = 2
    retry_count: int = 0

    understanding: dict[str, Any] = field(default_factory=dict)
    classification: dict[str, Any] = field(default_factory=dict)
    policy_evidence: list[dict[str, Any]] = field(default_factory=list)
    rag_context: dict[str, Any] = field(default_factory=dict)
    investigation_findings: dict[str, Any] = field(default_factory=dict)
    resolution_result: dict[str, Any] = field(default_factory=dict)
    validation_result: dict[str, Any] = field(default_factory=dict)

    action_attempted: bool = False
    escalated: bool = False
    escalation_reason: str | None = None
    final_ticket_status: TicketStatus = "in_progress"
    customer_safe_status: str = "Your issue is being reviewed."
    customer_safe_reply: str | None = None


class AgentHandler(Protocol):
    """Callable protocol implemented by each of the six functional agents."""

    agent_name: AgentName

    def run(self, db: Any, ctx: OrchestratorContext) -> AgentStepResult:
        """Execute this agent's step using backend tools and return structured results."""
        ...

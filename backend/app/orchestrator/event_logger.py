"""Backend AI Activity Event logger persisting real execution trace rows in Supabase."""

from typing import Any

from app.db.supabase_client import SupabaseClient

SENSITIVE_KEYS = {"password", "password_hash", "token", "secret", "api_key", "apikey", "authorization"}


def _scrub_sensitive(value: Any) -> Any:
    """Recursively redact sensitive keys before persisting internal activity events."""
    if isinstance(value, dict):
        return {
            k: ("[REDACTED]" if str(k).lower() in SENSITIVE_KEYS else _scrub_sensitive(v))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_scrub_sensitive(v) for v in value]
    return value


def build_ai_event_payload(
    *,
    orchestrator_run_id: str,
    agent_name: str,
    operation: str,
    ticket_id: str | None = None,
    incident_id: str | None = None,
    input_summary: str | None = None,
    tool_invoked: str | None = None,
    retrieved_record_refs: list[str] | None = None,
    evidence: dict[str, Any] | None = None,
    findings: str | None = None,
    decision: str | None = None,
    action_attempted: str | None = None,
    action_result: str | None = None,
    validation_outcome: str | None = None,
    human_handover: bool = False,
) -> dict[str, Any]:
    """Build a sanitized event row dictionary ready for ai_activity_events."""
    return {
        "ticket_id": ticket_id,
        "incident_id": incident_id,
        "orchestrator_run_id": orchestrator_run_id,
        "agent_name": agent_name,
        "operation": operation,
        "input_summary": input_summary,
        "tool_invoked": tool_invoked,
        "retrieved_record_refs": retrieved_record_refs or [],
        "evidence": _scrub_sensitive(evidence or {}),
        "findings": findings,
        "decision": decision,
        "action_attempted": action_attempted,
        "action_result": action_result,
        "validation_outcome": validation_outcome,
        "human_handover": human_handover,
    }


def flush_ai_events(
    db: SupabaseClient, events: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Persist a batch of activity events in one Supabase insert."""
    if not events:
        return []
    return db.insert("ai_activity_events", events)


def log_ai_event(
    db: SupabaseClient,
    **kwargs: Any,
) -> dict[str, Any]:
    """Persist one real Orchestrator or Agent activity event into ai_activity_events."""
    payload = build_ai_event_payload(**kwargs)
    rows = db.insert("ai_activity_events", payload)
    return rows[0]


def list_ticket_ai_events(db: SupabaseClient, ticket_id: str) -> list[dict[str, Any]]:
    """Fetch internal AI activity timeline for a ticket (admin-only)."""
    return db.select(
        "ai_activity_events",
        filters={"ticket_id": f"eq.{ticket_id}"},
        order="created_at.asc",
    )

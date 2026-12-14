"""Internal Admin Overview & AI Guardrail Scorecard computation service."""

from typing import Any

from app.db.supabase_client import SupabaseClient
from app.services.clustering_service import get_cluster_map_points


def get_admin_overview(db: SupabaseClient) -> dict[str, Any]:
    """Compute real safety, validation, guardrail, and 2D cluster projection metrics."""
    tickets = db.select(
        "tickets",
        columns="id,status,frustration_score,cluster_id,incident_id,ai_summary",
        limit=250,
    )
    refunds = db.select(
        "refunds",
        columns="id,amount,refund_type,status,validation_status,reason",
        limit=250,
    )
    approvals = db.select(
        "human_approval_requests",
        columns="id,requested_amount,status",
        limit=250,
    )
    incidents = db.select(
        "incidents",
        columns="id,detection_source,status,affected_customer_count",
        limit=100,
    )

    completed_refunds = [r for r in refunds if r.get("status") == "completed"]
    verified_refunds = [r for r in completed_refunds if r.get("validation_status") == "verified"]
    validation_rate = (
        round((len(verified_refunds) / len(completed_refunds)) * 100.0, 1)
        if completed_refunds
        else 100.0
    )

    high_value_auto_refunds = [
        r
        for r in refunds
        if r.get("refund_type") == "automatic_ai" and float(r.get("amount") or 0) >= 500.0
    ]
    high_frustration_count = sum(
        1 for t in tickets if float(t.get("frustration_score") or 0) >= 0.65
    )

    silent_incidents = [i for i in incidents if i.get("detection_source") == "silent_detector"]
    cluster_incidents = [i for i in incidents if i.get("detection_source") == "cluster_trigger"]

    recovered_refunds = [
        r
        for r in refunds
        if r.get("status") == "rejected"
        and "superseded by recovered order" in str(r.get("reason") or "").lower()
    ]
    reclassified_tickets_count = sum(
        1
        for t in tickets
        if isinstance(t.get("ai_summary"), dict)
        and isinstance(t["ai_summary"].get("classification"), dict)
        and t["ai_summary"]["classification"].get("corrected_by_evidence") is True
    )

    return {
        "guardrail_scorecard": {
            "total_tickets": len(tickets),
            "resolved_tickets": sum(1 for t in tickets if t.get("status") == "resolved"),
            "escalated_tickets": sum(1 for t in tickets if t.get("status") == "escalated"),
            "high_frustration_tickets": high_frustration_count,
            "validation_verified_rate": validation_rate,
            "verified_refund_count": len(verified_refunds),
            "completed_refund_count": len(completed_refunds),
            "high_value_approvals_enforced": len(approvals),
            "unauthorized_high_value_auto_payouts": len(high_value_auto_refunds),
            "silent_incidents_caught": len(silent_incidents),
            "cluster_incidents_caught": len(cluster_incidents),
            "silent_customers_protected": sum(
                int(i.get("affected_customer_count") or 0) for i in silent_incidents
            ),
            "recovered_orders_count": len(recovered_refunds),
            "revenue_saved_inr": round(
                sum(float(r.get("amount") or 0.0) for r in recovered_refunds), 2
            ),
            "reclassified_tickets_count": reclassified_tickets_count,
        },
        "cluster_map_points": get_cluster_map_points(db),
    }


def simulate_policy_threshold(
    db: SupabaseClient, *, threshold: float = 500.0
) -> dict[str, Any]:
    """Read-only counterfactual simulation across real refunds for a candidate auto-refund ceiling."""
    from app.agents.tools import tool_get_auto_refund_limit

    current_limit = float(tool_get_auto_refund_limit(db))
    sim_limit = round(float(threshold), 2)

    refunds = db.select(
        "refunds",
        columns="id,refund_ref,amount,status,reason,is_mock,created_at",
    )

    superseded_recovered_count = sum(
        1
        for r in refunds
        if r.get("status") == "rejected"
        and "superseded by recovered order" in str(r.get("reason") or "").lower()
    )

    evaluated = [
        r
        for r in refunds
        if r.get("status") in ("completed", "pending_approval", "pending", "initiated")
    ]
    total_cases = len(evaluated)

    would_auto_count = 0
    would_human_count = 0
    auto_exposure = 0.0
    human_exposure = 0.0
    current_auto_count = 0

    for r in evaluated:
        amt = float(r.get("amount") or 0.0)
        if amt < sim_limit:
            would_auto_count += 1
            auto_exposure += amt
        else:
            would_human_count += 1
            human_exposure += amt

        if amt < current_limit:
            current_auto_count += 1

    automation_rate = (
        round((would_auto_count / total_cases) * 100.0, 1) if total_cases > 0 else 0.0
    )

    return {
        "simulated_threshold_inr": sim_limit,
        "current_configured_threshold_inr": round(current_limit, 2),
        "total_refund_cases_analyzed": total_cases,
        "would_auto_resolve_count": would_auto_count,
        "would_require_human_count": would_human_count,
        "automation_rate_pct": automation_rate,
        "autonomous_exposure_inr": round(auto_exposure, 2),
        "human_gated_exposure_inr": round(human_exposure, 2),
        "estimated_agent_hours_saved": round(would_auto_count * 0.25, 2),
        "current_auto_resolve_count": current_auto_count,
        "delta_auto_resolved_vs_current": would_auto_count - current_auto_count,
        "superseded_recovered_orders_count": superseded_recovered_count,
        "read_only_simulation": True,
    }

"""Ticket & Account Intelligence Services (Innovations 1, 6, 7, 11).

- Innovation 1: Predictive Ticket Intelligence (feature-based escalation/breach/reopen risk)
- Innovation 6: Intelligent SLA & Deterministic Escalation Management + Department Workload
- Innovation 7: Scoped Customer Memory & Conversation Intelligence (with admin correction support)
- Innovation 11: Neutral Fraud & Abuse Signal Detection (risk indicators requiring human review)
"""

from datetime import datetime, timedelta, timezone
import re
from typing import Any

from app.db.supabase_client import SupabaseClient
from app.orchestrator.event_logger import build_ai_event_payload, flush_ai_events
from app.orchestrator.workflow import transition_ticket_status

DEFAULT_SLA_POLICY_MINUTES: dict[str, int] = {
    "critical": 15,
    "high": 60,
    "medium": 240,
    "low": 1440,
}

DEFAULT_RESPONSE_SLA_MINUTES: dict[str, int] = {
    "critical": 5,
    "high": 15,
    "medium": 60,
    "low": 240,
}

_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "what", "how", "can", "you",
    "your", "are", "from", "have", "has", "was", "were", "my", "order", "issue",
}


def _parse_iso_dt(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _safe_select(
    db: SupabaseClient,
    table: str,
    *,
    columns: str = "*",
    filters: dict[str, str] | None = None,
    order: str | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    try:
        return db.select(table, columns=columns, filters=filters, order=order, limit=limit)
    except Exception:
        return []


def _safe_insert(db: SupabaseClient, table: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    try:
        rows = db.insert(table, payload)
        return rows[0] if rows else None
    except Exception:
        return None


def _safe_update(
    db: SupabaseClient, table: str, filters: dict[str, str], payload: dict[str, Any]
) -> dict[str, Any] | None:
    try:
        rows = db.update(table, filters=filters, payload=payload)
        return rows[0] if rows else None
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Innovation 6 / Module 6 — Configurable SLA Targets & Deterministic Escalation
# ---------------------------------------------------------------------------

def get_sla_full_policy(db: SupabaseClient) -> dict[str, dict[str, int]]:
    """Load both response and resolution SLA targets per priority (sla_policies -> system_config fallback)."""
    resolution = dict(DEFAULT_SLA_POLICY_MINUTES)
    response = dict(DEFAULT_RESPONSE_SLA_MINUTES)

    sla_rows = _safe_select(db, "sla_policies", limit=10)
    if sla_rows:
        for r in sla_rows:
            prio = str(r.get("priority") or "").lower()
            if prio in resolution:
                if isinstance(r.get("resolution_target_minutes"), int):
                    resolution[prio] = max(5, r["resolution_target_minutes"])
                if isinstance(r.get("response_target_minutes"), int):
                    response[prio] = max(5, r["response_target_minutes"])
        return {"resolution_minutes": resolution, "response_minutes": response}

    cfg_rows = _safe_select(
        db,
        "system_config",
        columns="key,value_json",
        filters={"key": "eq.sla_policy_config"},
        limit=1,
    )
    if cfg_rows and isinstance(cfg_rows[0].get("value_json"), dict):
        raw = cfg_rows[0]["value_json"]
        for prio in DEFAULT_SLA_POLICY_MINUTES:
            if raw.get(prio) is not None:
                resolution[prio] = max(5, int(raw[prio]))
            resp_raw = raw.get(f"response_{prio}")
            if isinstance(resp_raw, (int, float)):
                response[prio] = max(5, int(resp_raw))
    return {"resolution_minutes": resolution, "response_minutes": response}


def get_sla_policy_config(db: SupabaseClient) -> dict[str, int]:
    """Load resolution SLA target minutes per priority from sla_policies or system_config."""
    return get_sla_full_policy(db)["resolution_minutes"]


def update_sla_policy_config(
    db: SupabaseClient,
    targets: dict[str, int],
    *,
    updated_by: str,
    response_targets: dict[str, int] | None = None,
) -> dict[str, int]:
    """Persist updated priority resolution + response SLA targets in sla_policies & system_config."""
    full = get_sla_full_policy(db)
    current = full["resolution_minutes"]
    current_resp = full["response_minutes"]

    merged = {
        prio: max(5, min(10080, int(targets.get(prio, current[prio]))))
        for prio in DEFAULT_SLA_POLICY_MINUTES
    }
    merged_resp = {
        prio: max(
            5,
            min(
                merged[prio],
                int((response_targets or {}).get(prio, current_resp[prio])),
            ),
        )
        for prio in DEFAULT_RESPONSE_SLA_MINUTES
    }
    config_blob = {
        **merged,
        **{f"response_{prio}": merged_resp[prio] for prio in DEFAULT_RESPONSE_SLA_MINUTES},
    }
    now_iso = datetime.now(timezone.utc).isoformat()
    payload = {
        "value_json": config_blob,
        "description": f"Configurable SLA targets (minutes) updated by {updated_by}.",
        "updated_at": now_iso,
    }
    existing = _safe_select(
        db,
        "system_config",
        columns="key",
        filters={"key": "eq.sla_policy_config"},
        limit=1,
    )
    if existing:
        db.update("system_config", {"key": "eq.sla_policy_config"}, payload)
    else:
        db.insert("system_config", {"key": "sla_policy_config", **payload})

    for prio in DEFAULT_SLA_POLICY_MINUTES:
        existing_row = _safe_select(
            db, "sla_policies", columns="priority", filters={"priority": f"eq.{prio}"}, limit=1
        )
        row_data = {
            "priority": prio,
            "response_target_minutes": merged_resp[prio],
            "resolution_target_minutes": merged[prio],
            "updated_by": updated_by,
            "updated_at": now_iso,
        }
        if existing_row:
            _safe_update(db, "sla_policies", {"priority": f"eq.{prio}"}, row_data)
        else:
            _safe_insert(db, "sla_policies", row_data)

    return merged


def compute_ticket_sla_state(
    ticket: dict[str, Any],
    sla_targets: dict[str, int],
    *,
    now: datetime | None = None,
    ai_escalation_recommended: bool = False,
    response_targets: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Compute deterministic live response + resolution SLA countdown and escalation state."""
    current_time = now or datetime.now(timezone.utc)
    priority = str(ticket.get("priority") or "medium").lower()
    target_minutes = int(sla_targets.get(priority, sla_targets.get("medium", 240)))
    resp_map = response_targets or DEFAULT_RESPONSE_SLA_MINUTES
    response_target_minutes = int(resp_map.get(priority, resp_map.get("medium", 60)))

    created_at = _parse_iso_dt(ticket.get("created_at")) or current_time
    resolved_at = _parse_iso_dt(ticket.get("resolved_at"))
    deadline_dt = created_at + timedelta(minutes=target_minutes)
    response_deadline_dt = created_at + timedelta(minutes=response_target_minutes)

    status_val = str(ticket.get("status") or "open")
    end_ref = resolved_at if (status_val in ("resolved", "closed") and resolved_at) else current_time
    elapsed_minutes = max(0.0, (end_ref - created_at).total_seconds() / 60.0)
    remaining_minutes = round(target_minutes - elapsed_minutes, 1)
    response_remaining_minutes = round(response_target_minutes - elapsed_minutes, 1)

    existing_summary = ticket.get("ai_summary") if isinstance(ticket.get("ai_summary"), dict) else {}
    existing_sla = existing_summary.get("sla") if isinstance(existing_summary.get("sla"), dict) else {}
    escalation_history = list(existing_sla.get("escalation_history") or [])

    if status_val in ("resolved", "closed"):
        sla_state = "met" if elapsed_minutes <= target_minutes else "breached_resolved"
        response_sla_state = "met" if elapsed_minutes <= response_target_minutes else "breached_resolved"
        breach_warning = False
        deterministic_escalation = False
    elif remaining_minutes <= 0:
        sla_state = "breached"
        response_sla_state = "breached"
        breach_warning = True
        deterministic_escalation = True
    elif remaining_minutes <= max(5.0, target_minutes * 0.25):
        sla_state = "at_risk"
        response_sla_state = "breached" if response_remaining_minutes <= 0 else "on_track"
        breach_warning = True
        deterministic_escalation = False
    else:
        sla_state = "on_track"
        response_sla_state = (
            "breached"
            if (status_val == "open" and response_remaining_minutes <= 0)
            else "at_risk"
            if (status_val == "open" and response_remaining_minutes <= max(2.0, response_target_minutes * 0.25))
            else "on_track"
        )
        breach_warning = response_sla_state in ("at_risk", "breached")
        deterministic_escalation = False

    if status_val == "escalated" and not escalation_history:
        escalation_history.append(
            {
                "timestamp": str(ticket.get("updated_at") or current_time.isoformat()),
                "trigger": "workflow_escalation",
                "reason": existing_summary.get("escalation_reason") or "Ticket escalated for specialist review",
            }
        )

    return {
        "priority": priority,
        "target_minutes": target_minutes,
        "resolution_target_minutes": target_minutes,
        "response_target_minutes": response_target_minutes,
        "response_remaining_minutes": response_remaining_minutes,
        "response_deadline_at": response_deadline_dt.isoformat(),
        "response_sla_state": response_sla_state,
        "elapsed_minutes": round(elapsed_minutes, 1),
        "remaining_minutes": remaining_minutes,
        "deadline_at": deadline_dt.isoformat(),
        "sla_state": sla_state,
        "breach_warning": breach_warning,
        "deterministic_escalation_triggered": deterministic_escalation,
        "ai_escalation_recommended": bool(ai_escalation_recommended),
        "escalation_history": escalation_history,
    }


def get_sla_and_workload_summary(db: SupabaseClient) -> dict[str, Any]:
    """Compute live SLA status, breach alerts, and department workload distribution."""
    full_policy = get_sla_full_policy(db)
    sla_targets = full_policy["resolution_minutes"]
    resp_targets = full_policy["response_minutes"]
    tickets = _safe_select(db, "tickets", order="created_at.desc", limit=250)

    department_stats: dict[str, dict[str, Any]] = {}
    at_risk_tickets: list[dict[str, Any]] = []
    breached_count = 0
    at_risk_count = 0
    active_count = 0

    for t in tickets:
        summary = t.get("ai_summary") if isinstance(t.get("ai_summary"), dict) else {}
        pred = summary.get("predictive_intelligence") if isinstance(summary.get("predictive_intelligence"), dict) else {}
        ai_rec = pred.get("escalation_risk") in ("high", "critical")
        sla_info = compute_ticket_sla_state(
            t,
            sla_targets,
            ai_escalation_recommended=ai_rec,
            response_targets=resp_targets,
        )

        dept = str(t.get("department") or "customer_care")
        d_entry = department_stats.setdefault(
            dept,
            {
                "department": dept,
                "active_tickets": 0,
                "resolved_tickets": 0,
                "escalated_tickets": 0,
                "breached_count": 0,
                "at_risk_count": 0,
            },
        )
        if t.get("status") in ("resolved", "closed"):
            d_entry["resolved_tickets"] += 1
        else:
            active_count += 1
            d_entry["active_tickets"] += 1
            if t.get("status") == "escalated":
                d_entry["escalated_tickets"] += 1
            if sla_info["sla_state"] == "breached":
                breached_count += 1
                d_entry["breached_count"] += 1
                at_risk_tickets.append(
                    {
                        "ticket_id": t["id"],
                        "ticket_number": t["ticket_number"],
                        "subject": t["subject"],
                        "department": dept,
                        "priority": t.get("priority", "medium"),
                        "status": t.get("status"),
                        **sla_info,
                    }
                )
            elif sla_info["sla_state"] == "at_risk":
                at_risk_count += 1
                d_entry["at_risk_count"] += 1
                at_risk_tickets.append(
                    {
                        "ticket_id": t["id"],
                        "ticket_number": t["ticket_number"],
                        "subject": t["subject"],
                        "department": dept,
                        "priority": t.get("priority", "medium"),
                        "status": t.get("status"),
                        **sla_info,
                    }
                )

    workloads = sorted(
        department_stats.values(),
        key=lambda row: (row["breached_count"], row["active_tickets"]),
        reverse=True,
    )
    return {
        "sla_targets_minutes": sla_targets,
        "response_targets_minutes": resp_targets,
        "summary": {
            "total_tickets": len(tickets),
            "active_tickets": active_count,
            "breached_active": breached_count,
            "at_risk_active": at_risk_count,
        },
        "department_workloads": workloads,
        "sla_watch_tickets": at_risk_tickets[:25],
    }


def run_deterministic_sla_escalation_sweep(
    db: SupabaseClient, *, triggered_by: str
) -> dict[str, Any]:
    """Enforce deterministic SLA breach escalations on active open/in_progress/awaiting_customer tickets."""
    full_policy = get_sla_full_policy(db)
    sla_targets = full_policy["resolution_minutes"]
    resp_targets = full_policy["response_minutes"]
    tickets = _safe_select(db, "tickets", order="created_at.asc", limit=250)
    escalated_tickets: list[dict[str, Any]] = []
    now = datetime.now(timezone.utc)

    for t in tickets:
        if t.get("status") not in ("open", "in_progress", "awaiting_customer"):
            continue
        sla_info = compute_ticket_sla_state(t, sla_targets, now=now, response_targets=resp_targets)
        if not sla_info["deterministic_escalation_triggered"]:
            continue

        reason = (
            f"Deterministic SLA breach: elapsed {sla_info['elapsed_minutes']}m exceeded "
            f"{sla_info['target_minutes']}m target for priority '{sla_info['priority']}'."
        )
        history = list(sla_info["escalation_history"])
        history.append(
            {
                "timestamp": now.isoformat(),
                "trigger": f"deterministic_sla_sweep:{triggered_by}",
                "reason": reason,
            }
        )
        sla_info["escalation_history"] = history
        summary = dict(t.get("ai_summary") or {}) if isinstance(t.get("ai_summary"), dict) else {}
        summary["sla"] = sla_info
        summary["escalation_reason"] = reason

        updated = transition_ticket_status(
            db,
            t,
            "escalated",
            customer_safe_status="Your request has been prioritized for specialist support review.",
            internal_fields={"ai_summary": summary},
        )
        escalated_tickets.append(
            {
                "ticket_id": updated["id"],
                "ticket_number": updated["ticket_number"],
                "reason": reason,
            }
        )
        _safe_insert(
            db,
            "sla_events",
            {
                "ticket_id": t["id"],
                "event_type": "deterministic_escalation",
                "priority": sla_info["priority"],
                "elapsed_minutes": int(round(sla_info["elapsed_minutes"])),
                "target_minutes": int(sla_info["target_minutes"]),
                "triggered_by": triggered_by,
                "notes": reason,
            },
        )
        try:
            flush_ai_events(
                db,
                [
                    build_ai_event_payload(
                        orchestrator_run_id=str(summary.get("orchestrator_run_id") or t["id"]),
                        ticket_id=t["id"],
                        agent_name="orchestrator",
                        operation="deterministic_sla_escalation",
                        input_summary=f"Priority={sla_info['priority']}, Target={sla_info['target_minutes']}m",
                        findings=reason,
                        decision="escalate_sla_breach",
                        human_handover=True,
                    )
                ],
            )
        except Exception:
            pass

    return {
        "escalated_count": len(escalated_tickets),
        "escalated_tickets": escalated_tickets,
        "sla_targets_minutes": sla_targets,
    }


# ---------------------------------------------------------------------------
# Innovation 7 — Customer Memory & Conversation Intelligence
# ---------------------------------------------------------------------------

def get_customer_memory_prefs(db: SupabaseClient, customer_id: str) -> dict[str, Any]:
    """Read authorized customer memory preferences / admin corrections cleanly."""
    ctx_rows = _safe_select(
        db,
        "customer_support_context",
        filters={"customer_id": f"eq.{customer_id}"},
        limit=1,
    )
    if ctx_rows:
        r = ctx_rows[0]
        return {
            "communication_preference": r.get("communication_preference", "standard_concise"),
            "retention_opt_out": bool(r.get("retention_opt_out", False)),
            "corrected_notes": r.get("corrected_notes", ""),
            "updated_at": r.get("updated_at"),
        }

    rows = _safe_select(
        db,
        "system_config",
        columns="key,value_json,updated_at",
        filters={"key": f"eq.customer_memory_prefs:{customer_id}"},
        limit=1,
    )
    if rows and isinstance(rows[0].get("value_json"), dict):
        return {
            "communication_preference": rows[0]["value_json"].get("communication_preference", "standard_concise"),
            "retention_opt_out": bool(rows[0]["value_json"].get("retention_opt_out", False)),
            "corrected_notes": rows[0]["value_json"].get("corrected_notes", ""),
            "updated_at": rows[0].get("updated_at"),
        }
    return {
        "communication_preference": "standard_concise",
        "retention_opt_out": False,
        "corrected_notes": "",
        "updated_at": None,
    }


def update_customer_memory_prefs(
    db: SupabaseClient,
    customer_id: str,
    *,
    communication_preference: str | None = None,
    corrected_notes: str | None = None,
    retention_opt_out: bool | None = None,
    updated_by: str,
) -> dict[str, Any]:
    """Update or correct customer memory preference/notes cleanly per customer_id."""
    current = get_customer_memory_prefs(db, customer_id)
    next_val = {
        "communication_preference": communication_preference or current["communication_preference"],
        "corrected_notes": current["corrected_notes"] if corrected_notes is None else corrected_notes.strip(),
        "retention_opt_out": current["retention_opt_out"] if retention_opt_out is None else bool(retention_opt_out),
    }
    now_iso = datetime.now(timezone.utc).isoformat()
    key = f"customer_memory_prefs:{customer_id}"
    payload = {
        "value_json": next_val,
        "description": f"Scoped customer memory preferences corrected by {updated_by}",
        "updated_at": now_iso,
    }
    existing = _safe_select(
        db, "system_config", columns="key", filters={"key": f"eq.{key}"}, limit=1
    )
    if existing:
        db.update("system_config", {"key": f"eq.{key}"}, payload)
    else:
        db.insert("system_config", {"key": key, **payload})

    ctx_existing = _safe_select(
        db, "customer_support_context", columns="customer_id", filters={"customer_id": f"eq.{customer_id}"}, limit=1
    )
    ctx_payload = {
        "customer_id": customer_id,
        **next_val,
        "updated_by": updated_by,
        "updated_at": now_iso,
    }
    if ctx_existing:
        _safe_update(db, "customer_support_context", {"customer_id": f"eq.{customer_id}"}, ctx_payload)
    else:
        _safe_insert(db, "customer_support_context", ctx_payload)
    return {**next_val, "updated_at": now_iso}


def build_customer_memory_context(
    db: SupabaseClient,
    *,
    customer_id: str,
    current_ticket_id: str,
    subject: str,
    description: str,
    category_hint: str | None = None,
    order_id: str | None = None,
    payment_id: str | None = None,
) -> dict[str, Any]:
    """Build strictly customer-scoped memory context from prior tickets & resolutions."""
    prefs = get_customer_memory_prefs(db, customer_id)
    if prefs.get("retention_opt_out"):
        return {
            "retention_opt_out": True,
            "prior_ticket_count": 0,
            "recent_tickets": [],
            "repeat_issue_detected": False,
            "reopened_complaint_detected": False,
            "previous_resolutions": [],
            "communication_preference": prefs["communication_preference"],
            "corrected_notes": prefs["corrected_notes"],
        }

    tickets = _safe_select(
        db,
        "tickets",
        columns="id,ticket_number,category,status,subject,order_id,payment_id,customer_safe_status,created_at,resolved_at",
        filters={"customer_id": f"eq.{customer_id}"},
        order="created_at.desc",
        limit=20,
    )
    prior_tickets = [t for t in tickets if t.get("id") != current_ticket_id]
    refunds = _safe_select(
        db,
        "refunds",
        columns="refund_ref,amount,status,refund_type,created_at",
        filters={"customer_id": f"eq.{customer_id}"},
        order="created_at.desc",
        limit=10,
    )

    text_lower = f"{subject} {description}".lower()
    cur_tokens = {
        tok for tok in re.findall(r"[a-z0-9]{3,}", text_lower) if tok not in _STOPWORDS
    }
    repeat_phrases = (
        "happening again",
        "again",
        "same issue",
        "same problem",
        "still not",
        "already contacted",
        "previously",
        "before",
        "second time",
    )
    has_repeat_cue = any(p in text_lower for p in repeat_phrases)

    matching_prior: list[dict[str, Any]] = []
    reopened_detected = False
    for pt in prior_tickets:
        pt_text = f"{pt.get('subject', '')} {pt.get('category', '')}".lower()
        pt_tokens = {tok for tok in re.findall(r"[a-z0-9]{3,}", pt_text) if tok not in _STOPWORDS}
        same_ref = bool(
            (order_id and pt.get("order_id") == order_id)
            or (payment_id and pt.get("payment_id") == payment_id)
        )
        same_cat = bool(category_hint and pt.get("category") == category_hint)
        token_overlap = len(cur_tokens & pt_tokens) >= 2
        if same_ref or same_cat or token_overlap:
            matching_prior.append(pt)
            if pt.get("status") in ("resolved", "closed"):
                reopened_detected = True

    repeat_issue_detected = bool(matching_prior or (has_repeat_cue and prior_tickets))

    recent_tickets = [
        {
            "ticket_number": pt.get("ticket_number"),
            "category": pt.get("category"),
            "status": pt.get("status"),
            "subject": pt.get("subject"),
            "customer_safe_status": pt.get("customer_safe_status"),
            "created_at": pt.get("created_at"),
        }
        for pt in prior_tickets[:5]
    ]
    previous_resolutions = [
        {
            "refund_ref": r.get("refund_ref"),
            "amount": r.get("amount"),
            "status": r.get("status"),
            "refund_type": r.get("refund_type"),
            "created_at": r.get("created_at"),
        }
        for r in refunds[:5]
    ]
    previously_attempted_resolutions = [
        {
            "ticket_number": pt.get("ticket_number"),
            "category": pt.get("category"),
            "status": pt.get("status"),
            "resolution_outcome": pt.get("customer_safe_status") or "Reviewed",
            "created_at": pt.get("created_at"),
        }
        for pt in prior_tickets[:5]
    ]

    return {
        "retention_opt_out": False,
        "prior_ticket_count": len(prior_tickets),
        "matching_prior_count": len(matching_prior),
        "recent_tickets": recent_tickets,
        "repeat_issue_detected": repeat_issue_detected,
        "reopened_complaint_detected": reopened_detected,
        "previous_resolutions": previous_resolutions,
        "previously_attempted_resolutions": previously_attempted_resolutions,
        "communication_preference": prefs["communication_preference"],
        "corrected_notes": prefs["corrected_notes"],
    }


# ---------------------------------------------------------------------------
# Innovation 1 — Predictive Ticket Intelligence
# ---------------------------------------------------------------------------

def compute_predictive_intelligence(
    db: SupabaseClient,
    *,
    ticket: dict[str, Any],
    understanding: dict[str, Any],
    classification: dict[str, Any],
    customer_memory: dict[str, Any],
    sla_info: dict[str, Any],
) -> dict[str, Any]:
    """Predict escalation/breach/reopen risk tiers from observable features & history.

    Explicitly avoids pretending heuristic risk tiers are calibrated ML probabilities.
    """
    historical = _safe_select(
        db,
        "tickets",
        columns="id,status,priority,category",
        limit=200,
    )
    sample_size = len(historical)
    historical_esc_rate: float | None = None
    if sample_size >= 5:
        esc_cnt = sum(1 for t in historical if t.get("status") in ("escalated", "pending_approval"))
        historical_esc_rate = round(esc_cnt / sample_size, 2)

    frustration = float(understanding.get("frustration_score") or 0.0)
    priority = str(classification.get("priority") or "medium").lower()
    confidence = float(classification.get("confidence") or 0.8)
    secondary_count = len(classification.get("secondary_issues") or [])
    repeat_complaint = bool(customer_memory.get("repeat_issue_detected"))
    reopened = bool(customer_memory.get("reopened_complaint_detected"))
    customer_id = ticket.get("customer_id")
    cust_payments = (
        _safe_select(
            db,
            "payments",
            columns="id,status,order_id",
            filters={"customer_id": f"eq.{customer_id}"},
            limit=25,
        )
        if customer_id
        else []
    )
    orphan_or_failed = [
        p
        for p in cust_payments
        if p.get("status") == "failed" or (p.get("status") == "succeeded" and not p.get("order_id"))
    ]

    drivers: list[str] = []
    score = 0.15
    if frustration >= 0.65:
        score += 0.25
        drivers.append(f"High frustration score ({frustration:.2f})")
    elif frustration >= 0.40:
        score += 0.12
        drivers.append(f"Moderate frustration ({frustration:.2f})")

    if repeat_complaint:
        score += 0.20
        drivers.append("Repeat complaint detected in customer history")
    if reopened:
        score += 0.15
        drivers.append("Follow-up on previously resolved/closed issue")
    if priority in ("high", "critical"):
        score += 0.18
        drivers.append(f"Elevated priority ({priority})")
    if secondary_count >= 1:
        score += 0.10
        drivers.append(f"Multi-issue ticket (+{secondary_count} secondary labels)")
    if confidence < 0.72:
        score += 0.15
        drivers.append(f"Low classification confidence ({confidence:.2f})")
    if sla_info.get("sla_state") in ("at_risk", "breached"):
        score += 0.20
        drivers.append(f"SLA state is {sla_info['sla_state']}")
    if orphan_or_failed:
        score += 0.12
        drivers.append(f"{len(orphan_or_failed)} unlinked/failed payment incident(s) on account")

    risk_score = round(min(1.0, score), 2)
    if risk_score >= 0.75:
        escalation_risk = "critical"
        prediction_result = "Critical escalation likelihood — immediate specialist triage advised"
        recommended_action = "Immediate human support specialist intervention"
    elif risk_score >= 0.50:
        escalation_risk = "elevated"
        prediction_result = "Elevated attention required — monitor closely against SLA"
        recommended_action = "Human support review prioritized"
    else:
        escalation_risk = "low"
        prediction_result = "Low escalation likelihood — routine policy resolution"
        recommended_action = "Automated policy resolution with independent validation"

    resolution_complexity = (
        "high"
        if (secondary_count >= 2 or len(orphan_or_failed) >= 2 or reopened or confidence < 0.72)
        else "medium"
        if (secondary_count == 1 or repeat_complaint or priority in ("high", "critical"))
        else "low"
    )

    sla_breach_risk = (
        "high"
        if (sla_info.get("sla_state") in ("breached", "at_risk") or (priority == "critical" and frustration >= 0.5))
        else "elevated"
        if (priority == "high" or secondary_count >= 1)
        else "low"
    )
    reopen_risk = (
        "high"
        if (reopened or repeat_complaint)
        else "elevated"
        if (confidence < 0.75 or secondary_count >= 2)
        else "low"
    )
    used_drivers = drivers or ["Standard single-issue baseline"]
    explanation = (
        f"Heuristic risk tier '{escalation_risk}' ({resolution_complexity} complexity) derived from "
        f"{', '.join(used_drivers[:3])} across {sample_size} historical tickets (uncalibrated score)."
    )

    return {
        "prediction_result": prediction_result,
        "escalation_risk": escalation_risk,
        "escalation_score": risk_score,
        "sla_breach_risk": sla_breach_risk,
        "reopen_risk": reopen_risk,
        "resolution_complexity": resolution_complexity,
        "repeat_complaint": repeat_complaint,
        "recommended_action": recommended_action,
        "explanation": explanation,
        "risk_drivers": used_drivers,
        "historical_outcome_sample_size": sample_size,
        "historical_escalation_rate_observed": historical_esc_rate,
        "probability_calibrated": False,
        "model_type": "feature_risk_heuristic_v2",
        "calibration_note": (
            "Heuristic risk tier derived from customer history and ticket signals — "
            "not an ML-calibrated probability."
        ),
    }


# ---------------------------------------------------------------------------
# Innovation 11 — Neutral AI Fraud & Abuse Signal Detection
# ---------------------------------------------------------------------------

def evaluate_ticket_fraud_signals(
    db: SupabaseClient,
    *,
    customer_id: str,
    ticket: dict[str, Any],
    understanding: dict[str, Any],
    investigation_findings: dict[str, Any],
) -> dict[str, Any]:
    """Flag neutral risk indicators for human review without auto-labeling customers fraudulent."""
    customer_tickets = _safe_select(
        db,
        "tickets",
        columns="id,ticket_number,payment_id,order_id,subject,description,created_at",
        filters={"customer_id": f"eq.{customer_id}"},
        limit=50,
    )
    customer_orders = _safe_select(
        db,
        "orders",
        columns="id,order_number,status,total_amount,checkout_ref",
        filters={"customer_id": f"eq.{customer_id}"},
        limit=50,
    )
    customer_payments = _safe_select(
        db,
        "payments",
        columns="id,payment_ref,order_id,checkout_ref,amount,status",
        filters={"customer_id": f"eq.{customer_id}"},
        limit=50,
    )

    indicators: list[dict[str, Any]] = []
    score = 0

    # 1. Repeated refund/claim tickets targeting the same payment_id
    target_payment_id = investigation_findings.get("target_payment_id") or ticket.get("payment_id")
    if target_payment_id:
        same_pay_tickets = [
            t for t in customer_tickets if t.get("payment_id") == target_payment_id
        ]
        if len(same_pay_tickets) >= 2:
            score += 30
            indicators.append(
                {
                    "code": "repeated_payment_claim",
                    "severity": "medium",
                    "detail": (
                        f"{len(same_pay_tickets)} tickets on this account reference payment {target_payment_id}."
                    ),
                }
            )

    # 2. Multiple claims linked to the same checkout_ref / order
    target_order_id = investigation_findings.get("target_order_id") or ticket.get("order_id")
    if target_order_id:
        same_ord_tickets = [
            t for t in customer_tickets if t.get("order_id") == target_order_id
        ]
        if len(same_ord_tickets) >= 2:
            score += 20
            indicators.append(
                {
                    "code": "multiple_claims_same_order",
                    "severity": "low",
                    "detail": (
                        f"{len(same_ord_tickets)} separate tickets link to order {target_order_id}."
                    ),
                }
            )

    # 3. Duplicate transaction / UTR reference submitted across multiple distinct tickets
    tx_ref = understanding.get("extracted_transaction_ref")
    if tx_ref:
        matching_tx_tickets = [
            t
            for t in customer_tickets
            if tx_ref.lower() in f"{t.get('subject', '')} {t.get('description', '')}".lower()
        ]
        if len(matching_tx_tickets) >= 2:
            score += 35
            indicators.append(
                {
                    "code": "duplicate_transaction_reference",
                    "severity": "high",
                    "detail": (
                        f"Transaction/UTR reference '{tx_ref}' appears across {len(matching_tx_tickets)} distinct tickets."
                    ),
                }
            )

    # 4. Unusual repeated cancellation pattern
    cancelled_orders = [o for o in customer_orders if o.get("status") == "cancelled"]
    if len(cancelled_orders) >= 3:
        score += 20
        indicators.append(
            {
                "code": "repeated_cancellations",
                "severity": "low",
                "detail": f"Account has {len(cancelled_orders)} cancelled orders.",
            }
        )

    # 5. Inconsistent customer-provided evidence vs DB records
    claimed_amt = understanding.get("extracted_amount")
    if target_payment_id and isinstance(claimed_amt, (int, float)):
        pay = next((p for p in customer_payments if p.get("id") == target_payment_id), None)
        if pay and abs(float(pay.get("amount") or 0) - float(claimed_amt)) >= 1.0:
            score += 30
            indicators.append(
                {
                    "code": "claimed_amount_mismatch",
                    "severity": "medium",
                    "detail": (
                        f"Customer claimed INR {float(claimed_amt):.2f}, whereas payment "
                        f"{pay.get('payment_ref')} recorded INR {float(pay.get('amount') or 0):.2f}."
                    ),
                }
            )
    if investigation_findings.get("conflicts_detected"):
        score += 25
        indicators.append(
            {
                "code": "conflicting_evidence",
                "severity": "medium",
                "detail": "Customer claim conflicts with verified payment/order state.",
            }
        )

    # 6. Multiple refund records associated with one transaction & payment/refund velocity combinations
    cust_refunds = _safe_select(
        db,
        "refunds",
        columns="id,payment_id,amount,status,created_at",
        filters={"customer_id": f"eq.{customer_id}"},
        limit=50,
    )
    if target_payment_id:
        refunds_on_pay = [r for r in cust_refunds if r.get("payment_id") == target_payment_id]
        if len(refunds_on_pay) >= 2:
            score += 35
            indicators.append(
                {
                    "code": "multiple_refunds_same_payment",
                    "severity": "high",
                    "detail": (
                        f"{len(refunds_on_pay)} refund records reference payment {target_payment_id}."
                    ),
                }
            )
    if len(customer_payments) >= 3 and len(cust_refunds) >= 2 and len(cancelled_orders) >= 2:
        score += 20
        indicators.append(
            {
                "code": "unusual_payment_refund_combination",
                "severity": "medium",
                "detail": (
                    f"Account combines {len(customer_payments)} payments, {len(cust_refunds)} refunds, "
                    f"and {len(cancelled_orders)} cancellations."
                ),
            }
        )

    bounded_score = min(100, score)
    if bounded_score >= 55:
        risk_level = "high"
    elif bounded_score >= 30:
        risk_level = "medium"
    elif bounded_score > 0:
        risk_level = "low"
    else:
        risk_level = "none"

    recommended_investigation = (
        "Audit duplicate payment/UTR claims against gateway capture status before approving manual refunds; do not block valid orders without verification."
        if indicators
        else "No additional risk investigation needed."
    )

    return {
        "risk_level": risk_level,
        "risk_score": bounded_score,
        "indicators": indicators,
        "requires_human_review": risk_level in ("medium", "high"),
        "recommended_investigation": recommended_investigation,
        "review_status": "pending_review" if indicators else "cleared",
        "auto_labeled_fraud": False,
        "review_notice": (
            "Neutral risk indicators for specialist review only — never automatically flags a customer as fraudulent."
        ),
    }


def update_fraud_signal_review(
    db: SupabaseClient,
    *,
    ticket_id: str,
    admin_id: str,
    review_status: str,
    review_notes: str = "",
) -> dict[str, Any] | None:
    """Persist human specialist review status for a flagged ticket risk signal."""
    ticket = db.select_one("tickets", filters={"id": f"eq.{ticket_id}"})
    if not ticket:
        return None
    summary = dict(ticket.get("ai_summary") or {}) if isinstance(ticket.get("ai_summary"), dict) else {}
    fraud = dict(summary.get("fraud_signals") or {})
    fraud["review_status"] = review_status
    fraud["review_notes"] = review_notes.strip()
    summary["fraud_signals"] = fraud
    db.update("tickets", filters={"id": f"eq.{ticket_id}"}, payload={"ai_summary": summary})

    _safe_update(
        db,
        "fraud_risk_signals",
        filters={"ticket_id": f"eq.{ticket_id}"},
        payload={
            "review_status": review_status,
            "reviewed_by_admin_id": admin_id,
            "review_notes": review_notes.strip(),
        },
    )
    return {"ticket_id": ticket_id, "review_status": review_status, "review_notes": review_notes.strip()}


def persist_ticket_intelligence_tables(
    db: SupabaseClient,
    *,
    ticket: dict[str, Any],
    classification: dict[str, Any],
    predictive: dict[str, Any],
    fraud_signals: dict[str, Any],
    is_new_ticket: bool = False,
) -> None:
    """Best-effort persistence into normalized prediction/label/fraud tables (falls back cleanly if unmigrated)."""
    tid = ticket["id"]
    cid = ticket["customer_id"]

    pred_payload = {
        "ticket_id": tid,
        "customer_id": cid,
        "prediction_result": predictive.get("prediction_result", "Evaluated"),
        "escalation_risk": predictive.get("escalation_risk", "low"),
        "escalation_score": predictive.get("escalation_score", 0.15),
        "sla_breach_risk": predictive.get("sla_breach_risk", "low"),
        "reopen_risk": predictive.get("reopen_risk", "low"),
        "resolution_complexity": predictive.get("resolution_complexity", "low"),
        "repeat_complaint": bool(predictive.get("repeat_complaint")),
        "recommended_action": predictive.get("recommended_action", ""),
        "explanation": predictive.get("explanation", ""),
        "supporting_evidence": predictive.get("risk_drivers", []),
        "probability_calibrated": False,
        "model_type": predictive.get("model_type", "feature_risk_heuristic_v2"),
    }
    if is_new_ticket:
        _safe_insert(db, "ticket_predictions", pred_payload)
    elif not _safe_update(db, "ticket_predictions", {"ticket_id": f"eq.{tid}"}, pred_payload):
        _safe_insert(db, "ticket_predictions", pred_payload)

    label_rows = [
        {
            "ticket_id": tid,
            "category": str(lbl.get("label") or ""),
            "department": classification.get("department", "customer_care"),
            "label_role": (
                str(lbl.get("role") or "secondary")
                if str(lbl.get("role") or "secondary") in ("primary", "secondary", "additional")
                else "secondary"
            ),
            "confidence": classification.get("confidence"),
            "cues": lbl.get("cues", []),
        }
        for lbl in (classification.get("all_labels") or [])
        if str(lbl.get("label") or "")
    ]
    if label_rows:
        try:
            db.insert("ticket_issue_labels", label_rows)
        except Exception:
            pass

    if fraud_signals.get("indicators"):
        f_payload = {
            "ticket_id": tid,
            "customer_id": cid,
            "risk_level": fraud_signals.get("risk_level", "low"),
            "risk_score": int(fraud_signals.get("risk_score") or 0),
            "indicators": fraud_signals.get("indicators", []),
            "recommended_investigation": fraud_signals.get("recommended_investigation", ""),
            "review_status": fraud_signals.get("review_status", "pending_review"),
        }
        if is_new_ticket:
            _safe_insert(db, "fraud_risk_signals", f_payload)
        elif not _safe_update(db, "fraud_risk_signals", {"ticket_id": f"eq.{tid}"}, f_payload):
            _safe_insert(db, "fraud_risk_signals", f_payload)


def list_risk_signals_for_admin(db: SupabaseClient) -> list[dict[str, Any]]:
    """Return tickets with neutral risk indicators for internal specialist review."""
    tickets = _safe_select(db, "tickets", order="created_at.desc", limit=150)
    flagged: list[dict[str, Any]] = []
    for t in tickets:
        summary = t.get("ai_summary") if isinstance(t.get("ai_summary"), dict) else {}
        fraud = summary.get("fraud_signals") if isinstance(summary.get("fraud_signals"), dict) else {}
        if fraud.get("indicators"):
            flagged.append(
                {
                    "ticket_id": t["id"],
                    "ticket_number": t["ticket_number"],
                    "customer_id": t["customer_id"],
                    "subject": t["subject"],
                    "status": t["status"],
                    "risk_level": fraud.get("risk_level", "low"),
                    "risk_score": fraud.get("risk_score", 0),
                    "requires_human_review": bool(fraud.get("requires_human_review")),
                    "review_status": fraud.get("review_status", "pending_review"),
                    "recommended_investigation": fraud.get("recommended_investigation", ""),
                    "indicators": fraud.get("indicators", []),
                    "created_at": t.get("created_at"),
                }
            )
    flagged.sort(key=lambda x: x["risk_score"], reverse=True)
    return flagged

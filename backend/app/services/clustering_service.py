"""Milestone 9: Semantic Complaint Clustering & Verified Root-Cause Investigation.

Converts customer complaints into normalized semantic embeddings (via Gemini
embedContent when available or deterministic domain-concept + hashed n-gram
vectors offline), assigns tickets to semantically matching clusters by cosine
similarity, tracks cluster growth over time, triggers Investigation Agent checks
when clusters grow beyond the configured threshold, and promotes verified shared
backend root causes into internal Incidents while rejecting false alarms.
"""

from datetime import datetime, timezone
import hashlib
import math
import re
import secrets
from typing import Any
import uuid

from app.ai.gemini_client import GeminiClient, get_gemini_client
from app.core.config import get_settings
from app.db.supabase_client import SupabaseClient
from app.orchestrator.event_logger import (
    build_ai_event_payload,
    flush_ai_events,
    log_ai_event,
)

LOCAL_EMBED_DIM = 128
CONCEPT_AXES = 24
HASH_OFFSET = CONCEPT_AXES
HASH_DIMS = LOCAL_EMBED_DIM - CONCEPT_AXES  # 104 dimensions

# Weighted semantic concept groups capture synonym-rich complaint meanings
_SEMANTIC_CONCEPTS: list[tuple[int, float, tuple[str, ...]]] = [
    (
        0,
        3.4,
        (
            "paid",
            "pay",
            "payment",
            "deducted",
            "debited",
            "charged",
            "captured",
            "money",
            "amount",
            "upi",
            "card",
            "netbanking",
            "transaction",
            "wallet",
            "taken",
            "sent",
        ),
    ),
    (
        1,
        3.6,
        (
            "missing",
            "not created",
            "never created",
            "wasnt created",
            "wasn't created",
            "without creating",
            "failed to create",
            "didnt create",
            "didn't create",
            "no order",
            "not showing",
            "isn't showing",
            "isnt showing",
            "never appeared",
            "not appeared",
            "disappeared",
            "empty",
            "absent",
            "not generated",
            "without order",
            "order failed",
            "wasnt placed",
            "wasn't placed",
            "not placed",
            "order creation",
            "uncreated",
        ),
    ),
    (
        2,
        4.2,
        (
            "twice",
            "double",
            "duplicate",
            "two times",
            "charged again",
            "billed twice",
            "debited twice",
            "deducted twice",
            "dual charge",
        ),
    ),
    (
        3,
        4.2,
        (
            "delivery",
            "delayed",
            "delay",
            "late",
            "transit",
            "hub",
            "stuck",
            "courier",
            "shipment",
            "shipping",
            "parcel",
            "package",
            "tracking",
            "dispatch",
            "dispatched",
            "arrived",
            "arriving",
        ),
    ),
    (
        4,
        3.6,
        (
            "refund",
            "refunded",
            "reimburse",
            "reimbursement",
            "money back",
            "pending refund",
            "refund status",
        ),
    ),
    (
        5,
        3.2,
        ("cancel", "cancelled", "canceled", "cancellation"),
    ),
    (
        6,
        1.4,
        ("checkout", "gateway", "callback", "froze", "timeout", "timed out", "session"),
    ),
    (
        7,
        0.9,
        ("help", "check", "issue", "problem", "support", "please"),
    ),
]

_STOPWORDS = {
    "i",
    "me",
    "my",
    "the",
    "a",
    "an",
    "for",
    "to",
    "of",
    "in",
    "on",
    "and",
    "or",
    "but",
    "is",
    "was",
    "are",
    "were",
    "with",
    "from",
    "that",
    "this",
    "it",
    "please",
    "via",
    "still",
    "yet",
    "has",
    "have",
    "had",
    "been",
    "be",
}


def _gen_cluster_code() -> str:
    stamp = datetime.now(timezone.utc).strftime("%y%m%d%H%M%S")
    suffix = secrets.token_hex(2).upper()
    return f"ZND-CLU-{stamp}-{suffix}"


def _gen_incident_code() -> str:
    stamp = datetime.now(timezone.utc).strftime("%y%m%d%H%M%S")
    suffix = secrets.token_hex(2).upper()
    return f"ZND-INC-{stamp}-{suffix}"


def get_clustering_config(db: SupabaseClient) -> dict[str, Any]:
    """Read similarity threshold and growth auto-investigation size from system_config."""
    settings = get_settings()
    defaults = {
        "similarity_threshold": float(settings.clustering_similarity_threshold),
        "auto_investigate_cluster_size": 3,
    }
    row = db.select_one(
        "system_config",
        columns="key,value_json",
        filters={"key": "eq.semantic_clustering"},
    )
    if row and isinstance(row.get("value_json"), dict):
        cfg = row["value_json"]
        if isinstance(cfg.get("similarity_threshold"), (int, float)):
            defaults["similarity_threshold"] = float(cfg["similarity_threshold"])
        if isinstance(cfg.get("auto_investigate_cluster_size"), int):
            defaults["auto_investigate_cluster_size"] = int(
                cfg["auto_investigate_cluster_size"]
            )
    return defaults


def _normalize_complaint_text(
    subject: str, description: str, category: str | None = None
) -> str:
    """Strip noisy IDs/amounts/refs so embeddings focus on underlying issue semantics."""
    combined = f"{subject} {description}".strip()
    cleaned = re.sub(r"ZND-(?:TKT|ORD|PAY|REF|TRK|SKU|INC|CLU)-[A-Z0-9-]+", "", combined, flags=re.I)
    cleaned = re.sub(r"CHK-[A-Z0-9-]+", "", cleaned, flags=re.I)
    cleaned = re.sub(r"(?:₹|rs\.?|inr)\s*\d+(?:\.\d+)?", "AMOUNT", cleaned, flags=re.I)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if category and category.lower() not in ("general", "unknown", ""):
        return f"[{category.lower()}] {cleaned}"
    return cleaned


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 0.0:
        return [1.0] + [0.0] * (len(vec) - 1) if vec else []
    return [round(v / norm, 6) for v in vec]


def build_local_semantic_embedding(text: str) -> list[float]:
    """Build deterministic 128-dim unit vector from domain semantic concepts & hashed n-grams."""
    vec = [0.0] * LOCAL_EMBED_DIM
    lowered = text.lower()

    # 1. Domain semantic concept axes (heavily weighted so paraphrases align cleanly)
    for axis, weight, phrases in _SEMANTIC_CONCEPTS:
        matched = False
        for phrase in phrases:
            if " " in phrase:
                if phrase in lowered:
                    matched = True
                    break
            else:
                if re.search(rf"\b{re.escape(phrase)}\b", lowered):
                    matched = True
                    break
        if matched:
            vec[axis] += weight

    # 2. Hashed word unigrams, bigrams, and character 4-grams across remaining dimensions
    tokens = [
        tok
        for tok in re.findall(r"[a-z0-9']+", lowered)
        if tok not in _STOPWORDS and len(tok) > 1
    ]
    grams: list[tuple[str, float]] = []
    for tok in tokens:
        grams.append((f"w:{tok}", 0.22))
        if len(tok) >= 4:
            for idx in range(len(tok) - 3):
                grams.append((f"c:{tok[idx:idx+4]}", 0.08))
    for idx in range(len(tokens) - 1):
        grams.append((f"b:{tokens[idx]}_{tokens[idx+1]}", 0.25))

    for gram, w in grams:
        digest = hashlib.sha256(gram.encode("utf-8")).digest()
        bucket = HASH_OFFSET + (int.from_bytes(digest[:4], "big") % HASH_DIMS)
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[bucket] += sign * w

    return _l2_normalize(vec)


def compute_complaint_embedding(
    subject: str,
    description: str,
    *,
    category: str | None = None,
    gemini_client: GeminiClient | None = None,
    preferred_dim: int | None = None,
) -> list[float]:
    """Compute semantic vector via Gemini embedContent if matched, else local semantic vector."""
    normalized_text = _normalize_complaint_text(subject, description, category=category)
    local_vec = build_local_semantic_embedding(normalized_text)
    client = gemini_client or get_gemini_client()

    if preferred_dim != LOCAL_EMBED_DIM and client.is_configured:
        gem_vec = client.embed_text(
            normalized_text,
            task_type="SEMANTIC_SIMILARITY",
            output_dimensionality=256,
        )
        if gem_vec:
            gem_w = math.sqrt(0.6)
            loc_w = math.sqrt(0.4)
            return _l2_normalize([v * gem_w for v in gem_vec] + [v * loc_w for v in local_vec])

    return local_vec


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Compute cosine similarity between two equal-length float vectors."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(float(a) * float(b) for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(float(a) * float(a) for a in vec_a))
    norm_b = math.sqrt(sum(float(b) * float(b) for b in vec_b))
    if norm_a <= 0.0 or norm_b <= 0.0:
        return 0.0
    return max(-1.0, min(1.0, dot / (norm_a * norm_b)))


def _recompute_centroid(
    current_centroid: list[float] | None,
    current_count: int,
    new_vec: list[float],
) -> list[float]:
    """Compute updated normalized running centroid for a cluster."""
    if not current_centroid or len(current_centroid) != len(new_vec) or current_count <= 0:
        return list(new_vec)
    weighted = [
        ((float(c) * current_count) + float(v)) / (current_count + 1)
        for c, v in zip(current_centroid, new_vec)
    ]
    return _l2_normalize(weighted)


def _derive_cluster_label_and_summary(
    ticket: dict[str, Any],
    category: str,
    gemini_client: GeminiClient | None = None,
    use_llm: bool = True,
) -> tuple[str, str]:
    """Generate a concise cluster label and summary from complaint content."""
    subj = str(ticket.get("subject", "")).strip()
    desc = str(ticket.get("description", "")).strip()
    lowered = f"{subj} {desc}".lower()

    client = gemini_client or (get_gemini_client() if use_llm else None)
    if use_llm and client and client.is_configured:
        parsed = client.generate_json(
            system_instruction=(
                "You name semantic customer support complaint clusters. "
                "Return JSON with short 'label' (3-6 words) and 'summary' (1 concise sentence)."
            ),
            user_prompt=f"Category: {category}\nSubject: {subj}\nMessage: {desc}",
            temperature=0.1,
        )
        if parsed and isinstance(parsed.get("label"), str) and parsed["label"].strip():
            return (
                parsed["label"].strip()[:80],
                str(parsed.get("summary") or subj or "Clustered support complaints").strip()[:220],
            )

    if any(w in lowered for w in ("twice", "double", "duplicate")):
        return (
            "Duplicate Payment Charges",
            "Customers reporting duplicate or double charges for a single checkout.",
        )
    if any(w in lowered for w in ("delay", "delayed", "transit", "hub", "stuck", "courier")):
        return (
            "Shipment & Delivery Delays",
            "Customers reporting shipping delays or parcels stalled in transit hubs.",
        )
    if (
        any(w in lowered for w in ("paid", "deducted", "debited", "charged", "payment"))
        and any(w in lowered for w in ("order", "missing", "created", "showing", "empty"))
    ):
        return (
            "Payment Captured Without Order",
            "Customers reporting successful payments where the order record failed to appear.",
        )
    if "refund" in lowered:
        return (
            "Pending Refund Inquiries",
            "Customers following up on refund processing or completion status.",
        )

    fallback_label = subj[:64] if subj else f"{category.replace('_', ' ').title()} Complaints"
    return fallback_label, f"Clustered complaints related to: {subj or desc[:120]}"


def _gather_ticket_backend_records(
    db: SupabaseClient, member_tickets: list[dict[str, Any]]
) -> dict[str, Any]:
    """Collect verified backend payments, orders, deliveries, and system events for member tickets."""
    customer_ids = {t["customer_id"] for t in member_tickets if t.get("customer_id")}
    payments_by_id: dict[str, dict[str, Any]] = {}
    orders_by_id: dict[str, dict[str, Any]] = {}
    deliveries_by_id: dict[str, dict[str, Any]] = {}
    events_by_id: dict[str, dict[str, Any]] = {}

    for cid in customer_ids:
        for p in db.select("payments", filters={"customer_id": f"eq.{cid}"}):
            payments_by_id[p["id"]] = p
        for o in db.select("orders", filters={"customer_id": f"eq.{cid}"}):
            orders_by_id[o["id"]] = o
        for ev in db.select("system_events", filters={"customer_id": f"eq.{cid}"}):
            events_by_id[ev["id"]] = ev

    for o in orders_by_id.values():
        d = db.select_one("deliveries", filters={"order_id": f"eq.{o['id']}"})
        if d:
            deliveries_by_id[d["id"]] = d

    return {
        "payments": list(payments_by_id.values()),
        "orders": list(orders_by_id.values()),
        "deliveries": list(deliveries_by_id.values()),
        "system_events": list(events_by_id.values()),
        "orders_by_id": orders_by_id,
        "payments_by_id": payments_by_id,
    }


def _evaluate_common_root_cause(
    cluster: dict[str, Any],
    member_tickets: list[dict[str, Any]],
    records: dict[str, Any],
) -> dict[str, Any] | None:
    """Verify from backend DB rows whether clustered tickets share a real common failure cause."""
    payments = records["payments"]
    orders = records["orders"]
    deliveries = records["deliveries"]
    events = records["system_events"]

    orders_by_checkout = {
        o["checkout_ref"]: o for o in orders if o.get("checkout_ref")
    }
    orders_by_id = records["orders_by_id"]

    # Pattern 1: Succeeded payments missing order records (order creation failure)
    orphan_payments: list[dict[str, Any]] = []
    for t in member_tickets:
        cid = t["customer_id"]
        linked_pay = records["payments_by_id"].get(t.get("payment_id") or "")
        candidates = (
            [linked_pay]
            if linked_pay
            else [p for p in payments if p["customer_id"] == cid and p.get("status") == "succeeded"]
        )
        for p in candidates:
            if not p or p.get("status") != "succeeded":
                continue
            has_order = bool(
                (p.get("order_id") and p["order_id"] in orders_by_id)
                or (p.get("checkout_ref") and p["checkout_ref"] in orders_by_checkout)
            )
            if not has_order and p["id"] not in {x["id"] for x in orphan_payments}:
                orphan_payments.append(p)
                break

    orphan_customers = {p["customer_id"] for p in orphan_payments}
    if len(orphan_customers) >= 2 and len(orphan_payments) >= 2:
        failure_events = [
            ev
            for ev in events
            if ev.get("event_type") in ("order_creation_failed", "checkout_failed")
            and ev.get("payment_id") in {p["id"] for p in orphan_payments}
        ]
        pay_refs = [p["payment_ref"] for p in orphan_payments]
        return {
            "incident_type": "cluster_order_creation_failure",
            "root_cause_pattern": "payment_captured_without_order",
            "verified_cause": (
                f"Verified shared backend failure across cluster {cluster['cluster_code']}: "
                f"{len(orphan_payments)} succeeded payments across {len(orphan_customers)} distinct "
                f"customers lack corresponding order records ({', '.join(pay_refs[:5])})."
            ),
            "recommended_action": (
                "Inspect checkout order-creation persistence pipeline, run payment-to-order reconciliation, "
                "and process customer refunds within threshold policy."
            ),
            "affected_payments": orphan_payments,
            "affected_customers": list(orphan_customers),
            "affected_orders": [],
            "matching_events": failure_events,
            "evidence_summary": {
                "cluster_code": cluster["cluster_code"],
                "pattern": "payment_captured_without_order",
                "payment_refs": pay_refs,
                "checkout_refs": [p.get("checkout_ref") for p in orphan_payments if p.get("checkout_ref")],
                "matching_system_events": len(failure_events),
            },
        }

    # Pattern 2: Duplicate succeeded payments on same checkout_ref
    dup_groups: dict[str, list[dict[str, Any]]] = {}
    for p in payments:
        if p.get("status") == "succeeded" and p.get("checkout_ref"):
            dup_groups.setdefault(p["checkout_ref"], []).append(p)
    duplicate_checkouts = {
        cref: plist
        for cref, plist in dup_groups.items()
        if len(plist) >= 2
        and any(t["customer_id"] == plist[0]["customer_id"] for t in member_tickets)
    }
    dup_customers = {plist[0]["customer_id"] for plist in duplicate_checkouts.values()}
    if len(dup_customers) >= 2:
        dup_payments = [p for plist in duplicate_checkouts.values() for p in plist[1:]]
        dup_refs = [p["payment_ref"] for p in dup_payments]
        return {
            "incident_type": "cluster_duplicate_payment",
            "root_cause_pattern": "duplicate_gateway_capture",
            "verified_cause": (
                f"Verified duplicate payment pattern across cluster {cluster['cluster_code']}: "
                f"{len(duplicate_checkouts)} checkout sessions captured multiple succeeded payments "
                f"across {len(dup_customers)} distinct customers ({', '.join(dup_refs[:5])})."
            ),
            "recommended_action": (
                "Audit payment webhook idempotency handling and verify refund eligibility for duplicate captures."
            ),
            "affected_payments": dup_payments,
            "affected_customers": list(dup_customers),
            "affected_orders": [],
            "matching_events": [],
            "evidence_summary": {
                "cluster_code": cluster["cluster_code"],
                "pattern": "duplicate_gateway_capture",
                "duplicate_checkout_refs": list(duplicate_checkouts.keys()),
                "duplicate_payment_refs": dup_refs,
            },
        }

    # Pattern 3: Shared Delivery Hub / Logistics Delay
    delayed_by_hub: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = {}
    member_custs = {t["customer_id"] for t in member_tickets}
    for d in deliveries:
        if d.get("status") != "delayed":
            continue
        order = orders_by_id.get(d.get("order_id") or "")
        if not order or order.get("customer_id") not in member_custs:
            continue
        hub = (d.get("current_hub") or d.get("delay_reason") or "Unknown Transit Hub").strip()
        delayed_by_hub.setdefault(hub, []).append((d, order))

    for hub, pairs in delayed_by_hub.items():
        hub_customers = {order["customer_id"] for _, order in pairs}
        if len(hub_customers) >= 2:
            hub_orders = [order for _, order in pairs]
            trk_nums = [d["tracking_number"] for d, _ in pairs]
            return {
                "incident_type": "cluster_delivery_hub_delay",
                "root_cause_pattern": "shared_logistics_hub_backlog",
                "verified_cause": (
                    f"Verified shared logistics bottleneck across cluster {cluster['cluster_code']}: "
                    f"{len(pairs)} shipments across {len(hub_customers)} customers are delayed at '{hub}' "
                    f"({', '.join(trk_nums[:5])})."
                ),
                "recommended_action": (
                    f"Escalate courier backlog at '{hub}' to logistics ops and proactively notify delayed customers."
                ),
                "affected_payments": [],
                "affected_customers": list(hub_customers),
                "affected_orders": hub_orders,
                "matching_events": [],
                "evidence_summary": {
                    "cluster_code": cluster["cluster_code"],
                    "pattern": "shared_logistics_hub_backlog",
                    "hub": hub,
                    "tracking_numbers": trk_nums,
                },
            }

    return None


def investigate_cluster_root_cause(
    db: SupabaseClient,
    cluster: dict[str, Any],
    *,
    orchestrator_run_id: str | None = None,
) -> dict[str, Any]:
    """Investigate whether a grown semantic cluster shares a real verified DB root cause."""
    run_id = orchestrator_run_id or str(uuid.uuid4())
    links = db.select(
        "cluster_tickets",
        filters={"cluster_id": f"eq.{cluster['id']}"},
    )
    linked_ids = {link["ticket_id"] for link in links}
    all_tickets = db.select("tickets", limit=250)
    tickets_by_id = {t["id"]: t for t in all_tickets}
    member_tickets = [tickets_by_id[tid] for tid in linked_ids if tid in tickets_by_id]

    db.update(
        "semantic_clusters",
        filters={"id": f"eq.{cluster['id']}"},
        payload={"investigation_status": "investigating"},
    )

    records = _gather_ticket_backend_records(db, member_tickets)
    finding = _evaluate_common_root_cause(cluster, member_tickets, records)

    if not finding:
        reason = (
            f"Backend verification across {len(member_tickets)} clustered complaints found no shared "
            "payment, order, delivery hub, or system failure root cause."
        )
        updated_cluster = db.update(
            "semantic_clusters",
            filters={"id": f"eq.{cluster['id']}"},
            payload={
                "investigation_status": "no_common_cause",
                "verified_root_cause": reason,
            },
        )
        if member_tickets:
            log_ai_event(
                db,
                orchestrator_run_id=run_id,
                ticket_id=member_tickets[0]["id"],
                agent_name="investigation_agent",
                operation="cluster_root_cause_verification",
                input_summary=f"Cluster {cluster['cluster_code']} ({len(member_tickets)} tickets)",
                tool_invoked="verify_cluster_backend_evidence",
                retrieved_record_refs=[cluster["cluster_code"]],
                evidence={
                    "member_ticket_count": len(member_tickets),
                    "payments_checked": len(records["payments"]),
                    "orders_checked": len(records["orders"]),
                    "deliveries_checked": len(records["deliveries"]),
                },
                findings=reason,
                decision="no_common_cause_verified",
            )
        return {
            "status": "no_common_cause",
            "cluster": updated_cluster[0] if updated_cluster else cluster,
            "incident": None,
        }

    # Verified common backend root cause -> create cluster-triggered incident
    affected_tx_count = max(
        len(finding["affected_payments"]) + len(finding["affected_orders"]),
        len(member_tickets),
    )
    affected_cust_count = len(finding["affected_customers"])
    severity = "critical" if affected_cust_count >= 5 else "high"
    incident_code = _gen_incident_code()

    created_inc_rows = db.insert(
        "incidents",
        {
            "incident_code": incident_code,
            "incident_type": finding["incident_type"],
            "detection_source": "cluster_trigger",
            "severity": severity,
            "affected_transaction_count": affected_tx_count,
            "affected_customer_count": affected_cust_count,
            "evidence_summary": finding["evidence_summary"],
            "investigation_status": "confirmed",
            "verified_cause": finding["verified_cause"],
            "recommended_action": finding["recommended_action"],
            "status": "open",
            "cluster_id": cluster["id"],
        },
    )
    incident = created_inc_rows[0]

    record_rows: list[dict[str, Any]] = []
    for t in member_tickets:
        record_rows.append(
            {
                "incident_id": incident["id"],
                "record_type": "ticket",
                "record_id": t["id"],
                "notes": f"Clustered complaint {t['ticket_number']}",
            }
        )
        db.update(
            "tickets",
            filters={"id": f"eq.{t['id']}"},
            payload={"incident_id": incident["id"]},
        )
    for p in finding["affected_payments"]:
        record_rows.append(
            {
                "incident_id": incident["id"],
                "record_type": "payment",
                "record_id": p["id"],
                "notes": f"Verified affected payment {p['payment_ref']}",
            }
        )
    for o in finding["affected_orders"]:
        record_rows.append(
            {
                "incident_id": incident["id"],
                "record_type": "order",
                "record_id": o["id"],
                "notes": f"Verified delayed order {o['order_number']}",
            }
        )
    for ev in finding["matching_events"]:
        record_rows.append(
            {
                "incident_id": incident["id"],
                "record_type": "system_event",
                "record_id": ev["id"],
                "notes": f"Matching system event {ev['event_type']}",
            }
        )
    if record_rows:
        db.insert("incident_records", record_rows)

    updated_cluster_rows = db.update(
        "semantic_clusters",
        filters={"id": f"eq.{cluster['id']}"},
        payload={
            "investigation_status": "root_cause_verified",
            "verified_root_cause": finding["verified_cause"],
            "incident_id": incident["id"],
        },
    )
    log_ai_event(
        db,
        orchestrator_run_id=run_id,
        ticket_id=member_tickets[0]["id"] if member_tickets else None,
        incident_id=incident["id"],
        agent_name="investigation_agent",
        operation="cluster_root_cause_verification",
        input_summary=f"Cluster {cluster['cluster_code']} ({len(member_tickets)} tickets)",
        tool_invoked="verify_cluster_backend_evidence",
        retrieved_record_refs=[cluster["cluster_code"], incident_code],
        evidence=finding["evidence_summary"],
        findings=finding["verified_cause"],
        decision="root_cause_verified_incident_created",
        action_attempted="create_cluster_triggered_incident",
        action_result=incident_code,
    )
    return {
        "status": "root_cause_verified",
        "cluster": updated_cluster_rows[0] if updated_cluster_rows else cluster,
        "incident": incident,
    }


def cluster_single_ticket(
    db: SupabaseClient,
    ticket: dict[str, Any],
    *,
    orchestrator_run_id: str | None = None,
    category_hint: str | None = None,
    gemini_client: GeminiClient | None = None,
    event_buffer: list[dict[str, Any]] | None = None,
    trigger_investigation: bool = True,
    precomputed_embedding: list[float] | None = None,
    open_clusters_cache: list[dict[str, Any]] | None = None,
    config_cache: dict[str, Any] | None = None,
    skip_existing_link_check: bool = False,
    use_llm: bool = True,
) -> dict[str, Any]:
    """Embed a ticket, assign it to a matching semantic cluster or create one, and trigger checks."""
    run_id = orchestrator_run_id or str(uuid.uuid4())
    config = config_cache or get_clustering_config(db)
    threshold = float(config["similarity_threshold"])
    auto_investigate_size = int(config["auto_investigate_cluster_size"])
    category = str(category_hint or ticket.get("category") or "general")

    if not skip_existing_link_check:
        existing_link = db.select_one(
            "cluster_tickets",
            filters={"ticket_id": f"eq.{ticket['id']}"},
        )
        if existing_link:
            existing_cluster = db.select_one(
                "semantic_clusters", filters={"id": f"eq.{existing_link['cluster_id']}"}
            )
            return {
                "status": "already_clustered",
                "cluster": existing_cluster,
                "similarity_score": existing_link.get("similarity_score", 1.0),
                "investigation_triggered": None,
            }

    open_clusters = (
        open_clusters_cache
        if open_clusters_cache is not None
        else [
            c
            for c in db.select("semantic_clusters")
            if c.get("investigation_status") != "closed"
        ]
    )
    existing_dims = {
        len(c["centroid_embedding"])
        for c in open_clusters
        if isinstance(c.get("centroid_embedding"), list) and c["centroid_embedding"]
    }
    preferred_dim = LOCAL_EMBED_DIM if existing_dims == {LOCAL_EMBED_DIM} else None

    embedding = precomputed_embedding or ticket.get("embedding")
    embedding_computed_now = False
    if not isinstance(embedding, list) or not embedding:
        embedding = compute_complaint_embedding(
            str(ticket.get("subject", "")),
            str(ticket.get("description", "")),
            category=category,
            gemini_client=gemini_client,
            preferred_dim=preferred_dim,
        )
        embedding_computed_now = True

    best_cluster: dict[str, Any] | None = None
    best_score = -1.0
    for clu in open_clusters:
        centroid = clu.get("centroid_embedding")
        if isinstance(centroid, list) and len(centroid) == len(embedding):
            score = cosine_similarity(embedding, centroid)
            if score > best_score:
                best_score = score
                best_cluster = clu

    now_iso = datetime.now(timezone.utc).isoformat()
    investigation_result: dict[str, Any] | None = None

    if best_cluster and best_score >= threshold:
        sim_score = round(best_score, 4)
        db.insert(
            "cluster_tickets",
            {
                "cluster_id": best_cluster["id"],
                "ticket_id": ticket["id"],
                "similarity_score": sim_score,
            },
        )
        if open_clusters_cache is not None:
            new_count = int(best_cluster.get("complaint_count") or 0) + 1
        else:
            links = db.select(
                "cluster_tickets", filters={"cluster_id": f"eq.{best_cluster['id']}"}
            )
            new_count = len(links)
        new_centroid = _recompute_centroid(
            best_cluster.get("centroid_embedding"),
            int(best_cluster.get("complaint_count") or max(new_count - 1, 1)),
            embedding,
        )
        history = list(best_cluster.get("growth_history") or [])
        history.append(
            {
                "timestamp": now_iso,
                "complaint_count": new_count,
                "ticket_number": ticket["ticket_number"],
                "similarity_score": sim_score,
            }
        )
        updated_rows = db.update(
            "semantic_clusters",
            filters={"id": f"eq.{best_cluster['id']}"},
            payload={
                "complaint_count": new_count,
                "centroid_embedding": new_centroid,
                "growth_history": history,
            },
        )
        updated_cluster = updated_rows[0] if updated_rows else {
            **best_cluster,
            "complaint_count": new_count,
            "centroid_embedding": new_centroid,
            "growth_history": history,
        }
        if open_clusters_cache is not None:
            best_cluster.update(updated_cluster)

        ticket_patch: dict[str, Any] = {"cluster_id": best_cluster["id"]}
        if embedding_computed_now or precomputed_embedding is not None:
            ticket_patch["embedding"] = embedding
        if updated_cluster.get("incident_id"):
            ticket_patch["incident_id"] = updated_cluster["incident_id"]
            existing_inc_rec = db.select_one(
                "incident_records",
                filters={
                    "incident_id": f"eq.{updated_cluster['incident_id']}",
                    "record_type": "eq.ticket",
                    "record_id": f"eq.{ticket['id']}",
                },
            )
            if not existing_inc_rec:
                db.insert(
                    "incident_records",
                    {
                        "incident_id": updated_cluster["incident_id"],
                        "record_type": "ticket",
                        "record_id": ticket["id"],
                        "notes": f"Joined verified cluster ticket {ticket['ticket_number']}",
                    },
                )
        db.update("tickets", filters={"id": f"eq.{ticket['id']}"}, payload=ticket_patch)

        evt_payload = build_ai_event_payload(
            orchestrator_run_id=run_id,
            ticket_id=ticket["id"],
            agent_name="clustering_engine",
            operation="semantic_cluster_assignment",
            input_summary=f"Embedded ticket {ticket['ticket_number']} ({len(embedding)}d)",
            tool_invoked="cosine_similarity_clustering",
            retrieved_record_refs=[updated_cluster["cluster_code"]],
            evidence={
                "similarity_score": sim_score,
                "threshold": threshold,
                "complaint_count": new_count,
                "matched_cluster_code": updated_cluster["cluster_code"],
            },
            findings=(
                f"Matched cluster {updated_cluster['cluster_code']} ('{updated_cluster['label']}') "
                f"with cosine similarity {sim_score} (size={new_count})."
            ),
            decision="joined_existing_cluster",
        )
        if event_buffer is not None:
            event_buffer.append(evt_payload)
        else:
            db.insert("ai_activity_events", evt_payload)

        if (
            trigger_investigation
            and new_count >= auto_investigate_size
            and updated_cluster.get("investigation_status")
            in ("monitoring", "investigating", "no_common_cause")
            and not updated_cluster.get("incident_id")
        ):
            investigation_result = investigate_cluster_root_cause(
                db, updated_cluster, orchestrator_run_id=run_id
            )
            if open_clusters_cache is not None and investigation_result.get("cluster"):
                best_cluster.update(investigation_result["cluster"])

        return {
            "status": "joined_cluster",
            "cluster": (investigation_result or {}).get("cluster") or updated_cluster,
            "similarity_score": sim_score,
            "investigation_triggered": investigation_result,
        }

    # Create new cluster
    label, summary = _derive_cluster_label_and_summary(
        ticket,
        category,
        gemini_client=gemini_client,
        use_llm=use_llm,
    )
    cluster_code = _gen_cluster_code()
    created_rows = db.insert(
        "semantic_clusters",
        {
            "cluster_code": cluster_code,
            "label": label,
            "summary": summary,
            "category": category,
            "complaint_count": 1,
            "centroid_embedding": embedding,
            "similarity_threshold": threshold,
            "investigation_status": "monitoring",
            "growth_history": [
                {
                    "timestamp": now_iso,
                    "complaint_count": 1,
                    "ticket_number": ticket["ticket_number"],
                    "similarity_score": 1.0,
                }
            ],
        },
    )
    new_cluster = created_rows[0]
    if open_clusters_cache is not None:
        open_clusters_cache.append(new_cluster)
    db.insert(
        "cluster_tickets",
        {
            "cluster_id": new_cluster["id"],
            "ticket_id": ticket["id"],
            "similarity_score": 1.0,
        },
    )
    new_ticket_patch: dict[str, Any] = {"cluster_id": new_cluster["id"]}
    if embedding_computed_now or precomputed_embedding is not None:
        new_ticket_patch["embedding"] = embedding
    db.update(
        "tickets",
        filters={"id": f"eq.{ticket['id']}"},
        payload=new_ticket_patch,
    )

    evt_payload = build_ai_event_payload(
        orchestrator_run_id=run_id,
        ticket_id=ticket["id"],
        agent_name="clustering_engine",
        operation="semantic_cluster_assignment",
        input_summary=f"Embedded ticket {ticket['ticket_number']} ({len(embedding)}d)",
        tool_invoked="cosine_similarity_clustering",
        retrieved_record_refs=[cluster_code],
        evidence={
            "similarity_score": 1.0,
            "threshold": threshold,
            "best_prior_score": round(max(best_score, 0.0), 4),
            "complaint_count": 1,
        },
        findings=f"Created new semantic cluster {cluster_code} ('{label}').",
        decision="created_new_cluster",
    )
    if event_buffer is not None:
        event_buffer.append(evt_payload)
    else:
        db.insert("ai_activity_events", evt_payload)

    return {
        "status": "created_cluster",
        "cluster": new_cluster,
        "similarity_score": 1.0,
        "investigation_triggered": None,
    }


def run_semantic_clustering(
    db: SupabaseClient,
    *,
    gemini_client: GeminiClient | None = None,
) -> dict[str, Any]:
    """Cluster all unassigned tickets in Supabase and verify root causes for grown clusters."""
    run_id = str(uuid.uuid4())
    config = get_clustering_config(db)
    client = gemini_client or get_gemini_client()
    all_tickets = db.select("tickets", order="created_at.asc", limit=250)
    existing_links = db.select("cluster_tickets", columns="ticket_id")
    linked_ticket_ids = {l["ticket_id"] for l in existing_links}
    unassigned = [
        t
        for t in all_tickets
        if not t.get("cluster_id") and t["id"] not in linked_ticket_ids
    ]

    open_clusters = [
        c
        for c in db.select("semantic_clusters")
        if c.get("investigation_status") != "closed"
    ]
    existing_dims = {
        len(c["centroid_embedding"])
        for c in open_clusters
        if isinstance(c.get("centroid_embedding"), list) and c["centroid_embedding"]
    }
    use_gemini_batch = (
        client.is_configured
        and existing_dims != {LOCAL_EMBED_DIM}
        and bool(unassigned)
    )

    # Batch-compute embeddings in 1 Gemini batchEmbedContents call + fused local vectors
    precomputed: dict[str, list[float]] = {}
    need_embed = [
        t
        for t in unassigned
        if not (isinstance(t.get("embedding"), list) and t["embedding"])
    ]
    if need_embed:
        norm_texts = [
            _normalize_complaint_text(
                str(t.get("subject", "")),
                str(t.get("description", "")),
                category=str(t.get("category") or "general"),
            )
            for t in need_embed
        ]
        gem_vecs = (
            client.embed_batch(
                norm_texts,
                task_type="SEMANTIC_SIMILARITY",
                output_dimensionality=256,
            )
            if use_gemini_batch
            else [None] * len(need_embed)
        )
        gem_w = math.sqrt(0.6)
        loc_w = math.sqrt(0.4)
        for t, norm_text, g_vec in zip(need_embed, norm_texts, gem_vecs):
            l_vec = build_local_semantic_embedding(norm_text)
            if g_vec:
                precomputed[t["id"]] = _l2_normalize(
                    [v * gem_w for v in g_vec] + [v * loc_w for v in l_vec]
                )
            else:
                precomputed[t["id"]] = l_vec

    created_cluster_ids: set[str] = set()
    updated_cluster_ids: set[str] = set()
    incidents_created: list[dict[str, Any]] = []
    no_common_cause_clusters: list[dict[str, Any]] = []
    event_buffer: list[dict[str, Any]] = []

    for ticket in unassigned:
        res = cluster_single_ticket(
            db,
            ticket,
            orchestrator_run_id=run_id,
            category_hint=ticket.get("category"),
            gemini_client=client,
            event_buffer=event_buffer,
            trigger_investigation=False,
            precomputed_embedding=precomputed.get(ticket["id"]),
            open_clusters_cache=open_clusters,
            config_cache=config,
            skip_existing_link_check=True,
        )
        clu = res.get("cluster")
        if clu:
            if res["status"] == "created_cluster":
                created_cluster_ids.add(clu["id"])
            elif res["status"] == "joined_cluster":
                updated_cluster_ids.add(clu["id"])

    flush_ai_events(db, event_buffer)

    # Investigate eligible clusters once after batch assignments finish
    auto_size = int(config["auto_investigate_cluster_size"])
    touched_ids = created_cluster_ids | updated_cluster_ids
    for clu in open_clusters:
        if (
            int(clu.get("complaint_count") or 0) >= auto_size
            and not clu.get("incident_id")
            and (
                clu.get("investigation_status") in ("monitoring", "investigating")
                or (
                    clu.get("investigation_status") == "no_common_cause"
                    and clu["id"] in touched_ids
                )
            )
        ):
            inv = investigate_cluster_root_cause(db, clu, orchestrator_run_id=run_id)
            if inv.get("incident"):
                incidents_created.append(inv["incident"])
            elif inv.get("status") == "no_common_cause" and inv.get("cluster"):
                no_common_cause_clusters.append(inv["cluster"])

    return {
        "orchestrator_run_id": run_id,
        "thresholds": config,
        "processed_ticket_count": len(unassigned),
        "clusters_created_count": len(created_cluster_ids),
        "clusters_updated_count": len(updated_cluster_ids),
        "incidents_created": incidents_created,
        "incident_count": len(incidents_created),
        "no_common_cause_count": len(no_common_cause_clusters),
        "clusters": list_clusters(db),
    }


def list_clusters(db: SupabaseClient) -> list[dict[str, Any]]:
    """List semantic complaint clusters for internal Admin/Support visibility only."""
    rows = db.select(
        "semantic_clusters",
        order="complaint_count.desc,updated_at.desc",
        limit=100,
    )
    sanitized: list[dict[str, Any]] = []
    for r in rows:
        item = dict(r)
        item.pop("centroid_embedding", None)
        sanitized.append(item)
    return sanitized


def get_cluster_detail(db: SupabaseClient, cluster_id: str) -> dict[str, Any]:
    """Fetch complete internal cluster evidence, member tickets, linked incident, and AI events."""
    cluster = db.select_one("semantic_clusters", filters={"id": f"eq.{cluster_id}"})
    if not cluster:
        return {}

    links = db.select(
        "cluster_tickets",
        filters={"cluster_id": f"eq.{cluster_id}"},
        order="similarity_score.desc",
    )
    tickets_by_id = {
        t["id"]: t for t in db.select("tickets", limit=250)
    }
    customers_by_id = {
        c["id"]: c for c in db.select("customers", columns="id,full_name,email")
    }

    member_tickets: list[dict[str, Any]] = []
    ticket_ids: set[str] = set()

    for link in links:
        t = tickets_by_id.get(link["ticket_id"])
        if not t:
            continue
        ticket_ids.add(t["id"])
        cid = t["customer_id"]
        cust_info = customers_by_id.get(cid, {})
        member_tickets.append(
            {
                "id": t["id"],
                "ticket_number": t["ticket_number"],
                "subject": t["subject"],
                "description": t["description"],
                "channel": t["channel"],
                "status": t["status"],
                "category": t.get("category"),
                "customer_id": cid,
                "customer_name": cust_info.get("full_name", "Customer"),
                "customer_email": cust_info.get("email", ""),
                "similarity_score": float(link.get("similarity_score", 0.0)),
                "created_at": t["created_at"],
            }
        )

    linked_incident = None
    if cluster.get("incident_id"):
        linked_incident = db.select_one(
            "incidents", filters={"id": f"eq.{cluster['incident_id']}"}
        )

    ai_events: list[dict[str, Any]] = []
    seen_event_ids: set[str] = set()
    incident_id = linked_incident["id"] if linked_incident else None
    for ev in db.select("ai_activity_events", order="created_at.asc", limit=400):
        in_ticket = ev.get("ticket_id") in ticket_ids and ev.get("agent_name") in (
            "clustering_engine",
            "investigation_agent",
        )
        in_incident = incident_id is not None and ev.get("incident_id") == incident_id
        if (in_ticket or in_incident) and ev["id"] not in seen_event_ids:
            seen_event_ids.add(ev["id"])
            ai_events.append(ev)

    cluster_clean = dict(cluster)
    cluster_clean.pop("centroid_embedding", None)
    return {
        "cluster": cluster_clean,
        "member_tickets": member_tickets,
        "linked_incident": linked_incident,
        "ai_events": ai_events,
    }


def resolve_cluster_group(
    db: SupabaseClient,
    cluster_id: str,
    *,
    admin_email: str,
    resolution_note: str = "",
) -> dict[str, Any]:
    """Batch-resolve unresolved tickets in a verified cluster while enforcing policy limits."""
    from fastapi import HTTPException, status
    from app.orchestrator.orchestrator import ZendoraOrchestrator

    cluster = db.select_one("semantic_clusters", filters={"id": f"eq.{cluster_id}"})
    if not cluster:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Semantic cluster not found",
        )

    if cluster.get("investigation_status") in ("monitoring", "investigating"):
        inv = investigate_cluster_root_cause(db, cluster)
        cluster = inv.get("cluster") or cluster

    if cluster.get("investigation_status") == "no_common_cause":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Cannot batch-resolve cluster marked 'no_common_cause': "
                "backend evidence did not confirm a shared failure root cause."
            ),
        )

    links = db.select(
        "cluster_tickets",
        filters={"cluster_id": f"eq.{cluster_id}"},
        order="assigned_at.asc",
    )
    tickets_by_id = {t["id"]: t for t in db.select("tickets", limit=250)}
    member_tickets = [
        tickets_by_id[l["ticket_id"]]
        for l in links
        if l["ticket_id"] in tickets_by_id
    ]

    orchestrator = ZendoraOrchestrator()
    resolved_items: list[dict[str, Any]] = []
    already_resolved: list[dict[str, Any]] = []
    queued_for_approval: list[dict[str, Any]] = []
    escalated_items: list[dict[str, Any]] = []
    other_items: list[dict[str, Any]] = []
    outcomes: list[dict[str, Any]] = []

    for ticket in member_tickets:
        t_status = ticket.get("status")
        if t_status in ("resolved", "closed"):
            entry = {
                "ticket_id": ticket["id"],
                "ticket_number": ticket["ticket_number"],
                "status": t_status,
                "action": "already_resolved",
            }
            already_resolved.append(entry)
            outcomes.append(entry)
            continue

        if t_status == "pending_approval":
            entry = {
                "ticket_id": ticket["id"],
                "ticket_number": ticket["ticket_number"],
                "status": t_status,
                "action": "awaiting_human_approval",
            }
            queued_for_approval.append(entry)
            outcomes.append(entry)
            continue

        res = orchestrator.process_ticket(
            db,
            ticket["id"],
            ticket_obj=ticket,
            trigger_source=f"cluster_group:{cluster['cluster_code']}:{admin_email}",
            force_rerun=True,
        )
        final_t = res.get("ticket") or ticket
        final_status = final_t.get("status") or res.get("status")
        entry = {
            "ticket_id": ticket["id"],
            "ticket_number": ticket["ticket_number"],
            "status": final_status,
            "action": f"orchestrated:{final_status}",
        }
        outcomes.append(entry)
        if final_status in ("resolved", "closed"):
            resolved_items.append(entry)
        elif final_status == "pending_approval":
            queued_for_approval.append(entry)
        elif final_status == "escalated":
            escalated_items.append(entry)
        else:
            other_items.append(entry)

    now_iso = datetime.now(timezone.utc).isoformat()
    all_done = (
        len(queued_for_approval) == 0
        and len(escalated_items) == 0
        and len(other_items) == 0
    )
    next_cluster_status = (
        "closed"
        if all_done
        else cluster.get("investigation_status") or "root_cause_verified"
    )
    updated_cluster_rows = db.update(
        "semantic_clusters",
        filters={"id": f"eq.{cluster_id}"},
        payload={"investigation_status": next_cluster_status},
    )
    updated_cluster = dict(
        updated_cluster_rows[0] if updated_cluster_rows else {
            **cluster,
            "investigation_status": next_cluster_status,
        }
    )
    updated_cluster.pop("centroid_embedding", None)

    incident_id = cluster.get("incident_id")
    if incident_id:
        inc_patch: dict[str, Any] = {}
        if all_done:
            inc_patch = {
                "status": "resolved",
                "investigation_status": "resolved",
                "resolved_at": now_iso,
            }
        elif resolved_items or queued_for_approval:
            inc_patch = {"status": "mitigated"}
        if inc_patch:
            db.update("incidents", filters={"id": f"eq.{incident_id}"}, payload=inc_patch)

    log_ai_event(
        db,
        orchestrator_run_id=str(uuid.uuid4()),
        ticket_id=member_tickets[0]["id"] if member_tickets else None,
        incident_id=incident_id,
        agent_name="clustering_engine",
        operation="cluster_group_resolution",
        input_summary=f"Group resolution for {cluster['cluster_code']} by {admin_email}",
        tool_invoked="ZendoraOrchestrator.process_ticket (policy-enforced batch)",
        retrieved_record_refs=[cluster["cluster_code"]],
        evidence={
            "total_member_tickets": len(member_tickets),
            "resolved_count": len(resolved_items),
            "already_resolved_count": len(already_resolved),
            "pending_approval_count": len(queued_for_approval),
            "escalated_count": len(escalated_items),
            "resolution_note": resolution_note,
        },
        findings=(
            f"Processed {len(member_tickets)} clustered complaints: {len(resolved_items)} resolved, "
            f"{len(already_resolved)} already resolved, {len(queued_for_approval)} awaiting >=₹500 approval, "
            f"{len(escalated_items)} escalated."
        ),
        decision="cluster_group_closed" if all_done else "cluster_group_partially_mitigated",
        action_attempted="resolve_cluster_group",
        action_result=next_cluster_status,
        human_handover=len(queued_for_approval) > 0 or len(escalated_items) > 0,
    )

    return {
        "cluster": updated_cluster,
        "total_member_tickets": len(member_tickets),
        "resolved_count": len(resolved_items),
        "already_resolved_count": len(already_resolved),
        "pending_approval_count": len(queued_for_approval),
        "escalated_count": len(escalated_items),
        "ticket_outcomes": outcomes,
        "resolution_note": resolution_note,
        "executed_by": admin_email,
    }


def get_cluster_map_points(db: SupabaseClient) -> list[dict[str, Any]]:
    """Project persisted ticket embeddings into compact 2D coordinates for Admin visualization."""
    clusters_by_id = {c["id"]: c for c in db.select("semantic_clusters", limit=100)}
    tickets = db.select("tickets", order="created_at.desc", limit=150)
    raw_items: list[tuple[dict[str, Any], list[float]]] = []
    for t in tickets:
        emb = t.get("embedding")
        if isinstance(emb, list) and len(emb) >= 2 and t.get("cluster_id") in clusters_by_id:
            raw_items.append((t, [float(v) for v in emb]))

    if not raw_items:
        return []

    # Use dominant embedding dimensionality across stored rows so axes align consistently
    dim_counts: dict[int, int] = {}
    for _, vec in raw_items:
        dim_counts[len(vec)] = dim_counts.get(len(vec), 0) + 1
    target_dim = max(dim_counts, key=lambda d: dim_counts[d])
    aligned = [(t, v) for t, v in raw_items if len(v) == target_dim]
    if not aligned:
        return []

    n = len(aligned)
    if n == 1:
        t = aligned[0][0]
        clu = clusters_by_id[t["cluster_id"]]
        return [
            {
                "ticket_id": t["id"],
                "ticket_number": t["ticket_number"],
                "subject": t["subject"],
                "category": t.get("category") or clu.get("category"),
                "status": t["status"],
                "cluster_id": clu["id"],
                "cluster_code": clu["cluster_code"],
                "cluster_label": clu["label"],
                "x": 50.0,
                "y": 50.0,
            }
        ]

    mean = [
        sum(vec[j] for _, vec in aligned) / n for j in range(target_dim)
    ]
    centered = [[vec[j] - mean[j] for j in range(target_dim)] for _, vec in aligned]

    def _power_component(vecs: list[list[float]], seed_idx: int) -> list[float]:
        # Deterministic starting vector (normalized)
        comp = [0.0] * target_dim
        comp[seed_idx % target_dim] = 1.0
        comp[(seed_idx * 7 + 3) % target_dim] = 0.5
        comp = _l2_normalize(comp)
        for _ in range(12):
            nxt = [0.0] * target_dim
            for row in vecs:
                dot = sum(row[j] * comp[j] for j in range(target_dim))
                for j in range(target_dim):
                    nxt[j] += row[j] * dot
            norm = math.sqrt(sum(v * v for v in nxt))
            if norm <= 1e-9:
                break
            comp = [v / norm for v in nxt]
        return comp

    pc1 = _power_component(centered, 1)
    deflated = []
    for row in centered:
        proj = sum(row[j] * pc1[j] for j in range(target_dim))
        deflated.append([row[j] - proj * pc1[j] for j in range(target_dim)])
    pc2 = _power_component(deflated, 11)

    raw_xy: list[tuple[float, float]] = []
    for idx, row in enumerate(centered):
        px = sum(row[j] * pc1[j] for j in range(target_dim))
        py = sum(row[j] * pc2[j] for j in range(target_dim))
        # Tiny deterministic spread prevents identical complaints stacking invisibly on 1 pixel
        angle = (idx * 2.39996) % (2 * math.pi)
        raw_xy.append((px + 0.015 * math.cos(angle), py + 0.015 * math.sin(angle)))

    xs = [p[0] for p in raw_xy]
    ys = [p[1] for p in raw_xy]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    span_x = max(max_x - min_x, 1e-6)
    span_y = max(max_y - min_y, 1e-6)

    points: list[dict[str, Any]] = []
    for (t, _), (px, py) in zip(aligned, raw_xy):
        clu = clusters_by_id[t["cluster_id"]]
        norm_x = round(12.0 + ((px - min_x) / span_x) * 76.0, 2)
        norm_y = round(14.0 + ((py - min_y) / span_y) * 72.0, 2)
        points.append(
            {
                "ticket_id": t["id"],
                "ticket_number": t["ticket_number"],
                "subject": t["subject"],
                "category": t.get("category") or clu.get("category"),
                "status": t["status"],
                "cluster_id": clu["id"],
                "cluster_code": clu["cluster_code"],
                "cluster_label": clu["label"],
                "x": norm_x,
                "y": norm_y,
            }
        )
    return points

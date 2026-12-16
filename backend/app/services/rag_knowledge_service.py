"""RAG-Based Verified Knowledge Assistant service (Innovation 8).

Retrieves grounded passages across live Supabase policies, live product catalog,
and structured Zendora knowledge handbooks, returning traceable citations,
evidence sufficiency, confidence scores, and escalation triggers when insufficient.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
import re
from typing import Any

from app.db.supabase_client import SupabaseClient

_WORD_RE = re.compile(r"[a-z0-9]{2,}")

_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "what", "how", "can", "you",
    "your", "are", "from", "have", "has", "was", "were", "will", "would", "does",
    "did", "about", "into", "when", "where", "which", "please", "help", "need",
}


@dataclass(frozen=True)
class KnowledgeDocument:
    """Authoritative structured knowledge section with versioned update date."""

    doc_id: str
    source_title: str
    section: str
    category: str
    last_updated: str
    content: str
    version: str = "v1.0"
    internal_only: bool = False


AUTHORITATIVE_HANDBOOK_DOCS: tuple[KnowledgeDocument, ...] = (
    KnowledgeDocument(
        doc_id="KB-REF-01",
        source_title="Zendora Refund & Simulated Checkout Policy",
        section="Refund Eligibility & Review Tiers",
        category="refund",
        last_updated="2026-12-01",
        content=(
            "Verified payment deductions without a created order or verified duplicate charges "
            "are eligible for a full refund in simulated mode. Smaller verified refunds under "
            "standard instant-eligible limits complete automatically after record verification, "
            "while higher-value or conflicting cases undergo specialist approval review."
        ),
    ),
    KnowledgeDocument(
        doc_id="KB-DEL-01",
        source_title="Delivery, Tracking & Address Update Handbook",
        section="Shipment Tracking & Pre-Dispatch Address Updates",
        category="delivery",
        last_updated="2026-12-03",
        content=(
            "Orders ship via Zendora Express with tracking numbers formatted as ZND-TRK-... "
            "Customers can check live status on the Orders & Tracking page (/orders). For delivery "
            "address mistakes, no refund is needed: pre-dispatch orders (created, confirmed, packed) "
            "can update shipping_address directly once the customer shares their Order Number and new "
            "full delivery address; shipped or out-for-delivery orders require delivery team courier coordination."
        ),
    ),
    KnowledgeDocument(
        doc_id="KB-CAN-01",
        source_title="Order Cancellation Rules",
        section="Pre-Dispatch vs Dispatched Cancellation",
        category="cancellation",
        last_updated="2026-12-01",
        content=(
            "Customers may cancel eligible orders directly from /orders while status is pending, "
            "created, confirmed, or packed. Inventory stock is restored on cancellation. Once an "
            "order is shipped, out_for_delivery, or delivered, self-service cancellation is locked "
            "and requires specialist support review."
        ),
    ),
    KnowledgeDocument(
        doc_id="KB-WAR-01",
        source_title="Zendora Product Warranty & Hardware Care Guide",
        section="1-Year Standard Limited Electronics Warranty",
        category="warranty",
        last_updated="2026-12-01",
        content=(
            "All Zendora audio gear, smartwatches, USB-C hubs, GaN chargers, braided cables, and "
            "smart lamps carry a 1-year limited manufacturing warranty covering hardware defects, "
            "charging circuit faults, and dead-on-arrival units from the order delivery date. "
            "Physical impact damage or liquid submersion outside IP ratings is not covered."
        ),
    ),
    KnowledgeDocument(
        doc_id="KB-SIM-01",
        source_title="Simulated Storefront & Payment Modes FAQ",
        section="Mock UPI, Mock Card, NetBanking & COD",
        category="payment",
        last_updated="2026-12-01",
        content=(
            "Zendora runs in strict simulated payment and refund mode (is_mock = true). "
            "Supported checkout methods are Mock UPI, Mock Card, Mock NetBanking, and Cash on Delivery (COD). "
            "No real money is ever charged or transferred. Customers can view Payment Refs (ZND-PAY-...) "
            "and Refund Refs (ZND-REF-...) on the Orders & Payments page (/orders)."
        ),
    ),
    KnowledgeDocument(
        doc_id="KB-SOP-INT-01",
        source_title="Internal Support & Risk Escalation SOP",
        section="Escalation Thresholds & Verification Guardrails",
        category="escalation",
        last_updated="2026-12-03",
        content=(
            "Internal Ops SOP: auto-refund ceiling is strictly below INR 500 (POL-REF-01). "
            "Claims >= INR 500 route to Human Approval Queue (POL-REF-02) where Save-Sale missing-order "
            "recovery may be used instead of refunding orphan payments. Conflicting or duplicate claim "
            "signals require specialist review."
        ),
        internal_only=True,
    ),
    KnowledgeDocument(
        doc_id="KB-FAQ-01",
        source_title="Zendora Customer Helpdesk FAQ & Order Recovery Guide",
        section="Missing Orders After Payment Deduction",
        category="payment",
        last_updated="2026-12-15",
        version="v1.1",
        content=(
            "If payment was deducted during checkout but no order confirmation appeared, share the "
            "Payment Ref (ZND-PAY-...) or Checkout Ref (CHK-...) in Helpdesk. Verified captured payments "
            "with an intact checkout snapshot and stock undergo safe idempotent order recovery to generate "
            "your Order Number; duplicate or unrecoverable payments follow policy-governed simulated refunds. "
            "Pending payments await gateway confirmation before any order or refund is issued."
        ),
    ),
)


def _tokenize(text: str) -> set[str]:
    return {
        tok
        for tok in _WORD_RE.findall((text or "").lower())
        if tok not in _STOPWORDS
    }


def _collect_passages(
    db: SupabaseClient,
    *,
    include_internal: bool = False,
    preloaded_products: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    passages: list[dict[str, Any]] = []

    for doc in AUTHORITATIVE_HANDBOOK_DOCS:
        if doc.internal_only and not include_internal:
            continue
        passages.append(
            {
                "doc_id": doc.doc_id,
                "source_title": doc.source_title,
                "section": doc.section,
                "category": doc.category,
                "last_updated": doc.last_updated,
                "version": doc.version,
                "content": doc.content,
                "source_type": "handbook",
            }
        )

    try:
        policies = db.select(
            "policies",
            columns="policy_code,category,title,content,created_at,is_active",
            filters={"is_active": "eq.true"},
            order="policy_code.asc",
        )
    except Exception:
        policies = []

    for pol in policies:
        if not include_internal and pol.get("policy_code") in ("POL-REF-01", "POL-REF-02", "POL-ESC-01"):
            # Expose sanitized summary without leaking internal code string to customer citations
            title = str(pol.get("title") or "Zendora Policy").replace("(Strictly Below INR 500)", "Tier 1").replace("(INR 500 and Above)", "Review Tier")
            doc_id = f"POLICY-{pol.get('category', 'support').upper()}"
        else:
            title = str(pol.get("title") or "Zendora Policy")
            doc_id = str(pol.get("policy_code") or "POL")

        created_raw = str(pol.get("created_at") or "")[:10] or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        passages.append(
            {
                "doc_id": doc_id,
                "source_title": title,
                "section": f"Live Policy ({pol.get('category', 'general')})",
                "category": str(pol.get("category") or "general"),
                "last_updated": created_raw,
                "version": str(pol.get("version") or "1.0"),
                "content": str(pol.get("content") or ""),
                "source_type": "live_policy",
            }
        )

    if preloaded_products is not None:
        products = [p for p in preloaded_products if p.get("is_active", True) is not False][:30]
    else:
        try:
            products = db.select(
                "products",
                columns="sku,name,description,price,stock_quantity,is_active",
                filters={"is_active": "eq.true"},
                limit=30,
            )
        except Exception:
            products = []

    for prod in products:
        passages.append(
            {
                "doc_id": str(prod.get("sku") or "SKU"),
                "source_title": f"Zendora Catalog — {prod.get('name', 'Product')}",
                "section": f"Product Specs & Pricing ({prod.get('sku', '')})",
                "category": "product_catalog",
                "last_updated": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                "version": "live",
                "content": (
                    f"{prod.get('name')} ({prod.get('sku')}): Price INR {prod.get('price')}, "
                    f"Stock {prod.get('stock_quantity')} units. {prod.get('description', '')}"
                ),
                "source_type": "live_catalog",
            }
        )

    return passages


def retrieve_grounded_knowledge(
    db: SupabaseClient,
    query: str,
    *,
    include_internal: bool = False,
    top_k: int = 4,
    preloaded_products: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Retrieve ranked authoritative passages with citations and sufficiency scoring."""
    passages = _collect_passages(
        db,
        include_internal=include_internal,
        preloaded_products=preloaded_products,
    )
    q_tokens = _tokenize(query)
    q_lower = (query or "").lower()

    scored: list[tuple[float, dict[str, Any]]] = []
    for p in passages:
        corpus_text = f"{p['source_title']} {p['section']} {p['category']} {p['content']}"
        p_tokens = _tokenize(corpus_text)
        overlap = q_tokens & p_tokens
        if not overlap and p["category"] not in q_lower:
            continue

        # Recall-weighted overlap + title/category boost
        recall = len(overlap) / max(1, min(len(q_tokens), 8))
        title_overlap = len(q_tokens & _tokenize(f"{p['source_title']} {p['section']}"))
        phrase_boost = 0.25 if (
            ("warranty" in q_lower and p["category"] == "warranty")
            or ("cancel" in q_lower and p["category"] == "cancellation")
            or (("address" in q_lower or "track" in q_lower or "deliver" in q_lower) and p["category"] == "delivery")
            or (("refund" in q_lower) and p["category"] == "refund")
            or (("simulated" in q_lower or "mock" in q_lower or "upi" in q_lower or "payment" in q_lower) and p["category"] == "payment")
        ) else 0.0
        score = min(0.99, round(0.45 * recall + 0.15 * min(title_overlap, 3) + phrase_boost, 3))
        if score >= 0.18:
            scored.append((score, p))

    scored.sort(key=lambda item: item[0], reverse=True)
    top_items = scored[:top_k]

    citations = [
        {
            "doc_id": p["doc_id"],
            "source_title": p["source_title"],
            "section": p["section"],
            "last_updated": p["last_updated"],
            "version": p.get("version", "v1.0"),
            "relevance_score": round(score, 2),
            "source_type": p["source_type"],
            "snippet": p["content"][:240],
        }
        for score, p in top_items
    ]

    best_score = top_items[0][0] if top_items else 0.0
    if best_score >= 0.48:
        sufficiency = "sufficient"
        needs_escalation = False
    elif best_score >= 0.25 and citations:
        sufficiency = "partial"
        needs_escalation = False
    else:
        sufficiency = "insufficient"
        needs_escalation = True

    confidence = round(min(0.96, max(0.15, best_score)), 2) if citations else 0.15

    return {
        "citations": citations,
        "evidence_sufficiency": sufficiency,
        "confidence": confidence,
        "needs_escalation": needs_escalation,
        "passages_scanned": len(passages),
    }

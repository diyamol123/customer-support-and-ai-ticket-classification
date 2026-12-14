"""Clean zero-migration serialization & validation for customer screenshot attachments and transaction references."""

import base64
import binascii
import json
import re
from typing import Any

ALLOWED_ATTACHMENT_MIME_TYPES = {"image/png", "image/jpeg", "image/webp"}
MAX_ATTACHMENTS_PER_MESSAGE = 2
MAX_ATTACHMENT_DATA_URL_LEN = 450_000

_EVIDENCE_MARKER_START = "\n\n<!--ZND_EVIDENCE:"
_EVIDENCE_MARKER_END = "-->"
_BASE64_BODY_RE = re.compile(r"^[A-Za-z0-9+/=\s]+$")


def sanitize_transaction_ref(raw_ref: str | None) -> str | None:
    """Normalize a customer-provided transaction, refund, or UTR reference safely."""
    if not raw_ref:
        return None
    cleaned = " ".join(str(raw_ref).split()).replace("-->", "")
    cleaned = cleaned.strip()[:120]
    return cleaned or None


def sanitize_attachment_item(raw_item: Any) -> dict[str, Any]:
    """Validate and normalize a single uploaded image attachment payload."""
    if hasattr(raw_item, "model_dump"):
        data = raw_item.model_dump()
    elif isinstance(raw_item, dict):
        data = dict(raw_item)
    else:
        raise ValueError("Invalid attachment object.")

    mime_type = str(data.get("mime_type") or "").strip().lower()
    if mime_type not in ALLOWED_ATTACHMENT_MIME_TYPES:
        raise ValueError(
            "Unsupported screenshot format. Allowed types: PNG, JPEG, or WebP."
        )

    data_url = str(data.get("data_url") or "").strip()
    expected_prefix = f"data:{mime_type};base64,"
    if not data_url.startswith(expected_prefix):
        raise ValueError("Invalid screenshot image encoding.")
    if len(data_url) > MAX_ATTACHMENT_DATA_URL_LEN:
        raise ValueError("Screenshot file is too large (max ~320 KB encoded per image).")

    b64_body = data_url[len(expected_prefix) :]
    if not b64_body or not _BASE64_BODY_RE.match(b64_body):
        raise ValueError("Invalid base64 image payload.")

    try:
        decoded = base64.b64decode(b64_body, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Corrupted image attachment payload.") from exc

    if not decoded:
        raise ValueError("Empty image attachment.")

    raw_name = str(data.get("name") or "screenshot.png")
    safe_name = (
        re.sub(r"[^A-Za-z0-9._ -]+", "_", raw_name.replace("/", "_").replace("\\", "_"))
        .strip("._ ")
        [:100]
        or "screenshot.png"
    )

    return {
        "name": safe_name,
        "mime_type": mime_type,
        "size_bytes": len(decoded),
        "data_url": f"{expected_prefix}{''.join(b64_body.split())}",
    }


def sanitize_attachments_list(items: list[Any] | None) -> list[dict[str, Any]]:
    """Validate up to MAX_ATTACHMENTS_PER_MESSAGE attachments cleanly."""
    if not items:
        return []
    if len(items) > MAX_ATTACHMENTS_PER_MESSAGE:
        raise ValueError(
            f"You can attach up to {MAX_ATTACHMENTS_PER_MESSAGE} screenshots per message."
        )
    return [sanitize_attachment_item(item) for item in items]


def encode_message_with_evidence(
    clean_message: str,
    *,
    transaction_reference: str | None = None,
    attachments: list[dict[str, Any]] | None = None,
) -> str:
    """Append hidden structured evidence marker only when attachments or tx ref are present."""
    tx_ref = sanitize_transaction_ref(transaction_reference)
    clean_atts = [sanitize_attachment_item(a) for a in (attachments or [])]
    if not tx_ref and not clean_atts:
        return clean_message

    payload: dict[str, Any] = {}
    if tx_ref:
        payload["transaction_reference"] = tx_ref
    if clean_atts:
        payload["attachments"] = clean_atts

    encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=True).replace(
        "-->", "--\\u003e"
    )
    return f"{clean_message}{_EVIDENCE_MARKER_START}{encoded}{_EVIDENCE_MARKER_END}"


def decode_message_evidence(raw_message: str | None) -> dict[str, Any]:
    """Strip structured evidence marker and return clean message text, tx ref, and images."""
    text = str(raw_message or "")
    start_idx = text.rfind(_EVIDENCE_MARKER_START)
    if start_idx == -1 or not text.endswith(_EVIDENCE_MARKER_END):
        return {
            "message": text,
            "attachments": [],
            "transaction_reference": None,
        }

    json_slice = text[
        start_idx + len(_EVIDENCE_MARKER_START) : -len(_EVIDENCE_MARKER_END)
    ]
    clean_text = text[:start_idx].rstrip()
    try:
        parsed = json.loads(json_slice)
        if not isinstance(parsed, dict):
            raise ValueError("Expected dict")
        tx_ref = sanitize_transaction_ref(parsed.get("transaction_reference"))
        raw_atts = parsed.get("attachments")
        valid_atts: list[dict[str, Any]] = []
        if isinstance(raw_atts, list):
            for att in raw_atts[:MAX_ATTACHMENTS_PER_MESSAGE]:
                try:
                    valid_atts.append(sanitize_attachment_item(att))
                except ValueError:
                    continue
        return {
            "message": clean_text,
            "attachments": valid_atts,
            "transaction_reference": tx_ref,
        }
    except (ValueError, TypeError):
        return {
            "message": clean_text,
            "attachments": [],
            "transaction_reference": None,
        }

"""Demo-grade password hashing and signed bearer token authentication.

Uses Python's standard library (PBKDF2-HMAC-SHA256 for passwords and
HMAC-SHA256 signed tokens) with strict separation between customer and admin roles.
"""

import base64
from dataclasses import dataclass
import hashlib
import hmac
import json
import secrets
import time
from typing import Any

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import get_settings

PBKDF2_ITERATIONS = 100_000
_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthenticatedActor:
    """Verified user identity extracted from a signed bearer token."""

    id: str
    email: str
    full_name: str
    actor_type: str  # "customer" | "admin"
    role: str        # "customer" | "support_agent" | "support_lead" | "admin"


def hash_password(plain_password: str) -> str:
    """Hash a password with a random salt using PBKDF2-HMAC-SHA256."""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        plain_password.encode("utf-8"),
        salt.encode("utf-8"),
        PBKDF2_ITERATIONS,
    ).hex()
    return f"pbkdf2_sha256:{salt}:{digest}"


def verify_password(plain_password: str, stored_hash: str) -> bool:
    """Verify a password against a stored pbkdf2_sha256:salt:hex hash."""
    parts = stored_hash.split(":")
    if len(parts) != 3 or parts[0] != "pbkdf2_sha256":
        return False
    _, salt, expected_hex = parts
    actual_hex = hashlib.pbkdf2_hmac(
        "sha256",
        plain_password.encode("utf-8"),
        salt.encode("utf-8"),
        PBKDF2_ITERATIONS,
    ).hex()
    return hmac.compare_digest(actual_hex, expected_hex)


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def create_access_token(
    actor_id: str,
    email: str,
    full_name: str,
    actor_type: str,
    role: str,
) -> str:
    """Create a compact HMAC-SHA256 signed bearer token."""
    settings = get_settings()
    now = int(time.time())
    payload: dict[str, Any] = {
        "sub": actor_id,
        "email": email,
        "name": full_name,
        "actor_type": actor_type,
        "role": role,
        "iat": now,
        "exp": now + settings.token_ttl_hours * 3600,
    }
    payload_b64 = _b64url_encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    signature = hmac.new(
        settings.auth_secret.encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{payload_b64}.{_b64url_encode(signature)}"


def decode_access_token(token: str) -> AuthenticatedActor:
    """Validate signature and expiration of a bearer token."""
    settings = get_settings()
    try:
        payload_b64, sig_b64 = token.split(".", 1)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token format.",
        ) from exc

    expected_sig = hmac.new(
        settings.auth_secret.encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).digest()

    try:
        actual_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(actual_sig, expected_sig):
            raise ValueError("Signature mismatch")
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or tampered authentication token.",
        ) from exc

    if int(payload.get("exp", 0)) < int(time.time()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token has expired. Please sign in again.",
        )

    try:
        actor_id = str(payload["sub"]).strip()
        email = str(payload["email"]).strip()
        full_name = str(payload["name"]).strip()
        actor_type = str(payload["actor_type"]).strip()
        role = str(payload["role"]).strip()
        if not actor_id or not email or actor_type not in ("customer", "admin") or not role:
            raise ValueError("Missing or invalid token claims")
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token claims.",
        ) from exc

    return AuthenticatedActor(
        id=actor_id,
        email=email,
        full_name=full_name,
        actor_type=actor_type,
        role=role,
    )


def _require_bearer_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> AuthenticatedActor:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Provide Authorization: Bearer <token>.",
        )
    return decode_access_token(credentials.credentials)


def get_current_customer(
    actor: AuthenticatedActor = Depends(_require_bearer_token),
) -> AuthenticatedActor:
    """Allow only authenticated Zendora customers."""
    if actor.actor_type != "customer":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Customer account required for this endpoint.",
        )
    return actor


def get_current_admin(
    actor: AuthenticatedActor = Depends(_require_bearer_token),
) -> AuthenticatedActor:
    """Allow only authenticated Zendora internal admin/support staff."""
    if actor.actor_type != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Protected internal admin access required.",
        )
    return actor

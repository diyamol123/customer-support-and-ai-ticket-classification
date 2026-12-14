"""Pydantic request schemas for protected internal Admin operations."""

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class ApprovalDecisionRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    decision: Literal["approved", "rejected"]
    admin_notes: str = Field(default="", max_length=1000)


class IncidentStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    status: Literal["open", "acknowledged", "mitigated", "resolved", "dismissed"]
    notes: str = Field(default="", max_length=1000)


class ClusterGroupResolveRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    resolution_note: str = Field(default="", max_length=1000)


class IncidentRemediateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    remediation_note: str = Field(default="", max_length=1000)


class OrderRecoveryRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    admin_notes: str = Field(default="", max_length=1000)


class CopilotReplyRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    reply_text: str = Field(min_length=3, max_length=3000)
    next_status: Literal[
        "in_progress",
        "awaiting_customer",
        "pending_approval",
        "escalated",
        "resolved",
        "closed",
    ] | None = None


class CustomerMemoryUpdateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    communication_preference: str | None = Field(default=None, max_length=80)
    corrected_notes: str | None = Field(default=None, max_length=1000)
    retention_opt_out: bool | None = None


class SlaPolicyUpdateRequest(BaseModel):
    critical: int = Field(ge=5, le=10080)
    high: int = Field(ge=5, le=10080)
    medium: int = Field(ge=5, le=10080)
    low: int = Field(ge=5, le=10080)


class CrossSignalPromoteRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    signature: str = Field(min_length=2, max_length=120)


class EvalLabRunRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    subject: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=3000)
    scenario: Literal[
        "clean_account",
        "missing_order_450",
        "missing_order_750",
        "duplicate_399",
        "delayed_order",
        "confirmed_order_address",
    ] = "clean_account"
    expected_category: str | None = Field(default=None, max_length=80)
    expected_priority: Literal["low", "medium", "high", "critical"] | None = None

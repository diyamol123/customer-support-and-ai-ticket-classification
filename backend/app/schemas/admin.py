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

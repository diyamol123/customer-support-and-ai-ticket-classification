"""Pydantic request schemas for Milestone 4 Integrated Customer Helpdesk APIs."""

import re
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

_BASE64_BODY_RE = re.compile(r"^[A-Za-z0-9+/=\s]+$")


class TicketAttachmentRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(..., min_length=1, max_length=120)
    mime_type: Literal["image/png", "image/jpeg", "image/webp"]
    data_url: str = Field(..., min_length=32, max_length=450000)
    size_bytes: int | None = Field(default=None, ge=1, le=350000)

    @model_validator(mode="after")
    def validate_data_url(self) -> "TicketAttachmentRequest":
        prefix = f"data:{self.mime_type};base64,"
        if not self.data_url.startswith(prefix):
            raise ValueError("Screenshot data_url must match mime_type base64 header.")
        body = self.data_url[len(prefix) :]
        if not body or not _BASE64_BODY_RE.match(body):
            raise ValueError("Screenshot payload must be valid base64 image data.")
        return self


class CustomerPrivacyUpdateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    communication_preference: Literal[
        "standard_concise",
        "detailed_updates",
        "priority_callback",
    ] | None = None
    retention_opt_out: bool | None = None


class CreateHelpdeskTicketRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    channel: Literal["chat", "email_sim"] = "chat"
    subject: str = Field(..., min_length=2, max_length=200)
    message: str = Field(..., min_length=2, max_length=3000)
    order_id: str | None = None
    payment_id: str | None = None
    order_reference: str | None = Field(default=None, max_length=120)
    transaction_reference: str | None = Field(default=None, max_length=120)
    attachments: list[TicketAttachmentRequest] = Field(default_factory=list, max_length=2)


class SimulatedEmailRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    sender_email: str = Field(..., min_length=5, max_length=180)
    subject: str = Field(..., min_length=3, max_length=200)
    message: str = Field(..., min_length=5, max_length=3000)
    order_reference: str | None = Field(default=None, max_length=120)
    transaction_reference: str | None = Field(default=None, max_length=120)
    attachments: list[TicketAttachmentRequest] = Field(default_factory=list, max_length=2)


class TicketFollowupMessageRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    message: str = Field(default="", max_length=2000)
    transaction_reference: str | None = Field(default=None, max_length=120)
    attachments: list[TicketAttachmentRequest] = Field(default_factory=list, max_length=2)

    @model_validator(mode="after")
    def require_content_or_attachment(self) -> "TicketFollowupMessageRequest":
        if (
            not self.message.strip()
            and not (self.transaction_reference and self.transaction_reference.strip())
            and not self.attachments
        ):
            raise ValueError(
                "Please enter a message, transaction reference, or attach a screenshot."
            )
        return self


class CustomerPrivacyUpdateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    communication_preference: Literal[
        "standard_concise",
        "detailed_updates",
        "priority_callback",
    ] | None = None
    retention_opt_out: bool | None = None

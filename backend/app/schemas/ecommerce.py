"""Pydantic request/response models for Milestone 2 Auth and E-Commerce APIs."""

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class CustomerRegisterRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=180)
    phone: str | None = Field(default=None, max_length=30)
    password: str = Field(..., min_length=6, max_length=128)


class LoginRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    email: str = Field(..., min_length=5, max_length=180)
    password: str = Field(..., min_length=1, max_length=128)


class CartItemAddRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    product_id: str = Field(..., min_length=1)
    quantity: int = Field(default=1, ge=1, le=50)


class CartItemUpdateRequest(BaseModel):
    quantity: int = Field(..., ge=1, le=50)


DemoScenario = Literal[
    "scenario_a",
    "scenario_b",
    "scenario_c",
    "scenario_d",
    "scenario_e",
]

PaymentMethod = Literal["mock_upi", "mock_card", "mock_netbanking"]


class CheckoutRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    shipping_address: str = Field(..., min_length=5, max_length=400)
    payment_method: PaymentMethod = "mock_upi"
    demo_scenario: DemoScenario = "scenario_a"
    checkout_ref: str | None = Field(default=None, max_length=80)
    payment_status_mode: Literal["default", "pending", "failed"] = "default"


class OrderCancelRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    reason: str = Field(
        default="Customer requested cancellation",
        min_length=3,
        max_length=300,
    )

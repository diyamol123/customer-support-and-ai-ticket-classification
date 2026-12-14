"""Authentication routes for Zendora customers and internal admin staff."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.security import (
    AuthenticatedActor,
    create_access_token,
    get_current_customer,
    hash_password,
    verify_password,
)
from app.db.supabase_client import SupabaseClient
from app.dependencies import get_db
from app.schemas.ecommerce import CustomerRegisterRequest, LoginRequest

router = APIRouter(prefix="/api/auth", tags=["Auth"])


@router.post("/customer/register", status_code=status.HTTP_201_CREATED)
def register_customer(
    payload: CustomerRegisterRequest,
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Register a new Zendora customer account."""
    email = payload.email.strip().lower()
    existing = db.select_one("customers", columns="id,email", filters={"email": f"eq.{email}"})
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    inserted = db.insert(
        "customers",
        {
            "full_name": payload.full_name.strip(),
            "email": email,
            "phone": payload.phone.strip() if payload.phone else None,
            "password_hash": hash_password(payload.password),
        },
    )
    customer = inserted[0]
    token = create_access_token(
        actor_id=customer["id"],
        email=customer["email"],
        full_name=customer["full_name"],
        actor_type="customer",
        role="customer",
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "actor_type": "customer",
        "role": "customer",
        "user": {
            "id": customer["id"],
            "full_name": customer["full_name"],
            "email": customer["email"],
            "phone": customer.get("phone"),
        },
    }


@router.post("/customer/login")
def login_customer(
    payload: LoginRequest,
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Authenticate a Zendora customer and return a signed bearer token."""
    email = payload.email.strip().lower()
    customer = db.select_one("customers", filters={"email": f"eq.{email}"})
    if not customer or not verify_password(payload.password, customer["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    token = create_access_token(
        actor_id=customer["id"],
        email=customer["email"],
        full_name=customer["full_name"],
        actor_type="customer",
        role="customer",
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "actor_type": "customer",
        "role": "customer",
        "user": {
            "id": customer["id"],
            "full_name": customer["full_name"],
            "email": customer["email"],
            "phone": customer.get("phone"),
        },
    }


@router.post("/admin/login")
def login_admin(
    payload: LoginRequest,
    db: SupabaseClient = Depends(get_db),
) -> dict[str, object]:
    """Authenticate an internal Zendora admin/support user."""
    email = payload.email.strip().lower()
    admin = db.select_one("admin_users", filters={"email": f"eq.{email}"})
    if (
        not admin
        or not admin.get("is_active", False)
        or not verify_password(payload.password, admin["password_hash"])
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid admin credentials.",
        )

    token = create_access_token(
        actor_id=admin["id"],
        email=admin["email"],
        full_name=admin["full_name"],
        actor_type="admin",
        role=admin["role"],
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "actor_type": "admin",
        "role": admin["role"],
        "user": {
            "id": admin["id"],
            "full_name": admin["full_name"],
            "email": admin["email"],
            "role": admin["role"],
        },
    }


@router.get("/me")
def get_me(customer: AuthenticatedActor = Depends(get_current_customer)) -> dict[str, object]:
    """Return the authenticated customer profile from the verified token."""
    return {
        "id": customer.id,
        "email": customer.email,
        "full_name": customer.full_name,
        "actor_type": customer.actor_type,
        "role": customer.role,
    }

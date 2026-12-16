"""Backend e-commerce, cart validation, mock payment, order, and refund services.

All pricing, stock checks, payment simulations, order creation, and demo
failure scenarios execute strictly on the backend and persist in Supabase.
"""

from datetime import datetime, timedelta, timezone
import secrets
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status

from app.db.supabase_client import SupabaseClient
from app.schemas.ecommerce import CheckoutRequest

MOCK_PAYMENT_NOTICE = "Simulated payment record (sandbox mode — no real funds charged)."
MOCK_REFUND_NOTICE = "Simulated refund record (sandbox mode)."

DEMO_SCENARIOS_CATALOG = [
    {
        "code": "scenario_a",
        "title": "Scenario A — Normal Shopping",
        "description": "Mock payment succeeds, order is created and confirmed, and delivery tracking begins.",
    },
    {
        "code": "scenario_b",
        "title": "Scenario B — Payment Succeeded, Order Missing",
        "description": "Mock payment is captured, but simulated order creation fails leaving order_id=NULL and an error event.",
    },
    {
        "code": "scenario_c",
        "title": "Scenario C — Duplicate Payment",
        "description": "One order is created while two succeeded mock payments are recorded for the same checkout reference.",
    },
    {
        "code": "scenario_d",
        "title": "Scenario D — Delivery Delay",
        "description": "Order is created, but shipment tracking enters delayed state with a sorting hub delay reason.",
    },
    {
        "code": "scenario_e",
        "title": "Scenario E — Refund Pending",
        "description": "Order is cancelled after payment capture and a simulated refund record is created in pending status.",
    },
]


def _is_valid_uuid(value: str) -> bool:
    try:
        UUID(value)
        return True
    except ValueError:
        return False


def _gen_ref(prefix: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%y%m%d%H%M%S")
    suffix = secrets.token_hex(2).upper()
    return f"{prefix}-{stamp}-{suffix}"


def _record_system_event(
    db: SupabaseClient,
    event_type: str,
    severity: str,
    customer_id: str,
    checkout_ref: str,
    payload: dict[str, Any],
    payment_id: str | None = None,
    order_id: str | None = None,
) -> dict[str, Any]:
    rows = db.insert(
        "system_events",
        {
            "event_type": event_type,
            "severity": severity,
            "customer_id": customer_id,
            "payment_id": payment_id,
            "order_id": order_id,
            "checkout_ref": checkout_ref,
            "payload": payload,
            "processed_for_incident": False,
        },
    )
    if event_type in (
        "order_creation_failed",
        "checkout_failed",
        "duplicate_payment_detected",
        "delivery_delayed",
    ):
        _maybe_run_silent_threshold_scan(db)
    return rows[0]


def _maybe_run_silent_threshold_scan(db: SupabaseClient) -> None:
    """Auto-trigger silent detection when unprocessed failure telemetry reaches incident threshold."""
    try:
        from app.services.silent_detector_service import (
            get_silent_detection_thresholds,
            scan_silent_issues,
        )

        thresholds = get_silent_detection_thresholds(db)
        unprocessed = db.select(
            "system_events",
            columns="id",
            filters={"processed_for_incident": "eq.false"},
        )
        if len(unprocessed) >= int(thresholds.get("incident", 4)):
            scan_silent_issues(db, triggered_by="auto_checkout_threshold")
    except Exception:
        pass


def list_categories(db: SupabaseClient) -> list[dict[str, Any]]:
    """Return all Zendora product categories sorted alphabetically."""
    return db.select("categories", order="name.asc")


def list_products(
    db: SupabaseClient,
    category_slug: str | None = None,
    search: str | None = None,
    in_stock: bool = False,
) -> list[dict[str, Any]]:
    """List active Zendora products with category info and optional filters."""
    categories = db.select("categories")
    categories_by_id = {cat["id"]: cat for cat in categories}

    filters: dict[str, str] = {"is_active": "eq.true"}
    if category_slug:
        matched = next((c for c in categories if c["slug"] == category_slug), None)
        if not matched:
            return []
        filters["category_id"] = f"eq.{matched['id']}"
    if in_stock:
        filters["stock_quantity"] = "gt.0"

    products = db.select("products", filters=filters, order="sku.asc")

    if search:
        q = search.strip().lower()
        products = [
            p
            for p in products
            if q in p["name"].lower()
            or q in p["description"].lower()
            or q in p["sku"].lower()
        ]

    for product in products:
        cat = categories_by_id.get(product["category_id"])
        product["category_name"] = cat["name"] if cat else None
        product["category_slug"] = cat["slug"] if cat else None
        product["currency"] = "INR"
    return products


def get_product(db: SupabaseClient, product_id_or_slug: str) -> dict[str, Any]:
    """Fetch one active product by UUID or slug."""
    field = "id" if _is_valid_uuid(product_id_or_slug) else "slug"
    product = db.select_one(
        "products",
        filters={field: f"eq.{product_id_or_slug}", "is_active": "eq.true"},
    )
    if not product:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found.",
        )

    category = db.select_one("categories", filters={"id": f"eq.{product['category_id']}"})
    product["category_name"] = category["name"] if category else None
    product["category_slug"] = category["slug"] if category else None
    product["currency"] = "INR"
    return product


def get_and_validate_cart(db: SupabaseClient, customer_id: str) -> dict[str, Any]:
    """Load the customer's persistent cart and validate prices and stock on the backend."""
    raw_items = db.select(
        "cart_items",
        filters={"customer_id": f"eq.{customer_id}"},
        order="created_at.asc",
    )
    if not raw_items:
        return {
            "valid": False,
            "issues": ["Your cart is empty."],
            "items": [],
            "item_count": 0,
            "total_amount": 0.0,
            "currency": "INR",
        }

    products = db.select("products")
    products_by_id = {p["id"]: p for p in products}

    items: list[dict[str, Any]] = []
    issues: list[str] = []
    total_amount = 0.0
    item_count = 0

    for row in raw_items:
        product = products_by_id.get(row["product_id"])
        if not product or not product["is_active"]:
            issues.append(f"Product {row['product_id']} is no longer available.")
            continue

        unit_price = float(product["price"])
        qty = int(row["quantity"])
        stock = int(product["stock_quantity"])
        if stock < qty:
            issues.append(
                f"Insufficient stock for '{product['name']}' (requested {qty}, available {stock})."
            )

        subtotal = round(unit_price * qty, 2)
        total_amount = round(total_amount + subtotal, 2)
        item_count += qty
        items.append(
            {
                "id": row["id"],
                "product_id": product["id"],
                "sku": product["sku"],
                "name": product["name"],
                "slug": product["slug"],
                "image_url": product["image_url"],
                "unit_price": unit_price,
                "quantity": qty,
                "subtotal": subtotal,
                "stock_quantity": stock,
                "currency": "INR",
            }
        )

    return {
        "valid": len(issues) == 0 and len(items) > 0,
        "issues": issues,
        "items": items,
        "item_count": item_count,
        "total_amount": total_amount,
        "currency": "INR",
    }


def add_to_cart(
    db: SupabaseClient, customer_id: str, product_id: str, quantity: int
) -> dict[str, Any]:
    """Add a product to the customer's cart after validating stock."""
    if not _is_valid_uuid(product_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid product_id format.",
        )

    product = db.select_one(
        "products",
        filters={"id": f"eq.{product_id}", "is_active": "eq.true"},
    )
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")

    existing = db.select_one(
        "cart_items",
        filters={"customer_id": f"eq.{customer_id}", "product_id": f"eq.{product_id}"},
    )
    new_qty = quantity + (int(existing["quantity"]) if existing else 0)
    if int(product["stock_quantity"]) < new_qty:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only {product['stock_quantity']} unit(s) of '{product['name']}' available in stock.",
        )

    if existing:
        db.update("cart_items", filters={"id": f"eq.{existing['id']}"}, payload={"quantity": new_qty})
    else:
        db.insert(
            "cart_items",
            {"customer_id": customer_id, "product_id": product_id, "quantity": quantity},
        )
    return get_and_validate_cart(db, customer_id)


def update_cart_item(
    db: SupabaseClient, customer_id: str, item_id: str, quantity: int
) -> dict[str, Any]:
    """Update quantity of a cart item owned by the current customer."""
    if not _is_valid_uuid(item_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid cart item ID.")

    existing = db.select_one(
        "cart_items",
        filters={"id": f"eq.{item_id}", "customer_id": f"eq.{customer_id}"},
    )
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cart item not found.")

    product = db.select_one("products", filters={"id": f"eq.{existing['product_id']}"})
    if not product or int(product["stock_quantity"]) < quantity:
        available = product["stock_quantity"] if product else 0
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Requested quantity exceeds available stock ({available}).",
        )

    db.update("cart_items", filters={"id": f"eq.{item_id}"}, payload={"quantity": quantity})
    return get_and_validate_cart(db, customer_id)


def remove_cart_item(db: SupabaseClient, customer_id: str, item_id: str) -> dict[str, Any]:
    """Remove a cart item owned by the current customer."""
    if not _is_valid_uuid(item_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid cart item ID.")

    deleted = db.delete(
        "cart_items",
        filters={"id": f"eq.{item_id}", "customer_id": f"eq.{customer_id}"},
    )
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cart item not found.")
    return get_and_validate_cart(db, customer_id)


def _create_order_bundle(
    db: SupabaseClient,
    customer_id: str,
    checkout_ref: str,
    cart: dict[str, Any],
    shipping_address: str,
    order_status: str,
    delivery_status: str,
    demo_scenario: str,
    delay_reason: str | None = None,
    estimated_days_offset: int = 2,
    decrement_stock: bool = True,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Persist order, order_items, delivery record, and optionally decrement stock."""
    order_rows = db.insert(
        "orders",
        {
            "order_number": _gen_ref("ZND-ORD"),
            "customer_id": customer_id,
            "checkout_ref": checkout_ref,
            "total_amount": cart["total_amount"],
            "status": order_status,
            "shipping_address": shipping_address,
            "demo_scenario": demo_scenario,
        },
    )
    order = order_rows[0]

    order_items_payload = [
        {
            "order_id": order["id"],
            "product_id": item["product_id"],
            "product_name": item["name"],
            "unit_price": item["unit_price"],
            "quantity": item["quantity"],
            "subtotal": item["subtotal"],
        }
        for item in cart["items"]
    ]
    created_items = db.insert("order_items", order_items_payload)

    est_dt = (datetime.now(timezone.utc) + timedelta(days=estimated_days_offset)).isoformat()
    delivery_rows = db.insert(
        "deliveries",
        {
            "order_id": order["id"],
            "tracking_number": _gen_ref("ZND-TRK"),
            "carrier": "Zendora Express",
            "status": delivery_status,
            "estimated_delivery_at": None if delivery_status == "cancelled" else est_dt,
            "delay_reason": delay_reason,
            "current_hub": (
                "Kochi Central Sorting Hub"
                if delivery_status == "delayed"
                else "Cancelled before dispatch"
                if delivery_status == "cancelled"
                else "Kochi City Dispatch"
            ),
        },
    )
    delivery = delivery_rows[0]

    if decrement_stock:
        for item in cart["items"]:
            new_stock = max(0, int(item["stock_quantity"]) - int(item["quantity"]))
            db.update(
                "products",
                filters={"id": f"eq.{item['product_id']}"},
                payload={"stock_quantity": new_stock},
            )

    order["items"] = created_items
    order["delivery"] = delivery
    return order, delivery


def _create_mock_payment(
    db: SupabaseClient,
    customer_id: str,
    checkout_ref: str,
    amount: float,
    payment_method: str,
    demo_scenario: str,
    order_id: str | None = None,
    failure_reason: str | None = None,
    payment_status: str = "succeeded",
) -> dict[str, Any]:
    rows = db.insert(
        "payments",
        {
            "payment_ref": _gen_ref("ZND-PAY"),
            "customer_id": customer_id,
            "order_id": order_id,
            "checkout_ref": checkout_ref,
            "amount": amount,
            "currency": "INR",
            "payment_method": payment_method,
            "status": payment_status,
            "is_mock": True,
            "failure_reason": failure_reason,
            "demo_scenario": demo_scenario,
        },
    )
    payment = rows[0]
    payment["mock_notice"] = MOCK_PAYMENT_NOTICE
    return payment


def execute_checkout(
    db: SupabaseClient, customer_id: str, req: CheckoutRequest
) -> dict[str, Any]:
    """Run cart validation, controlled mock payment, and deterministic demo scenario."""
    from app.services.reconciliation_service import upsert_reconciliation_case_for_payment

    cart = get_and_validate_cart(db, customer_id)
    if not cart["valid"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"message": "Cart validation failed.", "issues": cart["issues"]},
        )

    checkout_ref = (req.checkout_ref or _gen_ref("CHK")).strip()
    existing_payments = db.select(
        "payments",
        columns="id,payment_ref",
        filters={"checkout_ref": f"eq.{checkout_ref}"},
        limit=1,
    )
    if existing_payments:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Checkout reference '{checkout_ref}' has already been processed.",
        )

    scenario = req.demo_scenario
    amount = float(cart["total_amount"])
    checkout_snapshot: dict[str, Any] = {
        "customer_id": customer_id,
        "checkout_ref": checkout_ref,
        "shipping_address": req.shipping_address,
        "payment_method": req.payment_method,
        "total_amount": amount,
        "currency": "INR",
        "items": [
            {
                "product_id": i["product_id"],
                "sku": i["sku"],
                "name": i["name"],
                "unit_price": i["unit_price"],
                "quantity": i["quantity"],
                "subtotal": i["subtotal"],
            }
            for i in cart["items"]
        ],
    }

    if req.payment_status_mode in ("pending", "failed"):
        p_stat = req.payment_status_mode
        fail_msg = (
            "Simulated payment awaiting gateway confirmation"
            if p_stat == "pending"
            else "Simulated payment declined by mock bank"
        )
        payment = _create_mock_payment(
            db,
            customer_id=customer_id,
            checkout_ref=checkout_ref,
            amount=amount,
            payment_method=req.payment_method,
            demo_scenario=scenario,
            order_id=None,
            failure_reason=fail_msg,
            payment_status=p_stat,
        )
        _record_system_event(
            db,
            event_type="payment_pending" if p_stat == "pending" else "checkout_failed",
            severity="warning" if p_stat == "pending" else "error",
            customer_id=customer_id,
            payment_id=payment["id"],
            checkout_ref=checkout_ref,
            payload={"amount": amount, "payment_ref": payment["payment_ref"], "status": p_stat},
        )
        upsert_reconciliation_case_for_payment(
            db,
            payment,
            checkout_snapshot=checkout_snapshot,
            reconciliation_status="human_review_required" if p_stat == "pending" else "recovery_failed",
            failure_mode="payment_pending_unconfirmed" if p_stat == "pending" else "payment_failed_no_order",
            verification_notes=fail_msg,
            failure_reason=fail_msg,
        )
        return {
            "outcome": "payment_pending" if p_stat == "pending" else "payment_failed",
            "demo_scenario": scenario,
            "checkout_ref": checkout_ref,
            "payment_status": p_stat,
            "order_created": False,
            "message": fail_msg,
            "is_mock": True,
            "mock_notice": MOCK_PAYMENT_NOTICE,
            "payments": [payment],
            "order": None,
            "refund": None,
        }

    # Scenario B: Mock payment succeeds, but order creation fails (no order row created)
    if scenario == "scenario_b":
        payment = _create_mock_payment(
            db,
            customer_id=customer_id,
            checkout_ref=checkout_ref,
            amount=amount,
            payment_method=req.payment_method,
            demo_scenario=scenario,
            order_id=None,
            failure_reason="Simulated order creation timeout after mock payment capture",
        )
        _record_system_event(
            db,
            event_type="order_creation_failed",
            severity="error",
            customer_id=customer_id,
            payment_id=payment["id"],
            checkout_ref=checkout_ref,
            payload={
                "amount": amount,
                "payment_ref": payment["payment_ref"],
                "items": [{"sku": i["sku"], "qty": i["quantity"]} for i in cart["items"]],
                "checkout_snapshot": checkout_snapshot,
                "error": "ORDER_SERVICE_WRITE_TIMEOUT",
            },
        )
        upsert_reconciliation_case_for_payment(
            db,
            payment,
            checkout_snapshot=checkout_snapshot,
            reconciliation_status="recovery_pending",
            failure_mode="payment_succeeded_order_creation_failed",
            verification_notes="Captured payment missing order; verified checkout snapshot persisted for safe recovery.",
            failure_reason="ORDER_SERVICE_WRITE_TIMEOUT",
        )
        db.delete("cart_items", filters={"customer_id": f"eq.{customer_id}"})
        return {
            "outcome": "order_creation_failed",
            "demo_scenario": scenario,
            "checkout_ref": checkout_ref,
            "payment_status": "succeeded",
            "order_created": False,
            "message": "Your simulated payment succeeded, but order creation failed. No order number was generated.",
            "is_mock": True,
            "mock_notice": MOCK_PAYMENT_NOTICE,
            "payments": [payment],
            "order": None,
            "refund": None,
        }

    # Scenarios A, C, D, E all create an order bundle
    order_status = "delayed" if scenario == "scenario_d" else "cancelled" if scenario == "scenario_e" else "confirmed"
    delivery_status = "delayed" if scenario == "scenario_d" else "cancelled" if scenario == "scenario_e" else "in_transit"
    delay_reason = (
        "Simulated weather backlog at Kochi Central Sorting Hub"
        if scenario == "scenario_d"
        else None
    )
    est_days = -1 if scenario == "scenario_d" else 2
    decrement_stock = scenario != "scenario_e"

    order, _ = _create_order_bundle(
        db,
        customer_id=customer_id,
        checkout_ref=checkout_ref,
        cart=cart,
        shipping_address=req.shipping_address,
        order_status=order_status,
        delivery_status=delivery_status,
        demo_scenario=scenario,
        delay_reason=delay_reason,
        estimated_days_offset=est_days,
        decrement_stock=decrement_stock,
    )

    primary_payment = _create_mock_payment(
        db,
        customer_id=customer_id,
        checkout_ref=checkout_ref,
        amount=amount,
        payment_method=req.payment_method,
        demo_scenario=scenario,
        order_id=order["id"],
    )
    payments = [primary_payment]
    refund_record: dict[str, Any] | None = None

    if scenario == "scenario_c":
        duplicate_payment = _create_mock_payment(
            db,
            customer_id=customer_id,
            checkout_ref=checkout_ref,
            amount=amount,
            payment_method=req.payment_method,
            demo_scenario=scenario,
            order_id=None,
            failure_reason="Simulated duplicate gateway callback for existing checkout_ref",
        )
        payments.append(duplicate_payment)
        _record_system_event(
            db,
            event_type="duplicate_payment_detected",
            severity="warning",
            customer_id=customer_id,
            payment_id=duplicate_payment["id"],
            order_id=order["id"],
            checkout_ref=checkout_ref,
            payload={"amount": amount, "payment_refs": [p["payment_ref"] for p in payments]},
        )
        outcome = "duplicate_payment_occurred"
        message = "Order created, but two simulated payments were recorded for this checkout."
    elif scenario == "scenario_d":
        _record_system_event(
            db,
            event_type="delivery_delayed",
            severity="warning",
            customer_id=customer_id,
            payment_id=primary_payment["id"],
            order_id=order["id"],
            checkout_ref=checkout_ref,
            payload={"order_number": order["order_number"], "reason": delay_reason},
        )
        outcome = "order_delayed"
        message = "Order confirmed, but shipment tracking reports a sorting hub delay."
    elif scenario == "scenario_e":
        refund_rows = db.insert(
            "refunds",
            {
                "refund_ref": _gen_ref("ZND-REF"),
                "payment_id": primary_payment["id"],
                "order_id": order["id"],
                "customer_id": customer_id,
                "ticket_id": None,
                "amount": amount,
                "currency": "INR",
                "reason": f"Order {order['order_number']} cancelled at checkout (Scenario E)",
                "refund_type": "automatic_ai",
                "status": "pending",
                "validation_status": "pending",
                "idempotency_key": f"refund:{primary_payment['id']}",
                "is_mock": True,
            },
        )
        refund_record = refund_rows[0]
        refund_record["mock_notice"] = MOCK_REFUND_NOTICE
        _record_system_event(
            db,
            event_type="refund_pending",
            severity="info",
            customer_id=customer_id,
            payment_id=primary_payment["id"],
            order_id=order["id"],
            checkout_ref=checkout_ref,
            payload={"refund_ref": refund_record["refund_ref"], "amount": amount},
        )
        outcome = "refund_pending"
        message = "Order was cancelled and a simulated refund is currently pending."
    else:
        _record_system_event(
            db,
            event_type="checkout_succeeded",
            severity="info",
            customer_id=customer_id,
            payment_id=primary_payment["id"],
            order_id=order["id"],
            checkout_ref=checkout_ref,
            payload={"order_number": order["order_number"], "amount": amount},
        )
        outcome = "order_confirmed"
        message = f"Order {order['order_number']} confirmed!"

    db.delete("cart_items", filters={"customer_id": f"eq.{customer_id}"})
    return {
        "outcome": outcome,
        "demo_scenario": scenario,
        "checkout_ref": checkout_ref,
        "payment_status": "succeeded",
        "order_created": True,
        "message": message,
        "is_mock": True,
        "mock_notice": MOCK_PAYMENT_NOTICE,
        "payments": payments,
        "order": order,
        "refund": refund_record,
    }


def _hydrate_order(db: SupabaseClient, order: dict[str, Any]) -> dict[str, Any]:
    order_id = order["id"]
    order["items"] = db.select("order_items", filters={"order_id": f"eq.{order_id}"})
    order["delivery"] = db.select_one("deliveries", filters={"order_id": f"eq.{order_id}"})
    payments = db.select(
        "payments",
        filters={"checkout_ref": f"eq.{order['checkout_ref']}"}
        if order.get("checkout_ref")
        else {"order_id": f"eq.{order_id}"},
        order="created_at.asc",
    )
    for p in payments:
        p["mock_notice"] = MOCK_PAYMENT_NOTICE
    order["payments"] = payments
    refunds = db.select("refunds", filters={"order_id": f"eq.{order_id}"})
    for r in refunds:
        r["mock_notice"] = MOCK_REFUND_NOTICE
    order["refunds"] = refunds
    return order


def list_customer_orders(db: SupabaseClient, customer_id: str) -> list[dict[str, Any]]:
    """List only the authenticated customer's orders."""
    orders = db.select(
        "orders",
        filters={"customer_id": f"eq.{customer_id}"},
        order="created_at.desc",
    )
    return [_hydrate_order(db, order) for order in orders]


def get_customer_order(
    db: SupabaseClient, customer_id: str, order_id: str
) -> dict[str, Any]:
    """Fetch a single order strictly owned by the authenticated customer."""
    if not _is_valid_uuid(order_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid order ID.")

    order = db.select_one("orders", filters={"id": f"eq.{order_id}"})
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    if order["customer_id"] != customer_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: you can only view your own orders.",
        )
    return _hydrate_order(db, order)


def get_order_tracking(
    db: SupabaseClient, customer_id: str, order_id: str
) -> dict[str, Any]:
    """Fetch delivery tracking details for an order owned by the current customer."""
    order = get_customer_order(db, customer_id, order_id)
    delivery = order.get("delivery")
    if not delivery:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Delivery record not found for this order.",
        )
    return {
        "order_id": order["id"],
        "order_number": order["order_number"],
        "order_status": order["status"],
        "delivery": delivery,
    }


def cancel_customer_order(
    db: SupabaseClient, customer_id: str, order_id: str, reason: str
) -> dict[str, Any]:
    """Cancel an eligible order owned by the current customer and record a pending mock refund."""
    order = get_customer_order(db, customer_id, order_id)
    if order["status"] in ("delivered", "cancelled", "refunded"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Order cannot be cancelled while status is '{order['status']}'.",
        )

    db.update("orders", filters={"id": f"eq.{order_id}"}, payload={"status": "cancelled"})
    if order.get("delivery"):
        db.update(
            "deliveries",
            filters={"order_id": f"eq.{order_id}"},
            payload={"status": "cancelled", "current_hub": "Cancelled by customer"},
        )

    # Restore inventory for cancelled order items
    for item in order.get("items", []):
        product = db.select_one("products", filters={"id": f"eq.{item['product_id']}"})
        if product:
            restored = int(product["stock_quantity"]) + int(item["quantity"])
            db.update(
                "products",
                filters={"id": f"eq.{product['id']}"},
                payload={"stock_quantity": restored},
            )

    refund_record: dict[str, Any] | None = None
    succeeded_payment = next(
        (p for p in order.get("payments", []) if p["status"] == "succeeded"),
        None,
    )
    if succeeded_payment:
        idem_key = f"refund:{succeeded_payment['id']}"
        existing_refund = db.select_one(
            "refunds", filters={"idempotency_key": f"eq.{idem_key}"}
        )
        if existing_refund:
            refund_record = existing_refund
        else:
            refund_rows = db.insert(
                "refunds",
                {
                    "refund_ref": _gen_ref("ZND-REF"),
                    "payment_id": succeeded_payment["id"],
                    "order_id": order["id"],
                    "customer_id": customer_id,
                    "ticket_id": None,
                    "amount": float(succeeded_payment["amount"]),
                    "currency": "INR",
                    "reason": reason,
                    "refund_type": "automatic_ai",
                    "status": "pending",
                    "validation_status": "pending",
                    "idempotency_key": idem_key,
                    "is_mock": True,
                },
            )
            refund_record = refund_rows[0]
        refund_record["mock_notice"] = MOCK_REFUND_NOTICE

    _record_system_event(
        db,
        event_type="order_cancelled",
        severity="info",
        customer_id=customer_id,
        payment_id=succeeded_payment["id"] if succeeded_payment else None,
        order_id=order["id"],
        checkout_ref=order.get("checkout_ref") or order["order_number"],
        payload={"reason": reason, "refund_ref": refund_record["refund_ref"] if refund_record else None},
    )

    updated_order = get_customer_order(db, customer_id, order_id)
    return {
        "message": f"Order {updated_order['order_number']} has been cancelled.",
        "order": updated_order,
        "refund": refund_record,
    }


def list_customer_payments(db: SupabaseClient, customer_id: str) -> list[dict[str, Any]]:
    """Return mock payment records strictly for the authenticated customer."""
    payments = db.select(
        "payments",
        filters={"customer_id": f"eq.{customer_id}"},
        order="created_at.desc",
    )
    for payment in payments:
        payment["mock_notice"] = MOCK_PAYMENT_NOTICE
    return payments


def list_customer_refunds(db: SupabaseClient, customer_id: str) -> list[dict[str, Any]]:
    """Return simulated refund records strictly for the authenticated customer."""
    refunds = db.select(
        "refunds",
        filters={"customer_id": f"eq.{customer_id}"},
        order="created_at.desc",
    )
    for refund in refunds:
        refund["mock_notice"] = MOCK_REFUND_NOTICE
    return refunds

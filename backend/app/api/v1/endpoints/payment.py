import hashlib
import hmac
import json
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.database import get_db
from app.core.rate_limit import limiter
from app.models.order import Order, OrderStatus
from app.models.payment import PaymentEvent, PaymentException
from app.models.user import User, UserRole
from app.schemas.common import ApiResponse
from app.schemas.payment import (
    PaymentOrderRequest, PaymentOrderResponse, PaymentVerificationRequest, PaymentVerificationResponse,
    RefundRequest, RefundResponse,
)
from app.services.order_maintenance import ONLINE_PAYMENT_MODE
from app.services.payment_reconciliation import paise, record_capture, refund_order, require_gateway, sync_provider_refund
from app.services.settlement_ledger import lock_order_payees
from app.services.payment_service import payment_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/payment", tags=["Payment Endpoints"])
DISPUTE_EVENTS = frozenset(
    f"payment.dispute.{status}"
    for status in ("created", "won", "lost", "closed", "under_review", "action_required")
)


@router.post("/create-order", response_model=ApiResponse[PaymentOrderResponse])
@limiter.limit(settings.RATE_LIMIT_CREATE_ORDER)
async def create_payment_order(
    request: Request,
    req: PaymentOrderRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    require_gateway()
    if not payment_service.simulation_mode and settings.ENVIRONMENT.lower() not in ("development", "test") and not settings.RAZORPAY_WEBHOOK_SECRET:
        raise HTTPException(status_code=503, detail="Online payment reconciliation is not configured")
    order = await db.get(Order, req.order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Order does not belong to you")

    await db.execute(update(Order).where(Order.id == order.id).values(id=Order.id))
    await db.refresh(order)
    if order.payment_mode != ONLINE_PAYMENT_MODE:
        raise HTTPException(status_code=400, detail="This order uses a different payment method")
    if order.status != OrderStatus.PENDING or order.payment_id:
        raise HTTPException(status_code=409, detail="This order is not awaiting online payment")
    amount = paise(order.grand_total)
    if amount <= 0:
        raise HTTPException(status_code=400, detail="Order total is invalid")

    if not order.payment_order_id:
        started = order.gateway_create_started_at
        first_request = started is None
        if first_request:
            started = datetime.now(timezone.utc)
            order.gateway_create_started_at = started
            await db.commit()
        if started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        try:
            if first_request or payment_service.simulation_mode:
                gateway_order = await payment_service.create_payment_order(order.id, amount, receipt=order.id)
            else:
                gateway_order = await payment_service.recover_gateway_order(order.id, amount, started)
            if not gateway_order:
                raise HTTPException(status_code=503, detail="Payment setup is being reconciled. Retry this same order shortly.")
            await db.execute(update(Order).where(Order.id == order.id, Order.payment_order_id.is_(None))
                             .values(payment_order_id=gateway_order["id"]))
            await db.refresh(order)
            if order.status != OrderStatus.PENDING:
                await db.commit()
                raise HTTPException(status_code=409, detail="This order is no longer awaiting payment")
        except HTTPException:
            raise
        except Exception:
            logger.exception("Gateway order creation failed for %s", order.id)
            raise HTTPException(status_code=502, detail="Unable to start payment. Retry the same order.") from None
    elif order.payment_order_id.startswith("sim_order_") != payment_service.simulation_mode:
        raise HTTPException(status_code=409, detail="This order was created with a different payment environment")
    payload = PaymentOrderResponse(
        id=order.payment_order_id, entity="order", amount=amount, amount_paid=0, amount_due=amount,
        currency="INR", receipt=order.id, status="created", created_at=int(order.created_at.timestamp()),
        key_id=settings.RAZORPAY_KEY_ID or "",
    )
    await db.commit()
    return ApiResponse(data=payload, message="Payment order ready")


@router.post("/verify", response_model=ApiResponse[PaymentVerificationResponse])
async def verify_payment(
    req: PaymentVerificationRequest, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    require_gateway()
    order = await db.scalar(select(Order).where(Order.payment_order_id == req.razorpay_order_id))
    if not order:
        raise HTTPException(status_code=404, detail="Order not found for this payment")
    if order.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Order does not belong to you")
    if not await payment_service.verify_payment(req.razorpay_order_id, req.razorpay_payment_id, req.razorpay_signature):
        raise HTTPException(status_code=400, detail="Invalid payment signature")

    if payment_service.simulation_mode:
        if req.razorpay_signature != "sim_verified_signature" or not req.razorpay_payment_id.startswith("pay_sim_"):
            raise HTTPException(status_code=400, detail="Invalid simulated payment")
        payment = {"id": req.razorpay_payment_id, "order_id": req.razorpay_order_id, "amount": paise(order.grand_total),
                   "currency": "INR", "status": "captured"}
    else:
        try:
            payment = await payment_service.get_payment_details(req.razorpay_payment_id)
        except Exception:
            raise HTTPException(status_code=502, detail="Payment confirmation is temporarily unavailable") from None
        if payment.get("id") != req.razorpay_payment_id:
            raise HTTPException(status_code=400, detail="Payment ID does not match")
    confirmed = await record_capture(db, order, payment)
    await db.commit()
    if not confirmed:
        raise HTTPException(status_code=409, detail="Payment was received for a closed order. Contact support for a refund.")
    return ApiResponse(data=PaymentVerificationResponse(verified=True, payment_id=req.razorpay_payment_id, order_id=order.id))


@router.post("/webhook")
async def razorpay_webhook(
    request: Request, db: AsyncSession = Depends(get_db),
    x_razorpay_signature: str = Header("", max_length=128), x_razorpay_event_id: str = Header("", max_length=128),
):
    if not settings.RAZORPAY_WEBHOOK_SECRET:
        raise HTTPException(status_code=503, detail="Webhook is not configured")
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > 256 * 1024:
            raise HTTPException(status_code=413, detail="Webhook request is too large")
    expected = hmac.new(settings.RAZORPAY_WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected.encode(), x_razorpay_signature.encode()):
        raise HTTPException(status_code=400, detail="Invalid webhook signature")
    if not x_razorpay_event_id:
        raise HTTPException(status_code=400, detail="Missing webhook event ID")

    try:
        event = json.loads(body)
        event_type = event["event"]
        if event_type in DISPUTE_EVENTS:
            kind = "chargeback"
            entity_type = "dispute"
        elif event_type in ("refund.created", "refund.processed", "refund.failed"):
            kind = "refund"
            entity_type = "refund"
        elif event_type in ("payment.captured", "order.paid"):
            kind = "capture"
            entity_type = "payment"
        else:
            return {"received": True}
        entity = event["payload"][entity_type]["entity"]
        reference = entity.get("order_id") if kind == "capture" else entity.get("id")
        payment_id = entity.get("id") if kind == "capture" else entity.get("payment_id")
        amount = entity.get("amount")
        if (
            not all(isinstance(value, str) and 0 < len(value) <= 100 for value in (reference, payment_id))
            or type(amount) is not int or not 0 < amount <= 2**63 - 1
        ):
            raise ValueError
    except (AttributeError, KeyError, TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Invalid webhook payload") from None

    insert = postgres_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    claimed = await db.execute(insert(PaymentEvent).values(id=x_razorpay_event_id).on_conflict_do_nothing())
    if claimed.rowcount != 1:
        return {"received": True}

    match = Order.payment_order_id == reference if kind == "capture" else Order.payment_id == payment_id
    matching_orders = list(await db.scalars(select(Order).where(match).limit(2)))
    order = matching_orders[0] if len(matching_orders) == 1 else None
    if order:
        await db.execute(update(Order).where(Order.id == order.id).values(id=Order.id))
        await db.refresh(order)
    resolved = False
    if order and kind != "chargeback":
        try:
            async with db.begin_nested():
                if kind == "capture":
                    await record_capture(db, order, entity)
                else:
                    await sync_provider_refund(db, order, entity)
            resolved = True
        except HTTPException:
            await db.refresh(order)
    if not resolved:
        if order:
            await lock_order_payees(db, order)
        db.add(PaymentException(
            event_id=x_razorpay_event_id, kind=kind, order_id=order.id if order else None,
            payment_id=payment_id, reference=reference, amount=amount, created_at=datetime.now(timezone.utc),
        ))
        logger.warning("Razorpay %s event %s queued for reconciliation", kind, x_razorpay_event_id)
    await db.commit()
    return {"received": True}


@router.post("/refund", response_model=ApiResponse[RefundResponse])
async def refund_payment(
    req: RefundRequest, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
    idempotency_key: str | None = Header(None, max_length=128),
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Admin role required")
    order = await db.scalar(select(Order).where(Order.payment_id == req.payment_id))
    if not order:
        raise HTTPException(status_code=404, detail="Order not found for this payment")
    refund = await refund_order(db, order, req.amount, idempotency_key, current_user.id, "Requested by operations")
    return ApiResponse(data=RefundResponse(
        refund_id=refund.provider_id or refund.id, payment_id=refund.payment_id, amount=refund.amount, status=refund.status,
    ), message="Refund request recorded")


@router.get("/status/{payment_id}", response_model=ApiResponse)
async def get_payment_status(
    payment_id: str, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    order = await db.scalar(select(Order).where(Order.payment_id == payment_id))
    if not order:
        raise HTTPException(status_code=404, detail="Order not found for this payment")
    if order.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Order does not belong to you")
    require_gateway()
    if payment_service.simulation_mode:
        return ApiResponse(data={"id": payment_id, "amount": paise(order.grand_total), "status": "captured", "currency": "INR"})
    try:
        return ApiResponse(data=await payment_service.get_payment_details(payment_id))
    except Exception:
        raise HTTPException(status_code=502, detail="Unable to fetch payment status") from None

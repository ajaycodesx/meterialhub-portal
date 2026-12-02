import logging
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.audit_log import AuditAction
from app.models.order import Order, OrderStatus
from app.models.payment import PaymentException, PaymentRefund
from app.models.platform import Dispute
from app.services.audit_service import audit_service
from app.services.order_cancellation import cancel_order
from app.services.order_maintenance import ONLINE_PAYMENT_MODE
from app.services.payment_service import payment_service
from app.services.money import paise
from app.services.buyer_notifications import record_order_update
from app.services.settlement_ledger import lock_order_payees, record_online_capture, record_processed_refund
from starlette.concurrency import run_in_threadpool

logger = logging.getLogger(__name__)


def require_gateway() -> None:
    if payment_service.simulation_mode and settings.ENVIRONMENT.lower() not in ("development", "test"):
        raise HTTPException(status_code=503, detail="Payment gateway is not configured")


async def record_capture(db: AsyncSession, order: Order, payment: dict) -> bool:
    payment_id = payment.get("id")
    if (
        not isinstance(payment_id, str) or not payment_id or len(payment_id) > 100
        or payment.get("order_id") != order.payment_order_id or payment.get("amount") != paise(order.grand_total)
        or payment.get("currency") != "INR" or payment.get("status") != "captured"
        or order.payment_mode != ONLINE_PAYMENT_MODE
    ):
        raise HTTPException(status_code=400, detail="Captured payment does not match the order")
    if order.payment_id == payment_id:
        return order.status not in (OrderStatus.CANCELLED, OrderStatus.REFUNDED)
    used = await db.scalar(select(Order.id).where(Order.payment_id == payment_id).limit(1))
    if used:
        raise HTTPException(status_code=400, detail="Payment has already been used for an order")

    recorded = await db.execute(update(Order).where(
        Order.id == order.id, Order.payment_id.is_(None), Order.status == OrderStatus.PENDING,
    ).values(status=OrderStatus.CONFIRMED, payment_id=payment_id, paid_at=datetime.now(timezone.utc)))
    confirmed = recorded.rowcount == 1
    if not confirmed:
        await db.refresh(order)
        if order.payment_id == payment_id:
            return order.status not in (OrderStatus.CANCELLED, OrderStatus.REFUNDED)
        late = await db.execute(update(Order).where(
            Order.id == order.id, Order.payment_id.is_(None), Order.status == OrderStatus.CANCELLED,
        ).values(payment_id=payment_id, paid_at=datetime.now(timezone.utc)))
        if late.rowcount != 1:
            await db.refresh(order)
            if order.payment_id == payment_id:
                return order.status not in (OrderStatus.CANCELLED, OrderStatus.REFUNDED)
            raise HTTPException(status_code=409, detail="Captured payment requires reconciliation")
        # An expired reservation stays cancelled. The recorded payment can be refunded from Admin Finance.
        logger.warning("Captured payment for cancelled order %s requires a refund", order.id)

    await record_online_capture(db, order, payment_id, payment["amount"])
    if confirmed:
        record_order_update(db, order, 'confirmed')
    await audit_service.log_action(
        db, AuditAction.PAYMENT_VERIFIED, order.user_id, target_type="order", target_id=order.id,
        changes={"paymentId": payment_id, "confirmed": confirmed, "amountPaise": payment["amount"]}, commit=False,
    )
    return confirmed


async def update_refund(db: AsyncSession, order: Order, refund: PaymentRefund, payload: dict) -> None:
    provider_id = payload.get("id")
    status = payload.get("status")
    if (
        not isinstance(provider_id, str) or not provider_id or len(provider_id) > 100
        or payload.get("amount") != refund.amount or payload.get("currency") != "INR"
        or payload.get("payment_id") != refund.payment_id or status not in ("pending", "processed", "failed")
        or (refund.provider_id and refund.provider_id != provider_id)
    ):
        raise HTTPException(status_code=502, detail="Refund response requires reconciliation")
    # A delayed pending event cannot overwrite a final result.
    if refund.status in ("processed", "failed"):
        return
    await lock_order_payees(db, order)
    refund.provider_id = provider_id
    refund.status = status
    await db.flush()
    if status != "processed":
        return
    await record_processed_refund(db, order, refund)
    refunded = await db.scalar(select(func.sum(PaymentRefund.amount)).where(
        PaymentRefund.order_id == order.id, PaymentRefund.status == "processed",
    ))
    if refunded == paise(order.grand_total):
        if order.status != OrderStatus.OUT_FOR_DELIVERY:
            await cancel_order(db, order, "fully_refunded", paid=True)
            order.status = OrderStatus.REFUNDED


async def sync_provider_refund(db: AsyncSession, order: Order, payload: dict) -> PaymentRefund:
    provider_id = payload.get("id")
    amount = payload.get("amount")
    if (
        not isinstance(provider_id, str) or not provider_id or len(provider_id) > 100
        or type(amount) is not int or not 0 < amount <= paise(order.grand_total)
        or payload.get("payment_id") != order.payment_id or payload.get("currency") != "INR"
        or payload.get("status") not in ("pending", "processed", "failed")
    ):
        raise HTTPException(status_code=409, detail="Provider refund does not match the order")

    refund = await db.scalar(select(PaymentRefund).where(PaymentRefund.provider_id == provider_id))
    if not refund and isinstance(payload.get("receipt"), str):
        refund = await db.get(PaymentRefund, payload["receipt"])
    if refund and refund.order_id != order.id:
        raise HTTPException(status_code=409, detail="Refund belongs to a different order")
    if not refund:
        refund = PaymentRefund(
            id=str(uuid.uuid4()), order_id=order.id, request_key=f"provider:{provider_id}",
            payment_id=order.payment_id, amount=amount, status="submitting", created_at=datetime.now(timezone.utc),
        )
        db.add(refund)
        await audit_service.log_action(
            db, AuditAction.PAYMENT_REFUNDED, "razorpay", target_type="order", target_id=order.id,
            changes={"providerId": provider_id, "amountPaise": amount, "source": "provider"}, commit=False,
        )
    await update_refund(db, order, refund, payload)
    refund.checked_at = datetime.now(timezone.utc)
    return refund


async def refund_order(
    db: AsyncSession, order: Order, amount: int | None, request_key: str | None, actor_id: str, reason: str,
    *, dispute_id: str | None = None,
) -> PaymentRefund:
    require_gateway()
    if not order.payment_id or order.payment_mode != ONLINE_PAYMENT_MODE:
        raise HTTPException(status_code=400, detail="Order has no captured payment to refund")

    # Serializes balance checks across both admin refund endpoints, including SQLite.
    await db.execute(update(Order).where(Order.id == order.id).values(id=Order.id))
    await db.refresh(order)
    key = request_key or uuid.uuid4().hex
    refund = await db.scalar(select(PaymentRefund).where(PaymentRefund.order_id == order.id, PaymentRefund.request_key == key))
    if refund:
        if (amount is not None and amount != refund.amount) or dispute_id != refund.dispute_id:
            raise HTTPException(status_code=409, detail="Refund key was already used with different details")
        if refund.status != "submitting":
            return refund
        blocked = await db.scalar(select(PaymentException.event_id).where(
            PaymentException.payment_id == order.payment_id, PaymentException.resolved_at.is_(None),
        ).limit(1))
        if blocked or order.status == OrderStatus.OUT_FOR_DELIVERY:
            raise HTTPException(status_code=409, detail="Resolve the payment or delivery exception before retrying")
    else:
        if order.status == OrderStatus.OUT_FOR_DELIVERY:
            raise HTTPException(status_code=409, detail="Resolve the active delivery before issuing a refund")
        blocked = await db.scalar(select(PaymentException.event_id).where(
            PaymentException.payment_id == order.payment_id, PaymentException.resolved_at.is_(None),
        ).limit(1))
        if blocked:
            raise HTTPException(status_code=409, detail="Resolve the payment exception before issuing another refund")
        if not payment_service.simulation_mode:
            try:
                await read_provider_refunds(db, order)
            except Exception:
                logger.exception("Refund balance check failed for %s", order.id)
                raise HTTPException(status_code=502, detail="Cannot verify previous refunds with Razorpay") from None
            # Preserve newly reconciled external refunds even when this request exceeds the new balance.
            await db.commit()
            await db.execute(update(Order).where(Order.id == order.id).values(id=Order.id))
            await db.refresh(order)
            raced = await db.scalar(select(PaymentRefund).where(
                PaymentRefund.order_id == order.id, PaymentRefund.request_key == key,
            ))
            if raced:
                if (amount is not None and amount != raced.amount) or dispute_id != raced.dispute_id:
                    raise HTTPException(status_code=409, detail="Refund key was already used with different details")
                return raced
            blocked = await db.scalar(select(PaymentException.event_id).where(
                PaymentException.payment_id == order.payment_id, PaymentException.resolved_at.is_(None),
            ).limit(1))
            if blocked or order.status == OrderStatus.OUT_FOR_DELIVERY:
                raise HTTPException(status_code=409, detail="Resolve the payment or delivery exception first")
        reserved = await db.scalar(select(func.coalesce(func.sum(PaymentRefund.amount), 0)).where(
            PaymentRefund.order_id == order.id, PaymentRefund.status != "failed",
        ))
        remaining = 0 if order.status == OrderStatus.REFUNDED else paise(order.grand_total) - reserved
        refund_amount = remaining if amount is None else amount
        if not 0 < refund_amount <= remaining:
            raise HTTPException(status_code=400, detail=f"Remaining refundable amount is {remaining} paise")
        if dispute_id:
            dispute = await db.get(Dispute, dispute_id, populate_existing=True)
            if not dispute or dispute.order_id != order.id or dispute.status not in ("open", "under_investigation"):
                raise HTTPException(status_code=409, detail="This dispute is not open for a refund")
            linked = await db.scalar(select(PaymentRefund.id).where(
                PaymentRefund.dispute_id == dispute_id, PaymentRefund.status != "failed",
            ).limit(1))
            if linked:
                raise HTTPException(status_code=409, detail="This dispute already has a refund")
        await lock_order_payees(db, order)
        refund = PaymentRefund(id=str(uuid.uuid4()), order_id=order.id, request_key=key, payment_id=order.payment_id,
                               amount=refund_amount, dispute_id=dispute_id, status="submitting",
                               created_at=datetime.now(timezone.utc))
        db.add(refund)
        await audit_service.log_action(db, AuditAction.PAYMENT_REFUNDED, actor_id, target_type="order", target_id=order.id,
                                       changes={"amountPaise": refund_amount, "reason": reason, "disputeId": dispute_id},
                                       status="submitted", commit=False)
    await db.commit()

    try:
        payload = await payment_service.refund_payment(refund.payment_id, refund.amount, idempotency_key=refund.id)
    except Exception:
        logger.exception("Refund %s awaits gateway reconciliation", refund.id)
        return refund
    if payment_service.simulation_mode:
        payload["payment_id"] = refund.payment_id
    await db.execute(update(Order).where(Order.id == order.id).values(id=Order.id))
    await db.refresh(refund)
    await db.refresh(order)
    await update_refund(db, order, refund, payload)
    await db.commit()
    return refund


async def read_provider_refunds(db: AsyncSession, order: Order) -> None:
    for offset in range(0, 500, 100):
        response = await run_in_threadpool(
            payment_service.client.payment.fetch_multiple_refund, order.payment_id,
            data={"count": 100, "skip": offset}, timeout=8,
        )
        items = response["items"]
        if not isinstance(items, list):
            raise ValueError("Invalid provider refund list")
        for item in items:
            await sync_provider_refund(db, order, item)
        if len(items) < 100:
            return
    raise ValueError("Provider refund list exceeds the reconciliation limit")


async def reconcile_gateway(db: AsyncSession) -> None:
    if payment_service.simulation_mode:
        return
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(minutes=5)
    orders = list(await db.scalars(select(Order).where(
        Order.payment_order_id.is_not(None), Order.payment_id.is_(None),
        Order.status.in_((OrderStatus.PENDING, OrderStatus.CANCELLED)),
        Order.created_at > now - timedelta(days=7),
        or_(Order.payment_checked_at.is_(None), Order.payment_checked_at < cutoff),
    ).order_by(Order.payment_checked_at.asc().nulls_first(), Order.created_at).limit(10)))
    for order in orders:
        claimed = await db.execute(update(Order).where(
            Order.id == order.id, Order.payment_id.is_(None),
            or_(Order.payment_checked_at.is_(None), Order.payment_checked_at < cutoff),
        ).values(payment_checked_at=now))
        await db.commit()
        if claimed.rowcount != 1:
            continue
        try:
            collection = await run_in_threadpool(payment_service.client.order.payments, order.payment_order_id, timeout=8)
            capture = next((item for item in collection.get("items", []) if item.get("status") == "captured"), None)
            if capture:
                await record_capture(db, order, capture)
                await db.commit()
        except Exception:
            logger.exception("Could not reconcile payment for order %s", order.id)
            return

    refunds = list(await db.scalars(select(PaymentRefund).where(
        PaymentRefund.status == "pending", PaymentRefund.provider_id.is_not(None),
        or_(PaymentRefund.checked_at.is_(None), PaymentRefund.checked_at < cutoff),
    ).order_by(PaymentRefund.checked_at.asc().nulls_first(), PaymentRefund.id).limit(10)))
    for refund in refunds:
        claimed = await db.execute(update(PaymentRefund).where(
            PaymentRefund.id == refund.id, PaymentRefund.status == "pending",
            or_(PaymentRefund.checked_at.is_(None), PaymentRefund.checked_at < cutoff),
        ).values(checked_at=now))
        await db.commit()
        if claimed.rowcount != 1:
            continue
        try:
            payload = await run_in_threadpool(payment_service.client.payment.fetch_refund_id, refund.payment_id, refund.provider_id, timeout=8)
            await db.execute(update(Order).where(Order.id == refund.order_id).values(id=Order.id))
            await db.refresh(refund)
            order = await db.get(Order, refund.order_id)
            await db.refresh(order)
            await update_refund(db, order, refund, payload)
            await db.commit()
        except Exception:
            logger.exception("Could not reconcile refund %s", refund.id)
            return

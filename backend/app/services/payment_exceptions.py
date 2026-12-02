import logging
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.models.audit_log import AuditAction
from app.models.order import Order
from app.models.payment import PaymentException, PaymentRefund
from app.services.audit_service import audit_service
from app.services.order_maintenance import ONLINE_PAYMENT_MODE
from app.services.payment_reconciliation import paise, read_provider_refunds, record_capture, sync_provider_refund
from app.services.payment_service import payment_service

logger = logging.getLogger(__name__)


async def get_payment_exceptions(db: AsyncSession, kind: str, page: int, limit: int) -> dict:
    if kind == "setup":
        query = select(Order).where(
            Order.gateway_create_started_at < datetime.now(timezone.utc) - timedelta(seconds=30),
            Order.payment_order_id.is_(None),
        )
        timestamp = Order.gateway_create_started_at
    elif kind == "refund":
        query = select(PaymentRefund).where(PaymentRefund.status.in_(("pending", "submitting")))
        timestamp = PaymentRefund.checked_at
    else:
        query = select(PaymentException).where(PaymentException.resolved_at.is_(None))
        timestamp = PaymentException.created_at

    count = await db.scalar(select(func.count()).select_from(query.subquery()))
    rows = await db.scalars(query.order_by(timestamp.asc().nulls_first()).offset((page - 1) * limit).limit(limit))
    items = []
    for row in rows:
        if isinstance(row, Order):
            items.append({
                "id": row.id, "kind": kind, "orderId": row.id, "reference": row.id,
                "amountPaise": paise(row.grand_total), "status": "unknown", "openedAt": row.gateway_create_started_at,
                "checkedAt": row.payment_checked_at,
            })
        elif isinstance(row, PaymentRefund):
            items.append({
                "id": row.id, "kind": kind, "orderId": row.order_id, "reference": row.provider_id or row.id,
                "paymentId": row.payment_id, "amountPaise": row.amount, "status": row.status,
                "openedAt": row.created_at, "checkedAt": row.checked_at,
            })
        else:
            items.append({
                "id": row.event_id, "kind": kind, "orderId": row.order_id, "reference": row.reference,
                "paymentId": row.payment_id, "amountPaise": row.amount, "status": row.kind,
                "openedAt": row.created_at, "checkedAt": row.checked_at,
            })
    return {"items": items, "totalCount": count, "gatewayConfigured": not payment_service.simulation_mode}


async def retry_payment_exception(db: AsyncSession, kind: str, identifier: str, actor_id: str) -> str:
    if payment_service.simulation_mode:
        raise HTTPException(status_code=503, detail="Razorpay must be configured to check the provider")
    model = {"setup": Order, "refund": PaymentRefund, "event": PaymentException}[kind]
    record = await db.get(model, identifier)
    if record is None or (kind == "setup" and not record.gateway_create_started_at):
        raise HTTPException(status_code=404, detail="Payment exception not found")
    if (kind == "refund" and record.status not in ("pending", "submitting")) or (kind == "event" and record.resolved_at):
        return "resolved"
    now = datetime.now(timezone.utc)
    if kind == "setup":
        record.payment_checked_at = now
    else:
        record.checked_at = now
    await db.commit()

    try:
        if kind == "setup":
            resolved = await recover_setup(db, record)
        elif kind == "refund":
            order = await lock_order(db, record.order_id)
            await read_provider_refunds(db, order)
            await db.refresh(record)
            resolved = record.status in ("processed", "failed")
        else:
            resolved = await recheck_event(db, record, now)
        result = "resolved" if resolved else "pending"
    except Exception:
        logger.exception("Could not check %s payment exception %s", kind, identifier)
        await db.rollback()
        result = "check_failed"

    await audit_service.log_action(
        db, AuditAction.ADMIN_ACTION, actor_id, target_type="payment_exception", target_id=identifier,
        changes={"kind": kind, "result": result}, status=result, commit=False,
    )
    await db.commit()
    return result


async def lock_order(db: AsyncSession, order_id: str) -> Order:
    await db.execute(update(Order).where(Order.id == order_id).values(id=Order.id))
    return await db.get(Order, order_id, populate_existing=True)


async def recover_setup(db: AsyncSession, order: Order) -> bool:
    if order.payment_order_id:
        return True
    started = order.gateway_create_started_at
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    gateway = await payment_service.recover_gateway_order(order.id, paise(order.grand_total), started)
    if not gateway:
        return False
    await db.execute(update(Order).where(
        Order.id == order.id, Order.payment_order_id.is_(None),
    ).values(payment_order_id=gateway["id"]))
    return True


async def recheck_event(db: AsyncSession, event: PaymentException, now: datetime) -> bool:
    if event.kind == "capture":
        payment = await payment_service.get_payment_details(event.payment_id)
        if payment.get("id") != event.payment_id or payment.get("order_id") != event.reference:
            return False
        order_id = await db.scalar(select(Order.id).where(Order.payment_order_id == event.reference))
        if order_id is None:
            gateway = await run_in_threadpool(payment_service.client.order.fetch, event.reference, timeout=8)
            if gateway.get("id") != event.reference:
                return False
            order_id = gateway.get("receipt")
            order = await lock_order(db, order_id) if isinstance(order_id, str) else None
            if (
                not order or order.payment_mode != ONLINE_PAYMENT_MODE or not order.gateway_create_started_at
                or order.payment_order_id not in (None, event.reference)
                or gateway.get("amount") != paise(order.grand_total) or gateway.get("currency") != "INR"
            ):
                return False
            order.payment_order_id = event.reference
            await db.flush()
        else:
            order = await lock_order(db, order_id)
        await record_capture(db, order, payment)
    else:
        order_id = await db.scalar(select(Order.id).where(Order.payment_id == event.payment_id))
        if order_id is None:
            return False
        order = await lock_order(db, order_id)
        if event.kind == "refund":
            refund = await run_in_threadpool(
                payment_service.client.payment.fetch_refund_id, event.payment_id, event.reference, timeout=8,
            )
            if refund.get("id") != event.reference:
                return False
            await sync_provider_refund(db, order, refund)
        else:
            dispute = await run_in_threadpool(payment_service.client.dispute.fetch, event.reference, timeout=8)
            if (
                dispute.get("id") != event.reference or dispute.get("payment_id") != event.payment_id
                or dispute.get("status") != "won" or dispute.get("amount_deducted") != 0
            ):
                return False

    await db.execute(update(PaymentException).where(
        PaymentException.kind == event.kind, PaymentException.reference == event.reference,
        PaymentException.payment_id == event.payment_id, PaymentException.resolved_at.is_(None),
    ).values(order_id=order.id, resolved_at=now, checked_at=now))
    return True

import uuid
from datetime import date, datetime, time, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import case, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditAction
from app.models.cash import CashMovement
from app.models.delivery import DeliveryTrip, TripStatus
from app.models.order import Order, OrderStatus
from app.models.user import User
from app.services.audit_service import audit_service
from app.services.payment_reconciliation import paise
from app.services.settlement_ledger import record_cash

COD_PAYMENT_MODE = "Cash on Unloading"


async def cash_totals_for_orders(db: AsyncSession, order_ids: list[str]) -> dict[str, dict[str, int]]:
    rows = await db.execute(select(CashMovement.order_id, CashMovement.kind, func.sum(CashMovement.amount_paise)).where(
        CashMovement.order_id.in_(order_ids),
    ).group_by(CashMovement.order_id, CashMovement.kind))
    totals = {}
    for order_id, kind, amount in rows:
        totals.setdefault(order_id, {})[kind] = amount
    return totals


async def cash_totals(db: AsyncSession, order_id: str) -> dict[str, int]:
    return (await cash_totals_for_orders(db, [order_id])).get(order_id, {})


async def cash_reconciliation_by_day(db: AsyncSession, day: date, page: int, limit: int) -> dict:
    india_time = timezone(timedelta(hours=5, minutes=30))
    start = datetime.combine(day, time.min, india_time).astimezone(timezone.utc)
    end = start + timedelta(days=1)
    is_collection = CashMovement.kind == "collection"
    during_day = CashMovement.created_at >= start
    net_amount = case((is_collection, CashMovement.amount_paise), else_=-CashMovement.amount_paise)

    results = select(
        CashMovement.driver_id.label("driver_id"),
        func.sum(case(
            (CashMovement.created_at < start, net_amount),
            else_=0,
        )).label("opening"),
        func.sum(case((is_collection & during_day, CashMovement.amount_paise), else_=0)).label("collected"),
        func.sum(case((~is_collection & during_day, CashMovement.amount_paise), else_=0)).label("remitted"),
    ).where(CashMovement.created_at < end).group_by(CashMovement.driver_id).subquery()
    query = select(results, User.name).join(User, User.id == results.c.driver_id).where(
        (results.c.opening != 0) | (results.c.collected != 0) | (results.c.remitted != 0),
    )
    count = await db.scalar(select(func.count()).select_from(query.subquery()))
    rows = await db.execute(query.order_by(User.name, results.c.driver_id).offset((page - 1) * limit).limit(limit))
    return {
        "day": day.isoformat(), "totalCount": count,
        "drivers": [{
            "driverId": row.driver_id, "name": row.name, "openingPaise": row.opening,
            "collectedPaise": row.collected, "remittedPaise": row.remitted,
            "closingPaise": row.opening + row.collected - row.remitted,
        } for row in rows],
    }


def cash_summary(order: Order, totals: dict[str, int]) -> dict[str, int | str]:
    due = paise(order.grand_total)
    collected = totals.get("collection", 0)
    remitted = totals.get("remittance", 0)
    if order.status == OrderStatus.CANCELLED:
        status = "cancelled"
    elif collected == due and remitted == due:
        status = "reconciled"
    elif collected == due:
        status = "awaiting_remittance"
    elif collected > 0:
        status = "partially_collected"
    else:
        status = "awaiting_collection"
    return {
        "status": status,
        "duePaise": due,
        "collectedPaise": collected,
        "remittedPaise": remitted,
        "uncollectedPaise": 0 if status == "cancelled" else due - collected,
        "heldByDriverPaise": collected - remitted,
    }


async def record_cash_movement(
    db: AsyncSession, order_id: str, actor_id: str, kind: str, amount: int, request_key: str,
    *, trip_id: str | None = None, reference: str | None = None,
) -> dict:
    # Lock the order for every balance read and write, on both PostgreSQL and SQLite.
    locked = await db.execute(update(Order).where(Order.id == order_id).values(id=Order.id))
    if locked.rowcount != 1:
        raise HTTPException(status_code=404, detail="Order not found")
    order = await db.get(Order, order_id, populate_existing=True)
    trip = await db.scalar(select(DeliveryTrip).where(DeliveryTrip.order_id == order_id))
    if not trip or not trip.driver_id or (kind == "collection" and (trip.id != trip_id or trip.driver_id != actor_id)):
        raise HTTPException(status_code=404, detail="Trip not found")
    if order.payment_mode != COD_PAYMENT_MODE:
        raise HTTPException(status_code=409, detail="This order is not payable in cash")

    existing = await db.scalar(select(CashMovement).where(
        CashMovement.order_id == order_id, CashMovement.kind == kind, CashMovement.request_key == request_key,
    ))
    summary = cash_summary(order, await cash_totals(db, order_id))
    if existing:
        if existing.amount_paise != amount or existing.reference != reference or existing.actor_id != actor_id:
            raise HTTPException(status_code=409, detail="This request key has already been used for another cash operation")
        result = {"movementId": existing.id, **summary}
        await db.rollback()
        return result

    if kind == "collection":
        if order.status != OrderStatus.OUT_FOR_DELIVERY or trip.status != TripStatus.ARRIVED_AT_SITE:
            raise HTTPException(status_code=409, detail="Record cash while the driver is at the delivery site")
        limit = summary["uncollectedPaise"]
    else:
        if order.status not in (OrderStatus.OUT_FOR_DELIVERY, OrderStatus.DELIVERED):
            raise HTTPException(status_code=409, detail="This order cannot receive a remittance")
        limit = summary["heldByDriverPaise"]
    if amount > limit:
        raise HTTPException(status_code=409, detail=f"The remaining amount is {limit} paise")

    movement = CashMovement(
        id=uuid.uuid4().hex, order_id=order_id, driver_id=trip.driver_id, actor_id=actor_id,
        kind=kind, amount_paise=amount, request_key=request_key, reference=reference,
    )
    db.add(movement)
    await audit_service.log_action(
        db, AuditAction.ADMIN_ACTION if kind == "remittance" else AuditAction.ORDER_UPDATED, actor_id,
        actor_role="admin" if kind == "remittance" else "driver", target_type="order", target_id=order_id,
        changes={"cashMovementId": movement.id, "kind": kind, "amountPaise": amount, "reference": reference}, commit=False,
    )
    await db.flush()
    await record_cash(db, order, movement)
    result = {"movementId": movement.id, **cash_summary(order, await cash_totals(db, order_id))}
    await db.commit()
    return result

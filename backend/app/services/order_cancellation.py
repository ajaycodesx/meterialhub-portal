from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import HTTPException

from app.models.delivery import DeliveryTrip, TripStatus
from app.models.dispatch import DispatchOffer
from app.models.order import Order, OrderItem, OrderStatus
from app.models.product import Product
from app.services.inventory_integrity import MAX_STOCK
from app.services.buyer_notifications import record_order_update
from app.services import stock_history


async def cancel_order(
    db: AsyncSession, order: Order, reason: str, *, paid: bool = False,
) -> bool:
    """Claim a cancellable order, then release inventory and dispatch in the caller's transaction."""
    paid_condition = Order.payment_id.is_not(None) if paid else Order.payment_id.is_(None)
    changed = await db.execute(update(Order).where(
        Order.id == order.id,
        Order.status.in_((OrderStatus.PENDING, OrderStatus.CONFIRMED, OrderStatus.PACKING)),
        paid_condition,
    ).values(status=OrderStatus.CANCELLED))
    if changed.rowcount != 1:
        return False

    items = await db.scalars(select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.product_id))
    for item in items:
        if isinstance(item.quantity, bool) or not isinstance(item.quantity, int) or not 1 <= item.quantity <= 10000:
            raise HTTPException(status_code=409, detail='The order has an invalid reserved quantity. Contact operations to reconcile inventory.')
        released = await db.execute(update(Product).where(
            Product.id == item.product_id, Product.stock_qty.is_not(None),
            Product.stock_qty >= 0, Product.stock_qty <= MAX_STOCK - item.quantity,
        ).values(stock_qty=Product.stock_qty + item.quantity).returning(Product.stock_qty, Product.merchant_id, Product.unit))
        updated = released.first()
        if updated is None:
            raise HTTPException(status_code=409, detail='Stock cannot be safely released. Contact operations to reconcile inventory.')
        after_stock, merchant_id, unit = updated
        stock_history.record(db, product_id=item.product_id, merchant_id=merchant_id, unit=unit,
                             kind='released', before=after_stock - item.quantity, after=after_stock,
                             order_id=order.id, reason=reason)

    trips = select(DeliveryTrip.id).where(DeliveryTrip.order_id == order.id)
    await db.execute(update(DeliveryTrip).where(DeliveryTrip.order_id == order.id).values(
        status=TripStatus.CANCELLED, dispatch_status=reason,
    ))
    await db.execute(update(DispatchOffer).where(
        DispatchOffer.trip_id.in_(trips), DispatchOffer.status.in_(("offered", "accepted")),
    ).values(status="cancelled", responded_at=datetime.now(timezone.utc)))
    record_order_update(db, order, 'cancelled')
    return True

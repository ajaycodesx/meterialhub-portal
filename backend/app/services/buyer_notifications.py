from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.buyer_notification import BuyerNotification
from app.models.order import Order


EVENTS = {
    'confirmed': ('Order confirmed', 'Your order has been confirmed.'),
    'packing': ('Order ready for pickup', 'The store has prepared your materials.'),
    'in_transit': ('Delivery on the way', 'Your materials are on their way.'),
    'arrived': ('Driver has arrived', 'Your driver has reached the delivery site.'),
    'delivered': ('Order delivered', 'Your delivery has been confirmed.'),
    'cancelled': ('Order cancelled', 'Your order has been cancelled.'),
}


def record_order_update(db: AsyncSession, order: Order, event_type: str) -> None:
    """Add an update to the caller's order transaction; never commit independently."""
    if event_type not in EVENTS:
        raise ValueError('Unknown buyer notification event')
    db.add(BuyerNotification(user_id=order.user_id, order_id=order.id, event_type=event_type))


async def list_updates(db: AsyncSession, user_id: str, limit: int = 50, offset: int = 0) -> dict:
    rows = (await db.scalars(
        select(BuyerNotification).where(BuyerNotification.user_id == user_id)
        .order_by(BuyerNotification.created_at.desc(), BuyerNotification.id.desc()).offset(offset).limit(limit + 1)
    )).all()
    unread = await db.scalar(select(func.count()).select_from(BuyerNotification).where(
        BuyerNotification.user_id == user_id, BuyerNotification.read_at.is_(None),
    ))
    return {
        'unreadCount': unread or 0,
        'hasMore': len(rows) > limit,
        'notifications': [
            {'id': row.id, 'orderId': row.order_id, 'type': row.event_type,
             'title': EVENTS.get(row.event_type, ('Order update', 'Your order has been updated.'))[0],
             'message': EVENTS.get(row.event_type, ('Order update', 'Your order has been updated.'))[1],
             'createdAt': row.created_at.isoformat() + ('Z' if row.created_at.tzinfo is None else ''),
             'read': row.read_at is not None}
            for row in rows[:limit]
        ],
    }


async def mark_read(db: AsyncSession, user_id: str, notification_id: str) -> bool:
    result = await db.execute(update(BuyerNotification).where(
        BuyerNotification.id == notification_id, BuyerNotification.user_id == user_id,
        BuyerNotification.read_at.is_(None),
    ).values(read_at=datetime.now(timezone.utc)))
    if result.rowcount:
        await db.commit()
        return True
    return bool(await db.scalar(select(BuyerNotification.id).where(
        BuyerNotification.id == notification_id, BuyerNotification.user_id == user_id,
    )))


async def mark_all_read(db: AsyncSession, user_id: str) -> int:
    result = await db.execute(update(BuyerNotification).where(
        BuyerNotification.user_id == user_id, BuyerNotification.read_at.is_(None),
    ).values(read_at=datetime.now(timezone.utc)))
    await db.commit()
    return result.rowcount or 0

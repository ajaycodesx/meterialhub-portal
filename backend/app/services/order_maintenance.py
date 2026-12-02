"""Background housekeeping for orders.

Online orders reserve stock the moment they are placed but stay PENDING until the
payment is verified. If the buyer never pays, the stock must not stay locked, so
unpaid orders are cancelled and restocked after a payment window.
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import List

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order import Order, OrderStatus
from app.services.order_cancellation import cancel_order

logger = logging.getLogger(__name__)

# How long a buyer has to complete an online payment before the order is released.
PAYMENT_WINDOW = timedelta(minutes=30)
ONLINE_PAYMENT_MODE = "Online Payment (Razorpay)"


async def expire_unpaid_orders(db: AsyncSession, now: datetime | None = None) -> List[str]:
    """Cancel online orders that were never paid and return their stock. Returns the cancelled order ids."""
    now = now or datetime.now(timezone.utc)
    cutoff = now - PAYMENT_WINDOW

    res = await db.execute(
        select(Order).where(
            Order.status == OrderStatus.PENDING,
            Order.payment_mode == ONLINE_PAYMENT_MODE,
            Order.payment_id.is_(None),
            Order.created_at < cutoff,
        ).limit(100)
    )
    expired_ids: List[str] = []

    for order in res.scalars().all():
        if await cancel_order(db, order, "payment_expired"):
            expired_ids.append(order.id)

    if expired_ids:
        await db.commit()
        logger.info("Cancelled %s unpaid online orders and released their stock: %s", len(expired_ids), expired_ids)
    return expired_ids

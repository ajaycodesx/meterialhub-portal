"""Protect available stock and the reservations that may later be released."""
from fastapi import HTTPException
from sqlalchemy import Integer, case, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order import Order, OrderItem, OrderStatus
from app.models.product import Product

MAX_STOCK = 2_147_483_647
RELEASABLE_ORDER_STATUSES = (OrderStatus.PENDING, OrderStatus.CONFIRMED, OrderStatus.PACKING)


async def ensure_available_stock_fits(db: AsyncSession, product_id: str, available: int) -> None:
    """Caller must lock the product row before calculating and applying the new stock."""
    invalid = or_(OrderItem.quantity.is_(None), OrderItem.quantity < 1, OrderItem.quantity > 10000,
                  OrderItem.quantity != cast(OrderItem.quantity, Integer))
    result = (await db.execute(select(func.coalesce(func.sum(OrderItem.quantity), 0),
                                      func.coalesce(func.sum(case((invalid, 1), else_=0)), 0)).join(
        Order, Order.id == OrderItem.order_id,
    ).where(OrderItem.product_id == product_id, Order.status.in_(RELEASABLE_ORDER_STATUSES)))).one()
    reserved, invalid_count = result
    if invalid_count:
        raise HTTPException(status_code=409, detail='An order has an invalid reserved quantity. Reconcile inventory before changing stock.')
    if available < 0 or available > MAX_STOCK - int(reserved):
        raise HTTPException(status_code=409, detail='Available stock plus releasable reservations exceeds the supported stock limit')


async def ensure_sku_identity_change_safe(db: AsyncSession, product: Product, data: dict) -> None:
    """Preserve the inventory meaning and fulfillment owner of historical order lines."""
    changes_unit = data.get('unit') not in (None, product.unit)
    changes_merchant = data.get('merchant_id') not in (None, product.merchant_id)
    if not (changes_unit or changes_merchant):
        return
    if await db.scalar(select(OrderItem.id).where(OrderItem.product_id == product.id).limit(1)):
        raise HTTPException(status_code=409, detail='This material has order history. Archive it and create a new SKU to change its unit or fulfillment merchant.')

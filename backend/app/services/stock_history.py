"""Transactional available-stock history; quantities before tracking are not backfilled."""
from datetime import timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.stock_movement import StockMovement
from app.models.merchant import HardwareMerchant


def record(db: AsyncSession, *, product_id: str, merchant_id: str | None, unit: str,
           kind: str, before: int | None, after: int | None, order_id: str | None = None,
           reason: str | None = None, actor_id: str | None = None, actor_role: str | None = None,
           return_receipt_id: str | None = None) -> StockMovement | None:
    if before == after and before is not None and kind not in ('initial', 'identity_changed'):
        return
    delta = after - before if before is not None and after is not None else None
    movement = StockMovement(product_id=product_id, merchant_id=merchant_id, unit=unit, kind=kind,
                         before_qty=before, after_qty=after, delta_qty=delta, order_id=order_id,
                         reason=reason, actor_id=actor_id, actor_role=actor_role, return_receipt_id=return_receipt_id)
    db.add(movement)
    return movement


async def list_movements(db: AsyncSession, product_id: str, merchant_id: str | None = None) -> dict:
    query = select(StockMovement).where(StockMovement.product_id == product_id)
    if merchant_id is not None:
        query = query.where(StockMovement.merchant_id == merchant_id)
    rows = (await db.scalars(query.order_by(StockMovement.created_at.desc(), StockMovement.id.desc()).limit(100))).all()
    merchant_ids = {row.merchant_id for row in rows if row.merchant_id}
    merchant_names = dict((await db.execute(select(HardwareMerchant.id, HardwareMerchant.name).where(
        HardwareMerchant.id.in_(merchant_ids),
    ))).all()) if merchant_ids else {}
    return {'productId': product_id, 'records': [{
        'id': row.id, 'kind': row.kind, 'unit': row.unit, 'beforeQty': row.before_qty,
        'afterQty': row.after_qty, 'deltaQty': row.delta_qty, 'reason': row.reason,
        'orderId': row.order_id, 'merchantId': row.merchant_id, 'merchantName': merchant_names.get(row.merchant_id), 'actorRole': row.actor_role,
        'createdAt': (row.created_at if row.created_at.tzinfo else row.created_at.replace(tzinfo=timezone.utc)).isoformat(),
    } for row in rows]}

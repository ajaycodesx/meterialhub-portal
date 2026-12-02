"""Record observed promotion changes without inventing prior offer history."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.deal import Deal
from app.models.promotion_history import PromotionHistory


def record(db: AsyncSession, deal: Deal, actor_id: str, observation: str) -> None:
    if deal.product_id is None or deal.deal_rate is None or deal.min_quantity is None:
        return  # Legacy unlinked promotions cannot establish a SKU price history.
    db.add(PromotionHistory(id=str(uuid.uuid4()), deal_id=deal.id, product_id=deal.product_id,
                            deal_rate=str(deal.deal_rate), min_quantity=deal.min_quantity,
                            status=deal.status or 'unknown', expires_at=deal.expires_at,
                            observation=observation, actor_id=actor_id, observed_at=datetime.now(timezone.utc)))


async def observe_legacy(db: AsyncSession, deal: Deal, actor_id: str) -> None:
    existing = await db.scalar(select(PromotionHistory.id).where(PromotionHistory.deal_id == deal.id).limit(1))
    if not existing:
        record(db, deal, actor_id, 'legacy_observed')


async def withdraw_product_deals(db: AsyncSession, product_id: str, actor_id: str, reason: str) -> None:
    deals = list(await db.scalars(select(Deal).where(Deal.product_id == product_id).order_by(Deal.id).with_for_update()))
    for deal in deals:
        if deal.status == 'rejected':
            continue
        await observe_legacy(db, deal, actor_id)
        deal.status = 'rejected'
        record(db, deal, actor_id, reason)


def _date(value):
    if value is None:
        return None
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).isoformat()


async def list_promotion_history(db: AsyncSession, product_id: str) -> dict:
    rows = (await db.scalars(select(PromotionHistory).where(PromotionHistory.product_id == product_id)
                             .order_by(PromotionHistory.observed_at.desc(), PromotionHistory.id.desc()).limit(100))).all()
    return {'productId': product_id, 'scope': 'observed_promotion_changes_only',
            'records': [{'dealId': row.deal_id, 'dealRate': row.deal_rate, 'minQuantity': row.min_quantity,
                         'status': row.status, 'expiresAt': _date(row.expires_at), 'observation': row.observation,
                         'observedAt': _date(row.observed_at)} for row in rows]}

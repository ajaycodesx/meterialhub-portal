"""Record observed base prices without inventing prices before tracking began."""
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import case, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.price_history import ProductPriceHistory
from app.models.product import Product


def record_initial(db: AsyncSession, product: Product, actor_id: str) -> None:
    db.add(ProductPriceHistory(id=str(uuid.uuid4()), product_id=product.id, price=str(product.price),
                               observation='initial', actor_id=actor_id, observed_at=datetime.now(timezone.utc)))


async def record_change(db: AsyncSession, product: Product, new_price: float, actor_id: str) -> None:
    if Decimal(str(product.price)) == Decimal(str(new_price)):
        return
    last = await db.scalar(select(ProductPriceHistory).where(ProductPriceHistory.product_id == product.id)
                           .order_by(ProductPriceHistory.observed_at.desc(),
                                     case((ProductPriceHistory.observation == 'change', 1), else_=0).desc(),
                                     ProductPriceHistory.id.desc()).limit(1))
    now = datetime.now(timezone.utc)
    if last is None or Decimal(last.price) != Decimal(str(product.price)):
        # A legacy SKU or externally changed value: we only know its price now.
        db.add(ProductPriceHistory(id=str(uuid.uuid4()), product_id=product.id, price=str(product.price),
                                   observation='observed', actor_id=actor_id, observed_at=now))
    db.add(ProductPriceHistory(id=str(uuid.uuid4()), product_id=product.id, price=str(new_price),
                               observation='change', actor_id=actor_id, observed_at=now))


async def list_base_price_history(db: AsyncSession, product_id: str) -> dict:
    rows = (await db.scalars(select(ProductPriceHistory).where(ProductPriceHistory.product_id == product_id)
                             .order_by(ProductPriceHistory.observed_at.desc(),
                                       case((ProductPriceHistory.observation == 'change', 1), else_=0).desc(),
                                       ProductPriceHistory.id.desc()).limit(100))).all()
    return {'productId': product_id, 'scope': 'base_price_only',
            'records': [{'price': row.price, 'observation': row.observation,
                         'observedAt': (row.observed_at if row.observed_at.tzinfo else row.observed_at.replace(tzinfo=timezone.utc)).isoformat()}
                        for row in rows]}

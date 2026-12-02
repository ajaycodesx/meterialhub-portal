from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.product import Product
from app.services.promotion_history import withdraw_product_deals


async def archive_product(db: AsyncSession, product: Product, actor_id: str) -> None:
    await db.execute(update(Product).where(Product.id == product.id).values(status="archived"))
    await withdraw_product_deals(db, product.id, actor_id, 'product_archived')

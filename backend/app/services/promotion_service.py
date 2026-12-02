from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.deal import Deal
from app.models.merchant import HardwareMerchant
from app.models.product import Product
from app.services.merchant_visibility import public_merchant_condition
from app.core.config import settings

INDIA_TIME = timezone(timedelta(hours=5, minutes=30))
PRICE_DISCLOSURE_START = datetime(2027, 1, 1, tzinfo=INDIA_TIME)


def promotions_suspended(now: datetime | None = None) -> bool:
    # No verified 30-day price history exists yet. Fail closed when the new
    # price-disclosure rule starts, until a compliant history is implemented.
    return settings.ENVIRONMENT.lower() in ('production', 'prod') and (now or datetime.now(timezone.utc)) >= PRICE_DISCLOSURE_START


def utc_datetime(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


async def get_promotion_product(db: AsyncSession, product_id: str, merchant_id: str | None = None) -> Product:
    query = select(Product).where(Product.id == product_id)
    if merchant_id is not None:
        query = query.where(Product.merchant_id == merchant_id)
    product = await db.scalar(query)
    if product is None:
        raise HTTPException(status_code=404, detail="Material SKU not found")
    merchant = await db.get(HardwareMerchant, product.merchant_id) if product.merchant_id else None
    if merchant is None or not merchant.verified:
        raise HTTPException(status_code=422, detail="Select a material SKU from a verified store")
    return product


def set_promotion_terms(deal: Deal, product: Product, rate: float, minimum: int, expires: datetime) -> None:
    if promotions_suspended():
        raise HTTPException(status_code=503, detail="Promotions are temporarily unavailable while price history disclosure is being prepared")
    if product.status != "approved":
        raise HTTPException(status_code=422, detail="Select an approved material SKU")
    if rate <= 0 or round(rate, 2) != rate:
        raise HTTPException(status_code=422, detail="Use a positive promotional price with up to two decimal places")
    if rate >= product.price:
        raise HTTPException(status_code=422, detail="Promotional price must be below the SKU price")
    if minimum < (product.moq or 1):
        raise HTTPException(status_code=422, detail="Promotion minimum cannot be below the SKU minimum order quantity")
    expiration = utc_datetime(expires)
    now = datetime.now(timezone.utc)
    if expiration <= now:
        raise HTTPException(status_code=422, detail="Promotion expiry must be in the future")

    deal.product_id = product.id
    deal.material = product.title[:150]
    deal.brand = product.brand
    deal.image = product.image
    deal.unit = product.unit
    deal.original_rate = product.price
    deal.deal_rate = rate
    deal.discount_pct = round((1 - rate / product.price) * 100)
    deal.min_quantity = minimum
    deal.min_order = f"{minimum} × {product.unit}"
    deal.expires_at = expiration
    deal.expires_in_seconds = int((expiration - now).total_seconds())


async def get_active_promotions(db: AsyncSession, product_ids: list[str] | None = None) -> list[tuple[Deal, Product]]:
    if promotions_suspended():
        return []
    if product_ids == []:
        return []
    query = (
        select(Deal, Product)
        .join(Product, Deal.product_id == Product.id)
        .join(HardwareMerchant, Product.merchant_id == HardwareMerchant.id)
        .where(
            Deal.status == "approved",
            Deal.expires_at > datetime.now(timezone.utc),
            Product.status == "approved",
            HardwareMerchant.verified.is_(True),
            HardwareMerchant.is_online.is_(True),
            public_merchant_condition(),
            Deal.deal_rate > 0,
            Deal.deal_rate < Product.price,
            Deal.min_quantity >= func.coalesce(Product.moq, 1),
            (Product.stock_qty >= Deal.min_quantity) | Product.stock_qty.is_(None),
        )
        .order_by(Deal.deal_rate, Deal.expires_at, Deal.id)
    )
    if product_ids is not None:
        query = query.where(Product.id.in_(product_ids))
    result = await db.execute(query)
    return [(deal, product) for deal, product in result]


def group_promotions(rows: list[tuple[Deal, Product]]) -> dict[str, list[Deal]]:
    by_product: dict[str, list[Deal]] = {}
    for deal, product in rows:
        by_product.setdefault(product.id, []).append(deal)
    return by_product


async def get_promotion_skus(db: AsyncSession, merchant_id: str | None = None) -> list[dict]:
    query = (
        select(Product, HardwareMerchant.name)
        .join(HardwareMerchant, Product.merchant_id == HardwareMerchant.id)
        .where(Product.status == "approved", Product.price > 0, HardwareMerchant.verified.is_(True))
        .order_by(Product.title, Product.id)
    )
    if merchant_id is not None:
        query = query.where(Product.merchant_id == merchant_id)
    return [
        {"id": product.id, "title": product.title, "price": product.price, "unit": product.unit,
         "moq": product.moq or 1, "merchantName": merchant_name}
        for product, merchant_name in await db.execute(query)
    ]


def promotion_terms(deal: Deal) -> dict:
    return {"id": deal.id, "dealRate": deal.deal_rate, "minQuantity": deal.min_quantity,
            "expiresAt": utc_datetime(deal.expires_at).isoformat() if deal.expires_at else None}


def serialize_promotion(deal: Deal, product: Product | None = None) -> dict:
    expires = utc_datetime(deal.expires_at) if deal.expires_at else None
    original = product.price if product else deal.original_rate
    return {
        **promotion_terms(deal),
        "productId": product.id if product else None,
        "material": product.title if product else deal.material,
        "brand": product.brand if product else deal.brand,
        "image": product.image if product else deal.image,
        "unit": product.unit if product else deal.unit,
        "originalRate": original,
        "discountPct": round((1 - deal.deal_rate / original) * 100) if original else 0,
        "minOrder": f"{deal.min_quantity} × {product.unit}" if product and deal.min_quantity else deal.min_order,
        "badge": deal.badge,
        "badgeColor": deal.badge_color,
        "expiresInSeconds": max(0, int((expires - datetime.now(timezone.utc)).total_seconds())) if expires else 0,
        "status": deal.status,
        "createdAt": deal.created_at.isoformat() if deal.created_at else None,
    }

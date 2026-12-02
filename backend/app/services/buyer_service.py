import hashlib
import json
import logging
import math
import uuid
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, Optional, List, Any
from fastapi import HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from app.models.category import MaterialCategory
from app.models.merchant import HardwareMerchant
from app.models.commodity_rate import CommodityRate
from app.models.deal import Deal
from app.models.product import Product
from app.models.order import Order, OrderItem, OrderStatus, REVENUE_STATUSES
from app.models.checkout import CheckoutAttempt
from app.models.user import User
from app.models.platform import Dispute
from app.models.delivery import DeliveryTrip, TripStatus
from app.models.boq_quote import BoqAttachment, BoqBid, BoqInvitation, BoqQuote
from app.services import dispatch_service
from app.services import order_cancellation
from app.services import stock_history
from app.services.buyer_notifications import record_order_update
from app.services.boq_validity import bid_validity, utc_value
from app.services import platform_settings
from app.services import promotion_service
from app.services.merchant_visibility import public_merchant_condition, is_public_merchant
from app.services.audit_service import audit_service
from app.services.checkout_payment_methods import checkout_payment_methods
from app.services.settlement_ledger import save_terms
from app.services.order_tax_snapshot import save_order_tax_snapshot
from app.services.development_tax import calculate_development_tax
from app.core.config import settings
from app.services.maps_service import maps_service
from app.schemas.buyer import (
    BuyerHomeCompositeResponse,
    BuyerCatalogCompositeResponse,
    OrderCalculationRequest,
    OrderCalculationResponse,
    OrderCreateRequest,
    OrderDetailResponse,
    DealSchema,
    CategorySchema,
    MerchantSchema,
    CommodityRateSchema,
    CartItemInput,
    MAX_LINE_QUANTITY,
    ProductSchema,
    ProductDetailResponse,
    BoqQuoteCreateRequest,
    BoqQuoteResponse,
    DisputeItemRequest,
)

DEFAULT_DELIVERY_DISTANCE_KM = 3.5
CENT = Decimal("0.01")
MAX_ORDER_TOTAL = Decimal("1000000000000")
logger = logging.getLogger(__name__)


def buyer_product(product: Product, promotions: list[Deal]) -> ProductSchema:
    return ProductSchema(
        id=product.id, title=product.title, category=product.category, brand=product.brand,
        price=product.price, unit=product.unit, moq=product.moq or 1, weightSpec=product.weight_spec,
        image=product.image, grade=product.grade, gauge=product.gauge, weightKg=product.weight_kg,
        stockQty=product.stock_qty, merchantId=product.merchant_id or "merchant_materialhub_direct",
        promotions=[promotion_service.promotion_terms(deal) for deal in promotions],
    )


def cart_quantities(items: list[CartItemInput]) -> dict[str, int]:
    quantities: dict[str, int] = {}
    for item in items:
        quantities[item.productId] = quantities.get(item.productId, 0) + item.quantity
        if quantities[item.productId] > MAX_LINE_QUANTITY:
            raise HTTPException(status_code=422, detail=f"Maximum quantity per SKU is {MAX_LINE_QUANTITY}")
    return quantities


def check_cart_product(product: Product | None, product_id: str, quantity: int, merchant_id: str | None) -> Product:
    if product is None:
        raise HTTPException(status_code=404, detail=f"Product {product_id} not found")
    if product.status != "approved":
        raise HTTPException(status_code=400, detail=f"Product {product.id} is not available for sale")
    if not math.isfinite(product.price) or not 0.01 <= product.price <= 1_000_000_000 or (
        product.weight_kg is None or not math.isfinite(product.weight_kg) or product.weight_kg <= 0
    ):
        raise HTTPException(status_code=422, detail=f"{product.title} has an invalid price or weight. Contact the seller.")
    if merchant_id is not None:
        if product.merchant_id != merchant_id:
            raise HTTPException(status_code=400, detail=f"{product.title} does not belong to the selected store")
        if quantity < (product.moq or 1):
            raise HTTPException(
                status_code=400,
                detail=f"Minimum order for {product.title} is {product.moq} × {product.unit}"
            )
        if product.stock_qty is None:
            raise HTTPException(status_code=400, detail=f"Stock availability is unknown for {product.title}")
        if quantity > product.stock_qty:
            raise HTTPException(
                status_code=400,
                detail=f"Insufficient stock for {product.title}. Available: {product.stock_qty}, requested: {quantity}"
            )
    return product


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


async def claim_checkout(
    db: AsyncSession, user_id: str, key: str, req: OrderCreateRequest, quantities: dict[str, int]
) -> CheckoutAttempt:
    payload = req.model_dump(mode="json", exclude={"items"})
    payload["items"] = quantities
    fingerprint = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    # The first write claims the key before reading stock. Concurrent inserts wait
    # for the original transaction, or take over if it rolls back.
    insert = postgres_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    await db.execute(
        insert(CheckoutAttempt).values(user_id=user_id, key=key, fingerprint=fingerprint)
        .on_conflict_do_nothing(index_elements=[CheckoutAttempt.user_id, CheckoutAttempt.key])
    )
    attempt = await db.get(CheckoutAttempt, (user_id, key))
    if attempt.fingerprint != fingerprint:
        raise HTTPException(status_code=409, detail="This checkout key was already used for a different order.")
    return attempt


def order_details(order: Order, merchant: HardwareMerchant, items: list[OrderItem], trip: DeliveryTrip | None) -> OrderDetailResponse:
    created_at = order.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    return OrderDetailResponse(
        orderId=order.id,
        invoiceNumber=order.invoice_number,
        merchantName=merchant.name,
        merchantPhone=merchant.phone or "",
        itemsTotal=order.items_total,
        deliveryFee=order.delivery_fee,
        gstAmount=order.gst_amount,
        grandTotal=order.grand_total,
        totalWeightKg=order.total_weight_kg,
        status=order.status,
        deliveryAddress=order.delivery_address,
        pincode=order.pincode,
        createdAt=created_at.isoformat(),
        items=[
            {"id": item.id, "title": item.product_title, "quantity": item.quantity, "unit": item.unit,
             "price": item.unit_price, "subtotal": item.subtotal}
            for item in items
        ],
        driverTrip={"tripId": trip.id, "status": trip.status, "vehicleType": trip.vehicle_type, "driverPhone": None} if trip else None,
    )


async def price_cart_lines(db: AsyncSession, lines: list[tuple[int, Product]]) -> list[tuple[int, Product, float]]:
    rows = await promotion_service.get_active_promotions(db, [product.id for _, product in lines])
    promotions = promotion_service.group_promotions(rows)
    return [
        (quantity, product, next(
            (deal.deal_rate for deal in promotions.get(product.id, []) if quantity >= deal.min_quantity),
            product.price,
        ))
        for quantity, product in lines
    ]


def delivery_distance(merchant: HardwareMerchant, latitude: float | None, longitude: float | None) -> float:
    if None in (merchant.latitude, merchant.longitude, latitude, longitude):
        return DEFAULT_DELIVERY_DISTANCE_KM
    return round(dispatch_service.haversine_km(merchant.latitude, merchant.longitude, latitude, longitude), 1)


async def delivery_route(merchant: HardwareMerchant, pincode: str, address: str | None, latitude: float | None, longitude: float | None) -> tuple[float, float | None, float | None]:
    if not merchant.is_online:
        raise HTTPException(status_code=409, detail="This store is offline")
    if not maps_service.client:
        if settings.ENVIRONMENT.lower() not in ("development", "test"):
            raise HTTPException(status_code=503, detail="Delivery routing is not configured")
        if not merchant.pincode or pincode[:3] != merchant.pincode[:3]:
            raise HTTPException(status_code=422, detail="This pincode is outside the depot's local service area")
        return delivery_distance(merchant, latitude, longitude), latitude, longitude
    if not address or address.strip().casefold() == f"pincode {pincode}" or None in (merchant.latitude, merchant.longitude):
        raise HTTPException(status_code=422, detail="The depot needs coordinates and the site needs a delivery address")
    try:
        site = await maps_service.geocode_address(f"{address}, {pincode}, India")
        if site.get("pincode") != pincode:
            raise HTTPException(status_code=422, detail="Delivery address does not match the pincode")
        route = await maps_service.calculate_distance((merchant.latitude, merchant.longitude), (site["lat"], site["lng"]))
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=422, detail="Could not find a road route to this site. Check the address and pincode.") from None
    return round(route["distance_km"], 1), site["lat"], site["lng"]


class BuyerService:

    @staticmethod
    async def get_home_composite(db: AsyncSession) -> BuyerHomeCompositeResponse:
        """
        Single aggregated API endpoint returning everything needed for the Buyer Homepage:
        - Hero meta & radius
        - Trending Deals
        - All Categories with subcategories & brands
        - Nearby Verified Merchants
        - Live Wholesale Commodity Rates
        """
        cat_res = await db.execute(select(MaterialCategory))
        categories = cat_res.scalars().all()
        
        promotions = await promotion_service.get_active_promotions(db)
        promotions_by_product = promotion_service.group_promotions(promotions)
        trending = [
            DealSchema(**promotion_service.serialize_promotion(deal, product))
            for deal, product in promotions
            if deal.id == promotions_by_product[product.id][0].id
        ]
        trending.sort(key=lambda deal: (-deal.discountPct, deal.expiresAt, deal.id))
        
        merch_res = await db.execute(select(HardwareMerchant).where(HardwareMerchant.verified.is_(True), HardwareMerchant.is_online.is_(True), public_merchant_condition()).limit(6))
        merchants = merch_res.scalars().all()

        rate_res = await db.execute(select(CommodityRate))
        rates = rate_res.scalars().all()

        prod_res = await db.execute(
            select(Product)
            .join(HardwareMerchant, Product.merchant_id == HardwareMerchant.id)
            .where(or_(Product.status == 'approved', Product.status.is_(None)), HardwareMerchant.verified.is_(True), HardwareMerchant.is_online.is_(True), public_merchant_condition())
            .limit(30)
        )
        products = prod_res.scalars().all()
        
        return BuyerHomeCompositeResponse(
            hero={
                "title": "Direct Factory & Wholesale Construction Materials",
                "tagline": "Order Cement, TMT Steel, PVC, Paints & Electricals with real-time stock & same-day site delivery.",
                "maxRadiusKm": 20,
                "bannerImage": "/images/hero_banner.png",
                "defaultPincode": "682030",
                "hubCity": "Kochi Wholesale Cluster"
            },
            trendingDeals=trending,
            categories=[
                CategorySchema(
                    id=c.id,
                    title=c.title,
                    subtitle=c.subtitle,
                    iconName=c.icon_name,
                    colorBg=c.color_bg,
                    itemCount=c.item_count,
                    trendingBadge=c.trending_badge,
                    image=c.image,
                    subcategories=c.subcategories or [],
                    featuredBrands=c.featured_brands or []
                ) for c in categories
            ],
            nearbyMerchants=[
                MerchantSchema(
                    id=m.id,
                    name=m.name,
                    ownerName=m.owner_name,
                    phone=m.phone,
                    verified=m.verified,
                    rating=m.rating,
                    reviewsCount=m.reviews_count,
                    distanceKm=m.distance_km,
                    deliveryEtaMinutes=m.delivery_eta_minutes,
                    minOrderValue=m.min_order_value,
                    brands=m.brands or [],
                    mainCategory=m.main_category,
                    address=m.address,
                    pincode=m.pincode,
                    isOnline=m.is_online,
                    avatarUrl=m.avatar_url
                ) for m in merchants
            ],
            rateTicker=[
                CommodityRateSchema(
                    id=r.id,
                    materialName=r.material_name,
                    unit=r.unit,
                    wholesaleRate=r.wholesale_rate,
                    prevRate=r.prev_rate,
                    trend=r.trend,
                    changePercent=r.change_percent,
                    lastUpdated=r.last_updated
                ) for r in rates
            ],
            serviceRadiusKm=20,
            featuredProducts=[
                buyer_product(p, promotions_by_product.get(p.id, [])) for p in products
            ]
        )

    @staticmethod
    async def get_product_detail(db: AsyncSession, product_id: str) -> ProductDetailResponse:
        prod_res = await db.execute(select(Product).join(HardwareMerchant, Product.merchant_id == HardwareMerchant.id).where(
            Product.id == product_id, HardwareMerchant.verified.is_(True), HardwareMerchant.is_online.is_(True), public_merchant_condition(),
        ))
        p = prod_res.scalars().first()
        if not p or p.status not in ("approved", None):
            raise HTTPException(status_code=404, detail='Material SKU not found')

        merchant_schema = None
        if p.merchant_id:
            m_res = await db.execute(select(HardwareMerchant).where(HardwareMerchant.id == p.merchant_id))
            m = m_res.scalars().first()
            if m:
                merchant_schema = MerchantSchema(
                    id=m.id,
                    name=m.name,
                    ownerName=m.owner_name,
                    phone=m.phone,
                    verified=m.verified,
                    rating=m.rating,
                    reviewsCount=m.reviews_count,
                    distanceKm=m.distance_km,
                    deliveryEtaMinutes=m.delivery_eta_minutes,
                    minOrderValue=m.min_order_value,
                    brands=m.brands or [],
                    mainCategory=m.main_category,
                    address=m.address,
                    pincode=m.pincode,
                    isOnline=m.is_online,
                    avatarUrl=m.avatar_url
                )

        cat_schema = None
        if p.category:
            c_res = await db.execute(select(MaterialCategory).where(MaterialCategory.id == p.category))
            c = c_res.scalars().first()
            if c:
                cat_schema = CategorySchema(
                    id=c.id,
                    title=c.title,
                    subtitle=c.subtitle,
                    iconName=c.icon_name,
                    colorBg=c.color_bg,
                    itemCount=c.item_count,
                    trendingBadge=c.trending_badge,
                    image=c.image,
                    subcategories=c.subcategories or [],
                    featuredBrands=c.featured_brands or []
                )

        rel_res = await db.execute(
            select(Product)
            .join(HardwareMerchant, Product.merchant_id == HardwareMerchant.id)
            .where(Product.category == p.category, Product.id != p.id, or_(Product.status == 'approved', Product.status.is_(None)), HardwareMerchant.verified.is_(True), HardwareMerchant.is_online.is_(True), public_merchant_condition())
            .limit(6)
        )
        related_prods = rel_res.scalars().all()
        promotions = promotion_service.group_promotions(
            await promotion_service.get_active_promotions(db, [p.id, *(related.id for related in related_prods)])
        )
        related_schemas = [
            buyer_product(related, promotions.get(related.id, [])) for related in related_prods
        ]

        return ProductDetailResponse(
            product=buyer_product(p, promotions.get(p.id, [])),
            merchant=merchant_schema,
            category=cat_schema,
            relatedProducts=related_schemas
        )

    @staticmethod
    async def get_catalog_composite(
        db: AsyncSession,
        category: Optional[str] = None,
        brand: Optional[str] = None,
        merchant_id: Optional[str] = None,
        query: Optional[str] = None
    ) -> BuyerCatalogCompositeResponse:
        stmt = select(Product).join(HardwareMerchant, Product.merchant_id == HardwareMerchant.id).where(
            or_(Product.status == "approved", Product.status.is_(None)), HardwareMerchant.verified.is_(True), HardwareMerchant.is_online.is_(True), public_merchant_condition(),
        )
        if category and category != "all":
            stmt = stmt.where(Product.category == category)
        if brand and brand != "all":
            stmt = stmt.where(Product.brand == brand)
        if merchant_id:
            stmt = stmt.where(Product.merchant_id == merchant_id)
        if query:
            for term in query.split()[:10]:
                escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                stmt = stmt.where(or_(
                    Product.title.ilike(f"%{escaped}%", escape="\\"),
                    Product.brand.ilike(f"%{escaped}%", escape="\\"),
                    Product.grade.ilike(f"%{escaped}%", escape="\\"),
                    Product.weight_spec.ilike(f"%{escaped}%", escape="\\"),
                    Product.gauge.ilike(f"%{escaped}%", escape="\\"),
                    Product.category.ilike(f"%{escaped}%", escape="\\"),
                ))
            
        prod_res = await db.execute(stmt)
        products = prod_res.scalars().all()
        
        merch_res = await db.execute(select(HardwareMerchant).where(HardwareMerchant.verified.is_(True), HardwareMerchant.is_online.is_(True), public_merchant_condition()))
        merchants = merch_res.scalars().all()

        cat_res = await db.execute(select(MaterialCategory))
        categories = cat_res.scalars().all()
        promotions = promotion_service.group_promotions(
            await promotion_service.get_active_promotions(db, [product.id for product in products])
        )
        
        return BuyerCatalogCompositeResponse(
            products=[
                buyer_product(p, promotions.get(p.id, [])) for p in products
            ],
            merchants=[
                MerchantSchema(
                    id=m.id,
                    name=m.name,
                    ownerName=m.owner_name,
                    phone=m.phone,
                    verified=m.verified,
                    rating=m.rating,
                    reviewsCount=m.reviews_count,
                    distanceKm=m.distance_km,
                    deliveryEtaMinutes=m.delivery_eta_minutes,
                    minOrderValue=m.min_order_value,
                    brands=m.brands or [],
                    mainCategory=m.main_category,
                    address=m.address,
                    pincode=m.pincode,
                    isOnline=m.is_online,
                    avatarUrl=m.avatar_url
                ) for m in merchants
            ],
            categories=[
                CategorySchema(
                    id=c.id,
                    title=c.title,
                    subtitle=c.subtitle,
                    iconName=c.icon_name,
                    colorBg=c.color_bg,
                    itemCount=c.item_count,
                    trendingBadge=c.trending_badge,
                    image=c.image,
                    subcategories=c.subcategories or [],
                    featuredBrands=c.featured_brands or []
                ) for c in categories
            ],
            totalCount=len(products),
            activeCategory=category,
            activeMerchant=merchant_id,
            priceRange={"min": 350.0, "max": 65000.0}
        )

    @staticmethod
    async def calculate_order_payload(
        db: AsyncSession,
        req: OrderCalculationRequest
    ) -> OrderCalculationResponse:
        quantities = cart_quantities(req.items)
        products = (await db.scalars(select(Product).where(Product.id.in_(quantities)))).all()
        by_id = {product.id: product for product in products}
        validated_products = [
            (quantity, check_cart_product(by_id.get(product_id), product_id, quantity, req.merchantId))
            for product_id, quantity in quantities.items()
        ]
        distance_km = req.distanceKm
        if req.merchantId:
            merchant = await db.get(HardwareMerchant, req.merchantId)
            if merchant is None or not merchant.verified or not is_public_merchant(merchant):
                raise HTTPException(status_code=400, detail="This store is not accepting orders")
            distance_km, _, _ = await delivery_route(merchant, req.pincode, req.deliveryAddress, req.deliveryLatitude, req.deliveryLongitude)
        lines = await price_cart_lines(db, validated_products)
        quote = BuyerService.calculate_totals(lines, distance_km, req.craneNeeded)
        if req.developmentTaxScenario is not None:
            quote, _ = await calculate_development_tax(db, lines, req.developmentTaxScenario, quote)
        if req.merchantId and quote.itemsTotal < (merchant.min_order_value or 0):
            raise HTTPException(status_code=422, detail=f"Minimum order value for this store is ₹{merchant.min_order_value}")
        return quote

    @staticmethod
    def calculate_totals(
        lines: list[tuple[int, Product, float]], distance_km: float, crane_needed: bool
    ) -> OrderCalculationResponse:
        items_total = sum(money(Decimal(str(rate)) * quantity) for quantity, _, rate in lines)
        total_weight_kg = sum(product.weight_kg * quantity for quantity, product, _ in lines)
        if not math.isfinite(total_weight_kg) or not math.isfinite(distance_km) or distance_km < 0:
            raise HTTPException(status_code=422, detail="Order weight or delivery distance is invalid")
        tonnage = total_weight_kg / 1000.0
        
        if tonnage <= 1.0:
            recommended_vehicle = "Pickup Truck (1 Ton)"
            base_fee = 450.0
        elif tonnage <= 3.5:
            recommended_vehicle = "Mini Commercial Truck (3.5 Ton)"
            base_fee = 850.0
        elif tonnage <= 10.0:
            recommended_vehicle = "Commercial Tipper / 6-Wheeler (10 Ton)"
            base_fee = 1800.0
        else:
            recommended_vehicle = "Heavy Multi-Axle Trailer (25 Ton)"
            base_fee = 3500.0
            
        delivery_fee = money(Decimal(str(base_fee)) + Decimal(str(distance_km)) * 25)
        crane_fee = Decimal(1500 if crane_needed else 0)
        gst_total = money(items_total * Decimal("0.18"))
        gst_cgst = money(gst_total / 2)
        gst_sgst = gst_total - gst_cgst
        grand_total = items_total + delivery_fee + crane_fee + gst_total
        if not 0 < grand_total <= MAX_ORDER_TOTAL:
            raise HTTPException(status_code=422, detail="Order total is outside the supported range")
        
        return OrderCalculationResponse(
            itemsTotal=items_total,
            totalWeightKg=round(total_weight_kg, 2),
            totalTonnage=round(tonnage, 2),
            deliveryFee=delivery_fee,
            craneFee=crane_fee,
            gstBreakdown={"CGST (9%)": gst_cgst, "SGST (9%)": gst_sgst},
            gstTotal=gst_total,
            grandTotal=grand_total,
            recommendedVehicle=recommended_vehicle,
            isDeliverable=distance_km <= 25.0 and tonnage <= 25.0
        )

    @staticmethod
    async def create_order(
        db: AsyncSession,
        user: User,
        req: OrderCreateRequest,
        idempotency_key: str | None = None,
        request: Request | None = None,
    ) -> OrderDetailResponse:
        """
        Commits the checkout attempt, order, stock reservation, trip, and audit record together.
        """
        quantities = cart_quantities(req.items)
        attempt = await claim_checkout(db, user.id, idempotency_key, req, quantities) if idempotency_key else None
        if attempt and attempt.order_id:
            order = await db.get(Order, attempt.order_id)
            merchant = await db.get(HardwareMerchant, order.merchant_id)
            items = list(await db.scalars(select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.product_id)))
            trip = await db.scalar(select(DeliveryTrip).where(DeliveryTrip.order_id == order.id))
            return order_details(order, merchant, items, trip)

        if await platform_settings.is_maintenance_mode(db):
            raise HTTPException(
                status_code=503,
                detail="MaterialHub is under maintenance and not taking new orders right now. Please try again shortly."
            )

        # Current tax calculation is an estimate and no tax invoice can be issued.
        # Do not accept live orders until the tax workflow is implemented and reviewed.
        if settings.ENVIRONMENT.lower() in ("production", "prod"):
            raise HTTPException(status_code=503, detail="Ordering is temporarily unavailable while tax invoicing is being prepared.")

        if req.paymentMode == "Wholesale B2B Credit":
            raise HTTPException(status_code=422, detail="Wholesale credit is unavailable. Choose online payment or cash on unloading.")
        if req.paymentMode not in checkout_payment_methods():
            raise HTTPException(status_code=422, detail="This payment method is unavailable. Choose an available method at checkout.")

        merchant = (
            await db.execute(select(HardwareMerchant).where(HardwareMerchant.id == req.merchantId).with_for_update())
        ).scalars().first()
        if not merchant:
            raise HTTPException(status_code=404, detail="Store not found")
        if not merchant.verified:
            raise HTTPException(status_code=400, detail="This store is not accepting orders yet")

        validated_products = []
        for product_id, quantity in sorted(quantities.items()):
            product = await db.scalar(select(Product).where(Product.id == product_id).with_for_update())
            validated_products.append((quantity, check_cart_product(product, product_id, quantity, req.merchantId)))

        store_has_location = merchant.latitude is not None and merchant.longitude is not None
        distance_km, drop_lat, drop_lng = await delivery_route(merchant, req.pincode, req.deliveryAddress, req.deliveryLatitude, req.deliveryLongitude)
        priced_lines = await price_cart_lines(db, validated_products)
        calc = BuyerService.calculate_totals(priced_lines, distance_km, req.siteConstraints.craneNeeded)
        tax_snapshot = None
        if req.developmentTaxScenario is not None:
            if req.expectedGrandTotal is None or req.expectedTaxFingerprint is None:
                raise HTTPException(status_code=422, detail='Review the development tax quote before placing this test order')
            calc, tax_snapshot = await calculate_development_tax(db, priced_lines, req.developmentTaxScenario, calc)
            if calc.taxFingerprint != req.expectedTaxFingerprint:
                raise HTTPException(status_code=409, detail='The tax scenario or its configuration changed. Review a new quote.')
        elif req.expectedTaxFingerprint is not None:
            raise HTTPException(status_code=422, detail='A tax fingerprint requires its development scenario')
        if not calc.isDeliverable:
            raise HTTPException(status_code=400, detail="Delivery is limited to 25 km and 25 tonnes per truck")
        if calc.itemsTotal < (merchant.min_order_value or 0):
            raise HTTPException(status_code=422, detail=f"Minimum order value for this store is ₹{merchant.min_order_value}")
        if req.expectedGrandTotal is not None and calc.grandTotal != req.expectedGrandTotal:
            raise HTTPException(status_code=409, detail="Your order total changed. Review the updated total and try again.")

        order_id = f"ord_{uuid.uuid4().hex}"
        invoice_num = f"MH-INV-{datetime.now().year}-{uuid.uuid4().hex[:6].upper()}"
        
        is_online_payment = req.paymentMode == "Online Payment (Razorpay)"

        new_order = Order(
            id=order_id,
            user_id=user.id,
            merchant_id=req.merchantId,
            items_total=calc.itemsTotal,
            delivery_fee=float(Decimal(str(calc.deliveryFee)) + Decimal(str(calc.craneFee))),
            gst_amount=calc.gstTotal,
            grand_total=calc.grandTotal,
            total_weight_kg=calc.totalWeightKg,
            vehicle_recommended=calc.recommendedVehicle,
            delivery_address=req.deliveryAddress,
            pincode=req.pincode,
            site_constraints=req.siteConstraints.model_dump(),
            status=OrderStatus.PENDING if is_online_payment else OrderStatus.CONFIRMED,
            payment_mode=req.paymentMode,
            invoice_number=invoice_num
        )
        db.add(new_order)
        await db.flush()

        order_items = []
        for quantity, prod, rate in priced_lines:
            reservation = await db.execute(
                update(Product).where(Product.id == prod.id, Product.stock_qty >= quantity)
                .values(stock_qty=Product.stock_qty - quantity)
                .returning(Product.stock_qty)
            )
            after_stock = reservation.scalar_one_or_none()
            if after_stock is None:
                raise HTTPException(status_code=409, detail=f"Stock changed for {prod.title}. Review your cart and try again.")
            stock_history.record(db, product_id=prod.id, merchant_id=prod.merchant_id, unit=prod.unit,
                                 kind='reserved', before=after_stock + quantity, after=after_stock, order_id=order_id,
                                 actor_id=user.id, actor_role='buyer')
            db_item = OrderItem(
                id=f"item_{uuid.uuid4().hex}",
                order_id=order_id,
                product_id=prod.id,
                product_title=prod.title,
                unit_price=rate,
                quantity=quantity,
                unit=prod.unit,
                weight_kg=prod.weight_kg,
                subtotal=float(money(Decimal(str(rate)) * quantity)),
            )
            db.add(db_item)
            order_items.append(db_item)

        await save_order_tax_snapshot(db, new_order, order_items, tax_snapshot)

        merchant_address = merchant.address or ""

        trip = DeliveryTrip(
            id=f"trip_{uuid.uuid4().hex}",
            order_id=order_id,
            driver_id=None,
            vehicle_type=calc.recommendedVehicle,
            pickup_address=merchant_address,
            drop_address=req.deliveryAddress,
            distance_km=distance_km,
            trip_fare=calc.deliveryFee,
            status=TripStatus.UNASSIGNED,
            pickup_lat=merchant.latitude if store_has_location else None,
            pickup_lng=merchant.longitude if store_has_location else None,
            drop_lat=drop_lat,
            drop_lng=drop_lng,
            dispatch_status="searching" if store_has_location else "no_store_location",
        )
        db.add(trip)
        await save_terms(db, new_order, trip)

        if attempt:
            attempt.order_id = new_order.id
        await audit_service.log_order_created(
            db, user, order_id, req.model_dump(), request, commit=False
        )
        if new_order.status == OrderStatus.CONFIRMED:
            record_order_update(db, new_order, 'confirmed')
        await db.commit()

        result = order_details(new_order, merchant, order_items, trip)
        if new_order.status == OrderStatus.CONFIRMED:
            try:
                await dispatch_service.dispatch_trip(db, trip)
            except Exception:
                await db.rollback()
                logger.exception("Immediate dispatch failed for order %s. The dispatch loop will retry.", order_id)
        return result

    @staticmethod
    async def create_boq_quote(
        db: AsyncSession,
        user_id: str,
        req: BoqQuoteCreateRequest,
        attachment: bytes | None = None,
    ) -> BoqQuoteResponse:
        raw_materials = (req.rawMaterialsText or "").strip()
        if not raw_materials and attachment is None:
            raise HTTPException(status_code=422, detail="Enter a materials schedule or attach a PDF")
        invited_ids = set(req.merchantIds)
        if invited_ids:
            verified_ids = set(await db.scalars(select(HardwareMerchant.id).where(
                HardwareMerchant.id.in_(invited_ids), HardwareMerchant.verified.is_(True), public_merchant_condition(),
            )))
            if verified_ids != invited_ids:
                raise HTTPException(status_code=422, detail="Select verified suppliers for the request")
        quote_id = f"BOQ-{uuid.uuid4().hex.upper()}"
        boq = BoqQuote(
            id=quote_id,
            user_id=user_id,
            project_name=req.projectName,
            delivery_pincode=req.deliveryPincode,
            site_address=req.siteAddress,
            raw_materials_text=raw_materials or None,
            parsed_items=[],
            estimated_total=0.0,
            status="under_review",
            created_at=datetime.now(timezone.utc)
        )
        db.add(boq)
        await db.flush()
        db.add_all([BoqInvitation(quote_id=quote_id, merchant_id=merchant_id) for merchant_id in invited_ids])
        if attachment:
            db.add(BoqAttachment(quote_id=quote_id, content=attachment))
        await db.commit()
        await db.refresh(boq)

        return BoqQuoteResponse(
            id=boq.id,
            projectName=boq.project_name,
            deliveryPincode=boq.delivery_pincode,
            siteAddress=boq.site_address,
            rawMaterialsText=boq.raw_materials_text,
            hasAttachment=attachment is not None,
            estimatedTotal=boq.estimated_total or 0.0,
            status=boq.status,
            createdAt=boq.created_at.isoformat() if boq.created_at else datetime.now(timezone.utc).isoformat()
        )

    @staticmethod
    async def list_boq_quotes(
        db: AsyncSession,
        user_id: str
    ) -> List[BoqQuoteResponse]:
        res = await db.execute(
            select(BoqQuote).where(BoqQuote.user_id == user_id).order_by(BoqQuote.created_at.desc())
        )
        quotes = res.scalars().all()
        quote_ids = [quote.id for quote in quotes]
        with_attachment = set(await db.scalars(select(BoqAttachment.quote_id).where(BoqAttachment.quote_id.in_(quote_ids))))
        bid_rows = await db.execute(select(BoqBid, HardwareMerchant.name).join(
            HardwareMerchant, HardwareMerchant.id == BoqBid.merchant_id,
        ).where(BoqBid.quote_id.in_(quote_ids)).order_by(BoqBid.created_at.desc(), BoqBid.id.desc()))
        bids = {}
        for bid, merchant_name in bid_rows:
            bids.setdefault(bid.quote_id, []).append({
                "id": bid.id, "merchantId": bid.merchant_id, "merchantName": merchant_name,
                "estimatedTotal": bid.amount_paise / 100, "notes": bid.notes, "createdAt": bid.created_at.isoformat(),
                "validUntil": utc_value(bid.valid_until).isoformat() if bid.valid_until else None,
                "validityStatus": bid_validity(bid.valid_until),
                "detailedTerms": bid.detailed_terms,
            })
        return [
            BoqQuoteResponse(
                id=q.id,
                projectName=q.project_name,
                deliveryPincode=q.delivery_pincode,
                siteAddress=q.site_address,
                rawMaterialsText=q.raw_materials_text,
                hasAttachment=q.id in with_attachment,
                bids=bids.get(q.id, []),
                acceptedBidId=q.accepted_bid_id,
                estimatedTotal=q.estimated_total or 0.0,
                status=q.status,
                createdAt=q.created_at.isoformat() if q.created_at else ""
            ) for q in quotes
        ]

    @staticmethod
    async def create_dispute(
        db: AsyncSession,
        user_id: str,
        order_id: str,
        issue_type: str,
        description: str,
        items: list[DisputeItemRequest],
    ) -> Dict[str, Any]:
        await db.execute(update(Order).where(Order.id == order_id, Order.user_id == user_id).values(id=Order.id))
        order = await db.get(Order, order_id, populate_existing=True)
        if not order or order.user_id != user_id:
            raise HTTPException(status_code=404, detail="Order not found")

        if order.status not in REVENUE_STATUSES:
            raise HTTPException(status_code=400, detail="A dispute can only be raised on an order that was placed and confirmed")

        open_res = await db.execute(
            select(Dispute.id).where(
                Dispute.order_id == order_id,
                Dispute.status.in_(("open", "under_investigation")),
            )
        )
        if open_res.first():
            raise HTTPException(status_code=409, detail="There is already an open dispute for this order")

        claimed_items = []
        if items:
            lines = {line.id: line for line in await db.scalars(select(OrderItem).where(OrderItem.order_id == order_id))}
            previous_claims = await db.scalars(select(Dispute.claimed_items).where(
                Dispute.order_id == order_id, Dispute.status.in_(("resolved_refund", "resolved_merchant_credit")),
            ))
            claimed_units = {}
            for previous in previous_claims:
                for item in previous or []:
                    line_id = item["orderItemId"]
                    claimed_units[line_id] = claimed_units.get(line_id, 0) + item["quantity"]
            seen: set[str] = set()
            for claim in items:
                line = lines.get(claim.orderItemId)
                if not line or claim.orderItemId in seen:
                    raise HTTPException(status_code=422, detail="Choose each affected line from this order once")
                if claim.quantity > line.quantity - claimed_units.get(line.id, 0):
                    raise HTTPException(status_code=422, detail=f"The claim exceeds the remaining quantity for {line.product_title}")
                seen.add(line.id)
                claimed_items.append({
                    "orderItemId": line.id, "title": line.product_title, "unit": line.unit, "quantity": claim.quantity,
                })

        dispute = Dispute(
            id=f"disp_{uuid.uuid4().hex[:8]}",
            order_id=order_id,
            raised_by=user_id,
            issue_type=issue_type,
            description=description.strip(),
            claimed_items=claimed_items,
            status="open",
        )
        db.add(dispute)
        await db.commit()
        return {"disputeId": dispute.id, "orderId": order_id, "status": dispute.status}

    @staticmethod
    async def cancel_order(
        db: AsyncSession,
        user_id: str,
        order_id: str,
        reason: Optional[str] = "Cancelled by buyer"
    ) -> Dict[str, Any]:
        res = await db.execute(select(Order).where(Order.id == order_id))
        order = res.scalars().first()
        if not order or order.user_id != user_id:
            raise HTTPException(status_code=404, detail="Order not found")

        if order.status not in (OrderStatus.PENDING, OrderStatus.CONFIRMED):
            raise HTTPException(
                status_code=400,
                detail=f"Order cannot be cancelled as it is already {order.status.value}"
            )

        if order.payment_id:
            raise HTTPException(
                status_code=400,
                detail="This order was paid online. Contact support to cancel it and receive a refund."
            )

        if not await order_cancellation.cancel_order(db, order, "cancelled_by_buyer"):
            raise HTTPException(status_code=409, detail="The order changed and could not be cancelled")

        await db.commit()
        return {"cancelled": True, "orderId": order.id, "status": order.status.value, "reason": reason}

    @staticmethod
    async def rate_order(
        db: AsyncSession,
        user_id: str,
        order_id: str,
        rating: int,
        review_text: Optional[str] = None
    ) -> Dict[str, Any]:
        res = await db.execute(select(Order).where(Order.id == order_id))
        order = res.scalars().first()
        if not order or order.user_id != user_id:
            raise HTTPException(status_code=404, detail="Order not found")

        if order.status != OrderStatus.DELIVERED:
            raise HTTPException(status_code=400, detail="Ratings can only be submitted for delivered orders")

        if order.rating is not None:
            raise HTTPException(status_code=409, detail="You have already rated this order")

        merch_res = await db.execute(select(HardwareMerchant).where(HardwareMerchant.id == order.merchant_id))
        merchant = merch_res.scalars().first()
        new_rating = rating
        if merchant:
            curr_count = merchant.reviews_count or 0
            curr_rating = merchant.rating if (merchant.rating is not None and curr_count > 0) else 0.0
            new_count = curr_count + 1
            new_rating = round(((curr_rating * curr_count) + rating) / new_count, 1)
            merchant.rating = new_rating
            merchant.reviews_count = new_count

        order.rating = rating
        order.review_text = review_text

        await db.commit()
        return {"rated": True, "orderId": order.id, "rating": rating, "newMerchantRating": new_rating}

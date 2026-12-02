from datetime import datetime, timedelta, timezone
import uuid
from typing import Optional, List, Dict, Any
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, func, update
from app.models.merchant import HardwareMerchant
from app.models.product import Product
from app.models.return_receipt import ReturnReceipt
from app.models.damaged_stock_action import DamagedStockAction
from app.models.category import MaterialCategory
from app.services import order_cancellation
from app.models.order import Order, OrderItem, OrderStatus, REVENUE_STATUSES
from app.services.buyer_notifications import record_order_update
from app.services.boq_validity import bid_validity, utc_value
from app.models.delivery import DeliveryTrip, TripStatus
from app.models.user import User
from app.models.boq_quote import BoqAttachment, BoqBid, BoqInvitation, BoqQuote
from app.models.commodity_rate import CommodityRate
from app.models.deal import Deal
from app.models.audit_log import AuditLog
from app.models.settlement import SettlementEntry
from app.schemas.vendor import VendorDashboardCompositeResponse, StockUpdateRequest, VendorDealProposeRequest
from app.core.websocket import manager, EventType
from app.services import platform_settings as platform_settings_service
from app.services import promotion_service
from app.services import promotion_history
from app.services.payment_reconciliation import paise
from app.services.catalog_inventory import archive_product
from app.services import price_history
from app.services import stock_history
from app.services.inventory_integrity import ensure_available_stock_fits, ensure_sku_identity_change_safe
from app.services.settlement_payouts import statement

VENDOR_REJECTABLE_STATUSES = [OrderStatus.PENDING, OrderStatus.CONFIRMED, OrderStatus.PACKING]

VENDOR_PACK_STATUS_NAMES = ["packing", "ready_for_pickup"]


class VendorService:

    @staticmethod
    async def get_dashboard_composite(
        db: AsyncSession,
        merchant_id: str
    ) -> VendorDashboardCompositeResponse:
        merch_res = await db.execute(select(HardwareMerchant).where(HardwareMerchant.id == merchant_id))
        merchant = merch_res.scalars().first()

        order_res = await db.execute(
            select(Order).where(Order.merchant_id == merchant_id).order_by(desc(Order.created_at))
        )
        orders = order_res.scalars().all()

        prod_res = await db.execute(
            select(Product).where(Product.merchant_id == merchant_id)
        )
        products = prod_res.scalars().all()

        today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        today_rev = 0.0
        gross_sales = 0.0
        for o in orders:
            if o.status not in REVENUE_STATUSES:
                continue
            gross_sales += o.grand_total
            if o.created_at:
                order_date = o.created_at if o.created_at.tzinfo else o.created_at.replace(tzinfo=timezone.utc)
                if order_date >= today_start:
                    today_rev += o.grand_total

        commission_rate = await platform_settings_service.get_commission_rate(db)
        platform_fees = gross_sales * commission_rate
        net_settlements = gross_sales - platform_fees

        awaiting_action = sum(1 for o in orders if (o.status.value if hasattr(o.status, "value") else str(o.status)) == "confirmed")
        preparing = sum(1 for o in orders if (o.status.value if hasattr(o.status, "value") else str(o.status)) == "packing")
        ready_pickup = sum(1 for o in orders if (o.status.value if hasattr(o.status, "value") else str(o.status)) == "out_for_delivery")
        fulfilled = sum(1 for o in orders if (o.status.value if hasattr(o.status, "value") else str(o.status)) == "delivered")
        low_stock = sum(1 for p in products if p.stock_qty < 50)

        recent_orders_list = []
        for o in orders[:8]:
            items_res = await db.execute(select(OrderItem).where(OrderItem.order_id == o.id))
            items = items_res.scalars().all()
            recent_orders_list.append({
                "id": o.id,
                "orderId": o.id,
                "invoiceNumber": o.invoice_number,
                "grandTotal": o.grand_total,
                "totalAmount": o.grand_total,
                "itemsTotal": o.items_total,
                "status": o.status.value if hasattr(o.status, "value") else str(o.status),
                "deliveryAddress": o.delivery_address,
                "createdAt": o.created_at.isoformat() if o.created_at else datetime.now(timezone.utc).isoformat(),
                "weightKg": o.total_weight_kg,
                "itemsCount": len(items)
            })

        inventory_list = [
            {
                "id": p.id,
                "productId": p.id,
                "title": p.title,
                "category": p.category,
                "brand": p.brand,
                "price": p.price,
                "unit": p.unit,
                "stockQty": p.stock_qty,
                "weightKg": p.weight_kg,
                "isLowStock": p.stock_qty < 50
            } for p in products[:15]
        ]

        return VendorDashboardCompositeResponse(
            merchantId=merchant_id,
            storeName=merchant.name if merchant else "Hardware Depot",
            isOnline=merchant.is_online if merchant else True,
            verified=merchant.verified if merchant else True,
            walletBalance=merchant.wallet_balance if merchant else 145000.0,
            todayRevenue=round(today_rev, 2),
            grossSales=round(gross_sales, 2),
            platformFees=round(platform_fees, 2),
            netSettlementBalance=round(net_settlements, 2),
            ordersAwaitingActionCount=awaiting_action,
            ordersPreparingCount=preparing,
            ordersReadyPickupCount=ready_pickup,
            ordersFulfilledCount=fulfilled,
            lowStockCount=low_stock,
            recentOrders=recent_orders_list,
            inventoryOverview=inventory_list,
            quickStats={
                "fulfillmentRate": "99.4%",
                "avgPackingMinutes": 18,
                "rating": merchant.rating if merchant else 4.9,
                "reviewsCount": merchant.reviews_count if merchant else 240
            }
        )

    @staticmethod
    async def get_profile(db: AsyncSession, merchant_id: str) -> Optional[Dict[str, Any]]:
        res = await db.execute(select(HardwareMerchant).where(HardwareMerchant.id == merchant_id))
        m = res.scalars().first()
        if not m:
            return None
        return {
            "id": m.id,
            "name": m.name,
            "ownerName": m.owner_name,
            "phone": m.phone,
            "email": m.email,
            "address": m.address,
            "pincode": m.pincode,
            "verified": m.verified,
            "rating": m.rating,
            "reviewsCount": m.reviews_count,
            "distanceKm": m.distance_km,
            "deliveryEtaMinutes": m.delivery_eta_minutes,
            "minOrderValue": m.min_order_value,
            "mainCategory": m.main_category,
            "brands": m.brands or [],
            "isOnline": m.is_online,
            "gstin": m.gstin,
            "bankAccount": m.bank_account,
            "walletBalance": m.wallet_balance
        }

    @staticmethod
    async def update_profile(
        db: AsyncSession,
        merchant_id: str,
        data: Dict[str, Any],
        actor_id: str
    ) -> bool:
        res = await db.execute(select(HardwareMerchant).where(HardwareMerchant.id == merchant_id))
        merchant = res.scalars().first()
        if not merchant:
            return False

        for k, v in data.items():
            if v is not None and hasattr(merchant, k):
                setattr(merchant, k, v)

        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="merchant.vendor_profile_update",
            actor_id=actor_id,
            actor_role="vendor",
            target_type="merchant",
            target_id=merchant.id,
            changes=data,
            status="success"
        )
        db.add(audit_entry)
        await db.commit()
        return True

    @staticmethod
    async def toggle_online(db: AsyncSession, merchant_id: str, actor_id: str) -> bool:
        res = await db.execute(select(HardwareMerchant).where(HardwareMerchant.id == merchant_id).with_for_update())
        merchant = res.scalars().first()
        if not merchant:
            return False
        merchant.is_online = not merchant.is_online

        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="merchant.vendor_toggle_online",
            actor_id=actor_id,
            actor_role="vendor",
            target_type="merchant",
            target_id=merchant.id,
            changes={"isOnline": merchant.is_online},
            status="success"
        )
        db.add(audit_entry)
        await db.commit()
        return merchant.is_online

    @staticmethod
    async def get_orders(
        db: AsyncSession,
        merchant_id: str,
        status: Optional[str] = None,
        search: Optional[str] = None,
        page: int = 1,
        limit: int = 25
    ) -> Dict[str, Any]:
        res = await db.execute(
            select(Order).where(Order.merchant_id == merchant_id).order_by(desc(Order.created_at))
        )
        all_orders = res.scalars().all()

        filtered = []
        for o in all_orders:
            s_val = o.status.value if hasattr(o.status, "value") else str(o.status)
            if status and status != "all" and s_val != status:
                continue
            if search:
                term = search.lower()
                matches_id = term in o.id.lower()
                matches_inv = o.invoice_number and term in o.invoice_number.lower()
                matches_addr = term in o.delivery_address.lower()
                if not (matches_id or matches_inv or matches_addr):
                    continue
            filtered.append(o)

        total_count = len(filtered)
        start_idx = (page - 1) * limit
        paged = filtered[start_idx : start_idx + limit]

        out_items = []
        for o in paged:
            items_res = await db.execute(select(OrderItem).where(OrderItem.order_id == o.id))
            items = items_res.scalars().all()

            user_res = await db.execute(select(User).where(User.id == o.user_id))
            user = user_res.scalars().first()

            trip_res = await db.execute(select(DeliveryTrip).where(DeliveryTrip.order_id == o.id))
            trip = trip_res.scalars().first()

            out_items.append({
                "id": o.id,
                "invoiceNumber": o.invoice_number,
                "status": o.status.value if hasattr(o.status, "value") else str(o.status),
                "grandTotal": o.grand_total,
                "itemsTotal": o.items_total,
                "deliveryFee": o.delivery_fee,
                "gstAmount": o.gst_amount,
                "totalWeightKg": o.total_weight_kg,
                "vehicleRecommended": o.vehicle_recommended,
                "deliveryAddress": o.delivery_address,
                "pincode": o.pincode,
                "siteConstraints": o.site_constraints or {},
                "paymentMode": o.payment_mode,
                "paidAt": o.paid_at.isoformat() if o.paid_at else None,
                "createdAt": o.created_at.isoformat() if o.created_at else None,
                "buyer": {
                    "name": user.name if user else "Contractor",
                    "phone": user.phone if user else "N/A"
                },
                "trip": {
                    "status": trip.status.value if trip and hasattr(trip.status, "value") else (str(trip.status) if trip else "unassigned"),
                    "vehicleType": trip.vehicle_type if trip else None,
                    "vehicleReg": trip.vehicle_reg_number if trip else None
                } if trip else None,
                "items": [
                    {
                        "id": it.id,
                        "title": it.product_title,
                        "quantity": it.quantity,
                        "unit": it.unit,
                        "unitPrice": it.unit_price,
                        "subtotal": it.subtotal,
                        "weightKg": it.weight_kg
                    } for it in items
                ]
            })

        return {
            "orders": out_items,
            "totalCount": total_count,
            "page": page,
            "limit": limit
        }

    @staticmethod
    async def get_order_detail(
        db: AsyncSession,
        merchant_id: str,
        order_id: str
    ) -> Optional[Dict[str, Any]]:
        res = await db.execute(
            select(Order).where(Order.id == order_id, Order.merchant_id == merchant_id)
        )
        o = res.scalars().first()
        if not o:
            return None

        items_res = await db.execute(select(OrderItem).where(OrderItem.order_id == o.id))
        items = items_res.scalars().all()

        user_res = await db.execute(select(User).where(User.id == o.user_id))
        user = user_res.scalars().first()

        trip_res = await db.execute(select(DeliveryTrip).where(DeliveryTrip.order_id == o.id))
        trip = trip_res.scalars().first()

        driver = None
        if trip and trip.driver_id:
            driver_res = await db.execute(select(User).where(User.id == trip.driver_id))
            driver = driver_res.scalars().first()

        return {
            "id": o.id,
            "invoiceNumber": o.invoice_number,
            "status": o.status.value if hasattr(o.status, "value") else str(o.status),
            "grandTotal": o.grand_total,
            "itemsTotal": o.items_total,
            "deliveryFee": o.delivery_fee,
            "gstAmount": o.gst_amount,
            "totalWeightKg": o.total_weight_kg,
            "vehicleRecommended": o.vehicle_recommended,
            "deliveryAddress": o.delivery_address,
            "pincode": o.pincode,
            "siteConstraints": o.site_constraints or {},
            "paymentMode": o.payment_mode,
            "paymentId": o.payment_id,
            "paidAt": o.paid_at.isoformat() if o.paid_at else None,
            "createdAt": o.created_at.isoformat() if o.created_at else None,
            "buyer": {
                "name": user.name if user else "Contractor",
                "phone": user.phone if user else "N/A",
                "email": user.email if user else "N/A"
            },
            "trip": {
                "driverName": driver.name if driver else "Awaiting driver assignment",
                "driverPhone": driver.phone if driver else "N/A",
                "vehicleType": trip.vehicle_type if trip else o.vehicle_recommended,
                "vehicleReg": trip.vehicle_reg_number if trip else "Scheduled",
                "status": trip.status.value if trip and hasattr(trip.status, "value") else (str(trip.status) if trip else "unassigned")
            } if trip else None,
            "items": [
                {
                    "id": it.id,
                    "title": it.product_title,
                    "quantity": it.quantity,
                    "unit": it.unit,
                    "unitPrice": it.unit_price,
                    "subtotal": it.subtotal,
                    "weightKg": it.weight_kg
                } for it in items
            ]
        }

    @staticmethod
    async def pack_order(
        db: AsyncSession,
        merchant_id: str,
        order_id: str,
        actor_id: str
    ) -> bool:
        res = await db.execute(
            select(Order).where(Order.id == order_id, Order.merchant_id == merchant_id)
        )
        order = res.scalars().first()
        if not order:
            return False

        packed = await db.execute(update(Order).where(
            Order.id == order.id, Order.status == OrderStatus.CONFIRMED,
        ).values(status=OrderStatus.PACKING))
        if packed.rowcount != 1:
            await db.refresh(order)
            raise HTTPException(
                status_code=409,
                detail=f"Only confirmed orders can be packed. Current status: {order.status.value}"
            )

        record_order_update(db, order, 'packing')
        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="order.vendor_pack_and_ready",
            actor_id=actor_id,
            actor_role="vendor",
            target_type="order",
            target_id=order.id,
            changes={"newStatus": "packing", "packedAt": datetime.now(timezone.utc).isoformat()},
            status="success"
        )
        db.add(audit_entry)
        await db.commit()

        try:
            await manager.send_personal_message({
                "event": EventType.ORDER_STATUS_UPDATE,
                "data": {
                    "orderId": order.id,
                    "orderStatus": "packing",
                    "message": "Materials packed by merchant. Ready for commercial truck pickup."
                }
            }, order.user_id)
        except Exception:
            pass

        return True

    @staticmethod
    async def reject_order(
        db: AsyncSession,
        merchant_id: str,
        order_id: str,
        reason: str,
        actor_id: str
    ) -> bool:
        res = await db.execute(
            select(Order).where(Order.id == order_id, Order.merchant_id == merchant_id)
        )
        order = res.scalars().first()
        if not order:
            return False

        if order.status not in VENDOR_REJECTABLE_STATUSES:
            raise HTTPException(
                status_code=409,
                detail=f"Order cannot be rejected in status: {order.status.value}"
            )

        if order.payment_id:
            raise HTTPException(
                status_code=409,
                detail="Paid orders must be cancelled and refunded by an admin"
            )

        if not await order_cancellation.cancel_order(db, order, "cancelled_by_vendor"):
            raise HTTPException(status_code=409, detail="The order changed and could not be cancelled")

        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="order.vendor_reject_cancellation",
            actor_id=actor_id,
            actor_role="vendor",
            target_type="order",
            target_id=order.id,
            changes={"status": "cancelled", "reason": reason},
            status="success"
        )
        db.add(audit_entry)
        await db.commit()
        return True

    @staticmethod
    async def get_products(
        db: AsyncSession,
        merchant_id: str,
        category: Optional[str] = None,
        search: Optional[str] = None,
        page: int = 1,
        limit: int = 50
    ) -> Dict[str, Any]:
        res = await db.execute(
            select(Product).where(Product.merchant_id == merchant_id).order_by(Product.title)
        )
        merchant_prods = res.scalars().all()

        filtered = []
        for p in merchant_prods:
            if category and category != "all" and p.category.lower() != category.lower():
                continue
            if search:
                term = search.lower()
                matches_title = term in p.title.lower()
                matches_brand = term in p.brand.lower()
                matches_cat = term in p.category.lower()
                if not (matches_title or matches_brand or matches_cat):
                    continue
            filtered.append(p)

        total_count = len(filtered)
        start_idx = (page - 1) * limit
        paged = filtered[start_idx : start_idx + limit]

        reservations = await db.execute(select(OrderItem.product_id, func.sum(OrderItem.quantity)).join(
            Order, Order.id == OrderItem.order_id,
        ).where(
            Order.merchant_id == merchant_id,
            Order.status.in_((OrderStatus.PENDING, OrderStatus.CONFIRMED, OrderStatus.PACKING)),
            OrderItem.product_id.in_([product.id for product in paged]),
        ).group_by(OrderItem.product_id))
        reserved_by_product = dict(reservations.all())
        handled = select(DamagedStockAction.receipt_id, func.sum(DamagedStockAction.quantity).label('handled')).group_by(
            DamagedStockAction.receipt_id).subquery()
        damaged = await db.execute(select(ReturnReceipt.product_id,
            func.sum(ReturnReceipt.quantity - func.coalesce(handled.c.handled, 0))).outerjoin(
                handled, handled.c.receipt_id == ReturnReceipt.id).where(
                ReturnReceipt.merchant_id == merchant_id, ReturnReceipt.disposition == 'damaged',
                ReturnReceipt.product_id.in_([product.id for product in paged]),
            ).group_by(ReturnReceipt.product_id))
        damaged_by_product = dict(damaged.all())
        out_items = [
            {
                "id": p.id,
                "title": p.title,
                "category": p.category,
                "brand": p.brand,
                "price": p.price,
                "unit": p.unit,
                "moq": p.moq,
                "weightSpec": p.weight_spec,
                "image": p.image,
                "grade": p.grade,
                "gauge": p.gauge,
                "weightKg": p.weight_kg,
                "stockQty": p.stock_qty,
                "reservedQty": reserved_by_product.get(p.id, 0),
                "damagedReturnQty": damaged_by_product.get(p.id, 0),
                "isLowStock": p.stock_qty < 50,
                "status": p.status or "approved",
                "rejectionReason": p.rejection_reason
            } for p in paged
        ]

        return {
            "products": out_items,
            "totalCount": total_count,
            "page": page,
            "limit": limit
        }

    @staticmethod
    async def get_categories(db: AsyncSession) -> List[Dict[str, Any]]:
        res = await db.execute(select(MaterialCategory))
        categories = res.scalars().all()
        return [
            {
                "id": c.id,
                "title": c.title,
                "subtitle": c.subtitle,
                "iconName": c.icon_name,
                "colorBg": c.color_bg,
                "itemCount": c.item_count,
                "trendingBadge": c.trending_badge,
                "image": c.image,
                "subcategories": c.subcategories or [],
                "featuredBrands": c.featured_brands or []
            } for c in categories
        ]

    @staticmethod
    async def create_product(
        db: AsyncSession,
        merchant_id: str,
        data: Dict[str, Any],
        actor_id: str
    ) -> Dict[str, Any]:
        new_id = f"prod_{uuid.uuid4().hex[:8]}"
        prod = Product(
            id=new_id,
            title=data["title"],
            category=data["category"],
            brand=data["brand"],
            price=float(data["price"]),
            unit=data["unit"],
            moq=data.get("moq", 1),
            weight_spec=data.get("weight_spec", "Standard"),
            image=data["image"],
            grade=data.get("grade"),
            gauge=data.get("gauge"),
            weight_kg=float(data.get("weight_kg", 50.0)),
            stock_qty=int(data.get("stock_qty", 500)),
            merchant_id=merchant_id,
            status="pending",
            rejection_reason=None
        )
        db.add(prod)
        await db.flush()
        price_history.record_initial(db, prod, actor_id)
        stock_history.record(db, product_id=prod.id, merchant_id=prod.merchant_id, unit=prod.unit,
                             kind='initial', before=None, after=prod.stock_qty, actor_id=actor_id, actor_role='vendor')

        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="catalog.vendor_create_product",
            actor_id=actor_id,
            actor_role="vendor",
            target_type="product",
            target_id=new_id,
            changes=data,
            status="success"
        )
        db.add(audit_entry)
        await db.commit()
        return {"id": new_id, "title": prod.title}

    @staticmethod
    async def update_product(
        db: AsyncSession,
        merchant_id: str,
        product_id: str,
        data: Dict[str, Any],
        actor_id: str
    ) -> bool:
        await db.execute(update(Product).where(Product.id == product_id, Product.merchant_id == merchant_id).values(id=Product.id))
        prod = await VendorService._get_merchant_product(db, merchant_id, product_id)
        if not prod:
            return False

        await ensure_sku_identity_change_safe(db, prod, data)
        if data.get('stock_qty') is not None:
            await ensure_available_stock_fits(db, prod.id, data['stock_qty'])

        old_stock = prod.stock_qty
        identity_changed = data.get('unit') not in (None, prod.unit)

        if data.get("unit") not in (None, prod.unit):
            await promotion_history.withdraw_product_deals(db, prod.id, actor_id, 'product_changed')

        if data.get('price') is not None:
            await price_history.record_change(db, prod, data['price'], actor_id)
        for k, v in data.items():
            if v is not None and hasattr(prod, k):
                setattr(prod, k, v)

        if identity_changed or old_stock != prod.stock_qty:
            stock_history.record(db, product_id=prod.id, merchant_id=prod.merchant_id, unit=prod.unit,
                                 kind='identity_changed' if identity_changed else 'vendor_edit',
                                 before=None if identity_changed else old_stock, after=prod.stock_qty,
                                 actor_id=actor_id, actor_role='vendor')

        if prod.status == "rejected":
            prod.status = "pending"
            prod.rejection_reason = None

        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="catalog.vendor_update_product",
            actor_id=actor_id,
            actor_role="vendor",
            target_type="product",
            target_id=prod.id,
            changes=data,
            status="success"
        )
        db.add(audit_entry)
        await db.commit()
        return True

    @staticmethod
    async def delete_product(
        db: AsyncSession,
        merchant_id: str,
        product_id: str,
        actor_id: str
    ) -> bool:
        prod = await VendorService._get_merchant_product(db, merchant_id, product_id)
        if not prod:
            return False

        await archive_product(db, prod, actor_id)
        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="catalog.vendor_archive_product",
            actor_id=actor_id,
            actor_role="vendor",
            target_type="product",
            target_id=product_id,
            changes={"status": "archived"},
            status="success"
        )
        db.add(audit_entry)
        await db.commit()
        return True

    @staticmethod
    async def adjust_stock(
        db: AsyncSession,
        merchant_id: str,
        product_id: str,
        adjustment_qty: int,
        reason: str,
        actor_id: str
    ) -> Dict[str, Any]:
        await db.execute(update(Product).where(
            Product.id == product_id, Product.merchant_id == merchant_id,
        ).values(id=Product.id))
        prod = await VendorService._get_merchant_product(db, merchant_id, product_id)
        if not prod:
            raise ValueError("Product not found")

        old_qty = prod.stock_qty
        if old_qty is None:
            raise HTTPException(status_code=409, detail='Available stock is unknown. Set an explicit stock value before making an adjustment.')
        new_qty = old_qty + adjustment_qty
        await ensure_available_stock_fits(db, prod.id, new_qty)
        prod.stock_qty = new_qty
        stock_history.record(db, product_id=prod.id, merchant_id=merchant_id, unit=prod.unit,
                             kind='adjustment', before=old_qty, after=new_qty, reason=reason,
                             actor_id=actor_id, actor_role='vendor')

        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="inventory.vendor_stock_adjustment",
            actor_id=actor_id,
            actor_role="vendor",
            target_type="product",
            target_id=prod.id,
            changes={"oldQty": old_qty, "adjustment": adjustment_qty, "newQty": new_qty, "reason": reason},
            status="success"
        )
        db.add(audit_entry)
        await db.commit()
        return {"productId": prod.id, "oldQty": old_qty, "newQty": new_qty}

    @staticmethod
    async def update_stock(
        db: AsyncSession,
        merchant_id: str,
        req: StockUpdateRequest,
        actor_id: str
    ) -> bool:
        await db.execute(update(Product).where(
            Product.id == req.productId, Product.merchant_id == merchant_id,
        ).values(id=Product.id))
        prod = await VendorService._get_merchant_product(db, merchant_id, req.productId)
        if not prod:
            return False

        old_qty = prod.stock_qty
        old_price = prod.price
        await ensure_available_stock_fits(db, prod.id, req.newStockQty)
        prod.stock_qty = req.newStockQty
        stock_history.record(db, product_id=prod.id, merchant_id=merchant_id, unit=prod.unit,
                             kind='stock_count', before=old_qty, after=req.newStockQty, reason=req.reason,
                             actor_id=actor_id, actor_role='vendor')
        if req.newPrice is not None:
            await price_history.record_change(db, prod, req.newPrice, actor_id)
            prod.price = req.newPrice

        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="inventory.vendor_stock_reconciliation",
            actor_id=actor_id,
            actor_role="vendor",
            target_type="product",
            target_id=prod.id,
            changes={
                "oldQty": old_qty,
                "newQty": req.newStockQty,
                "oldPrice": old_price,
                "newPrice": prod.price,
                "reason": req.reason
            },
            status="success"
        )
        db.add(audit_entry)
        await db.commit()
        return True

    @staticmethod
    async def _get_merchant_product(
        db: AsyncSession,
        merchant_id: str,
        product_id: str
    ) -> Optional[Product]:
        """Load a product only if it belongs to the given merchant."""
        res = await db.execute(
            select(Product).where(Product.id == product_id, Product.merchant_id == merchant_id)
        )
        return res.scalars().first()

    @staticmethod
    async def update_order_status(
        db: AsyncSession,
        order_id: str,
        status_name: str,
        merchant_id: str
    ) -> bool:
        res = await db.execute(select(Order).where(Order.id == order_id, Order.merchant_id == merchant_id))
        order = res.scalars().first()
        if not order:
            return False

        target_name = status_name.lower()
        if target_name not in VENDOR_PACK_STATUS_NAMES:
            raise HTTPException(status_code=400, detail=f"Unsupported vendor status: {status_name}")
        packed = await db.execute(update(Order).where(
            Order.id == order.id, Order.status == OrderStatus.CONFIRMED,
        ).values(status=OrderStatus.PACKING))
        if packed.rowcount != 1:
            await db.refresh(order)
            raise HTTPException(
                status_code=409,
                detail=f"Only confirmed orders can be packed. Current status: {order.status.value}"
            )
        target_status = OrderStatus.PACKING
        record_order_update(db, order, 'packing')
        await db.commit()

        try:
            await manager.send_personal_message({
                "event": EventType.ORDER_STATUS_UPDATE,
                "data": {
                    "orderId": order.id,
                    "orderStatus": target_status.value if hasattr(target_status, "value") else str(target_status),
                    "message": f"Merchant updated order status to {status_name}"
                }
            }, order.user_id)
        except Exception:
            pass

        return True

    @staticmethod
    async def get_boq_quotes(db: AsyncSession, merchant_id: str) -> List[Dict[str, Any]]:
        res = await db.execute(select(BoqQuote).join(BoqInvitation, BoqInvitation.quote_id == BoqQuote.id).where(
            BoqInvitation.merchant_id == merchant_id,
        ).order_by(desc(BoqQuote.created_at)))
        quotes = res.scalars().all()
        quote_ids = [quote.id for quote in quotes]
        with_attachment = set(await db.scalars(select(BoqAttachment.quote_id).where(BoqAttachment.quote_id.in_(quote_ids))))
        own_bids = await db.scalars(select(BoqBid).where(
            BoqBid.merchant_id == merchant_id, BoqBid.quote_id.in_(quote_ids),
        ).order_by(desc(BoqBid.created_at), desc(BoqBid.id)))
        latest = {}
        for bid in own_bids:
            latest.setdefault(bid.quote_id, bid)
        return [
            {
                "id": q.id,
                "projectName": q.project_name,
                "deliveryPincode": q.delivery_pincode,
                "rawMaterialsText": q.raw_materials_text,
                "hasAttachment": q.id in with_attachment,
                "estimatedTotal": latest[q.id].amount_paise / 100 if q.id in latest else None,
                "notes": latest[q.id].notes if q.id in latest else None,
                "detailedTerms": latest[q.id].detailed_terms if q.id in latest else None,
                "validUntil": utc_value(latest[q.id].valid_until).isoformat() if q.id in latest and latest[q.id].valid_until else None,
                "validityStatus": bid_validity(latest[q.id].valid_until) if q.id in latest else None,
                "status": "quoted" if q.id in latest else "under_review",
                "accepted": bool(q.id in latest and q.accepted_bid_id == latest[q.id].id),
                "openForBids": q.status in ("under_review", "quoted"),
                "createdAt": q.created_at.isoformat() if q.created_at else None
            } for q in quotes
        ]

    @staticmethod
    async def submit_boq_quote(
        db: AsyncSession,
        merchant_id: str,
        quote_id: str,
        estimated_total: float,
        notes: Optional[str],
        actor_id: str,
        valid_for_days: int,
        detailed_terms: Optional[dict] = None,
    ) -> bool:
        if isinstance(valid_for_days, bool) or not isinstance(valid_for_days, int) or not 1 <= valid_for_days <= 30:
            raise HTTPException(status_code=422, detail="Quote validity must be between 1 and 30 days")
        res = await db.execute(select(BoqQuote).join(BoqInvitation, BoqInvitation.quote_id == BoqQuote.id).where(
            BoqQuote.id == quote_id, BoqInvitation.merchant_id == merchant_id,
        ).with_for_update(of=BoqQuote))
        quote = res.scalars().first()
        if not quote:
            return False

        updated = await db.execute(update(BoqQuote).where(
            BoqQuote.id == quote_id, BoqQuote.status.in_(("under_review", "quoted")),
        ).values(status="quoted"))
        if updated.rowcount != 1:
            raise HTTPException(status_code=409, detail="This request is closed for new bids")
        valid_until = datetime.now(timezone.utc) + timedelta(days=valid_for_days)
        db.add(BoqBid(id=uuid.uuid4().hex, quote_id=quote_id, merchant_id=merchant_id,
                      amount_paise=paise(estimated_total), notes=notes, valid_until=valid_until,
                      detailed_terms=detailed_terms))

        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="boq.vendor_quote_submission",
            actor_id=actor_id,
            actor_role="vendor",
            target_type="boq_quote",
            target_id=quote.id,
            changes={"estimatedTotal": estimated_total, "notes": notes, "validUntil": valid_until.isoformat()},
            status="success"
        )
        db.add(audit_entry)
        await db.commit()
        return True

    @staticmethod
    async def get_commodity_rates(db: AsyncSession) -> List[Dict[str, Any]]:
        res = await db.execute(select(CommodityRate))
        rates = res.scalars().all()
        return [
            {
                "id": r.id,
                "material": r.material_name,
                "unit": r.unit,
                "rate": r.wholesale_rate,
                "prevRate": r.prev_rate,
                "trend": r.trend,
                "changePercent": r.change_percent,
                "lastUpdated": r.last_updated
            } for r in rates
        ]

    @staticmethod
    async def get_deals(db: AsyncSession, merchant_id: str) -> List[Dict[str, Any]]:
        rows = (await db.execute(
            select(Deal, Product).join(Product, Deal.product_id == Product.id)
            .where(Product.merchant_id == merchant_id)
            .order_by(Deal.created_at.desc(), Deal.id)
        )).all()
        active_ids = {
            deal.id for deal, _ in await promotion_service.get_active_promotions(
                db, [product.id for _, product in rows]
            )
        }
        return [
            {**promotion_service.serialize_promotion(deal, product), "active": deal.id in active_ids}
            for deal, product in rows
        ]

    @staticmethod
    async def propose_deal(
        db: AsyncSession,
        merchant_id: str,
        req: VendorDealProposeRequest,
        actor_id: str
    ) -> bool:
        product = await promotion_service.get_promotion_product(db, req.productId, merchant_id)
        new_deal = Deal(
            id=f"deal_{uuid.uuid4().hex[:8]}",
            badge="Merchant Deal",
            status="pending"
        )
        promotion_service.set_promotion_terms(new_deal, product, req.dealRate, req.minQuantity, req.expiresAt)
        db.add(new_deal)
        promotion_history.record(db, new_deal, actor_id, 'proposed')

        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="promotions.vendor_deal_propose",
            actor_id=actor_id,
            actor_role="vendor",
            target_type="deal",
            target_id=new_deal.id,
            changes=req.model_dump(mode="json"),
            status="success"
        )
        db.add(audit_entry)
        await db.commit()
        return True

    @staticmethod
    async def get_settlements(db: AsyncSession, merchant_id: str, page: int = 1) -> Dict[str, Any]:
        ledger = await statement(db, "vendor", merchant_id, page)
        orders = list(await db.scalars(select(Order).where(Order.merchant_id == merchant_id).order_by(
            Order.created_at.desc(), Order.id,
        ).offset((page - 1) * 20).limit(20)))
        booked = {row.order_id: (int(row.commission), int(row.vendor)) for row in (await db.execute(select(
            SettlementEntry.order_id, func.sum(SettlementEntry.commission_paise).label("commission"),
            func.sum(SettlementEntry.vendor_paise).label("vendor"),
        ).where(SettlementEntry.order_id.in_([order.id for order in orders])).group_by(SettlementEntry.order_id)))}
        return {
            **ledger, "merchantId": merchant_id, "netSettlement": ledger["earnedPaise"] / 100,
            "walletBalance": ledger["balancePaise"] / 100,
            "platformFees": ledger["commissionPaise"] / 100,
            "grossSales": (ledger["earnedPaise"] + ledger["commissionPaise"]) / 100,
            "transactions": [{
                "orderId": order.id, "invoiceNumber": order.invoice_number, "grandTotal": order.grand_total,
                "platformFee": booked.get(order.id, (0, 0))[0] / 100, "netSettlement": booked.get(order.id, (0, 0))[1] / 100,
                "paymentMode": order.payment_mode, "paymentId": order.payment_id, "status": order.status.value,
                "paidAt": order.paid_at, "createdAt": order.created_at,
            } for order in orders],
        }

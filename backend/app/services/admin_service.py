from datetime import datetime, timezone
import logging
import uuid
import re
from typing import Optional, List, Dict, Any
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, func, update
from app.models.merchant import HardwareMerchant
from app.models.user import User, UserRole
from app.models.order import Order, OrderItem, OrderStatus, REVENUE_STATUSES
from app.models.product import Product
from app.models.category import MaterialCategory
from app.models.delivery import DeliveryTrip, TripStatus
from app.models.boq_quote import BoqAttachment, BoqQuote
from app.models.deal import Deal
from app.models.commodity_rate import CommodityRate
from app.models.audit_log import AuditLog
from app.models.platform import Dispute
from app.models.return_receipt import ReturnReceipt
from app.models.damaged_stock_action import DamagedStockAction
from app.core.config import settings as app_config
from app.services import platform_settings as platform_settings_service
from app.services import promotion_service
from app.services import promotion_history
from app.services import order_cancellation
from app.services.onboarding_documents import document_kinds, merchant_proofs
from app.schemas.admin import AdminDealSaveRequest, AdminOverviewCompositeResponse
from app.services.payment_reconciliation import paise, refund_order
from app.services.cash_reconciliation import COD_PAYMENT_MODE, cash_summary, cash_totals_for_orders
from app.services.catalog_inventory import archive_product
from app.services import price_history
from app.services import stock_history
from app.services.inventory_integrity import ensure_available_stock_fits, ensure_sku_identity_change_safe
from app.services.buyer_notifications import record_order_update
from app.models.payment import PaymentRefund
from app.models.dispatch import DispatchOffer
from app.services.dispatch_service import driver_capacity_tons, required_tons
from app.models.settlement import SettlementEntry
from app.services.notification_service import notification_service

logger = logging.getLogger(__name__)

# Process start time, used to report real uptime on the admin overview.
PROCESS_STARTED_AT = datetime.now(timezone.utc)


def _format_uptime() -> str:
    elapsed = datetime.now(timezone.utc) - PROCESS_STARTED_AT
    days, remainder = divmod(int(elapsed.total_seconds()), 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes = remainder // 60
    return f"{days}d {hours}h {minutes}m"


class AdminService:

    @staticmethod
    async def get_overview_composite(db: AsyncSession) -> AdminOverviewCompositeResponse:
        merch_res = await db.execute(select(HardwareMerchant))
        merchants = merch_res.scalars().all()

        users_res = await db.execute(select(User))
        users = users_res.scalars().all()

        order_res = await db.execute(select(Order).order_by(desc(Order.created_at)))
        orders = order_res.scalars().all()

        rates_res = await db.execute(select(CommodityRate))
        rates = rates_res.scalars().all()

        prod_res = await db.execute(select(Product))
        products = prod_res.scalars().all()

        boq_res = await db.execute(select(BoqQuote))
        boqs = boq_res.scalars().all()

        total_gmv = sum(o.grand_total for o in orders if o.status in REVENUE_STATUSES)
        platform_cfg = await platform_settings_service.get_platform_settings(db)
        commission_rate = platform_cfg["platformCommissionPercent"] / 100.0
        platform_revenue = total_gmv * commission_rate
        net_settlements = total_gmv - platform_revenue

        # Tonnage that left the stores today: orders on the road or delivered, updated since midnight.
        day_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        dispatched_today_kg = 0.0
        for o in orders:
            if o.status not in (OrderStatus.OUT_FOR_DELIVERY, OrderStatus.DELIVERED) or not o.updated_at:
                continue
            changed_at = o.updated_at if o.updated_at.tzinfo else o.updated_at.replace(tzinfo=timezone.utc)
            if changed_at >= day_start:
                dispatched_today_kg += o.total_weight_kg or 0.0
        total_tonnage = dispatched_today_kg / 1000.0

        # Material sales and weight per category, from the order line items of orders that count as sales.
        category_titles = {
            c.id: c.title for c in (await db.execute(select(MaterialCategory))).scalars().all()
        }
        breakdown_rows = (await db.execute(
            select(
                Product.category,
                func.sum(OrderItem.subtotal),
                func.sum(OrderItem.weight_kg * OrderItem.quantity),
            )
            .join(Product, Product.id == OrderItem.product_id)
            .join(Order, Order.id == OrderItem.order_id)
            .where(Order.status.in_(REVENUE_STATUSES))
            .group_by(Product.category)
        )).all()
        category_sales_total = sum(row[1] or 0.0 for row in breakdown_rows)
        category_breakdown = sorted(
            (
                {
                    "categoryId": category_id,
                    "name": category_titles.get(category_id, category_id),
                    "gmv": round(sales or 0.0, 2),
                    "share": round((sales or 0.0) / category_sales_total * 100, 1) if category_sales_total else 0.0,
                    "platformFee": round((sales or 0.0) * commission_rate, 2),
                    "tonnage": round((weight_kg or 0.0) / 1000.0, 2),
                }
                for category_id, sales, weight_kg in breakdown_rows
            ),
            key=lambda row: row["gmv"],
            reverse=True,
        )

        orders_by_status = {
            "pending": 0,
            "confirmed": 0,
            "packing": 0,
            "out_for_delivery": 0,
            "delivered": 0,
            "cancelled": 0,
            "refunded": 0
        }
        failed_payments = 0
        for o in orders:
            status_val = o.status.value if hasattr(o.status, "value") else str(o.status)
            if status_val in orders_by_status:
                orders_by_status[status_val] += 1
            if status_val == "cancelled" or (o.payment_mode == "Razorpay UPI / Online" and not o.payment_id and status_val == "pending"):
                failed_payments += 1

        verified_merchants = sum(1 for m in merchants if m.verified)
        pending_merchants = sum(1 for m in merchants if not m.verified)
        online_merchants = sum(1 for m in merchants if m.is_online)

        drivers = [u for u in users if u.role == UserRole.DRIVER or getattr(u.role, "value", None) == "driver"]
        active_drivers = sum(1 for d in drivers if d.is_active)

        low_stock_count = sum(1 for p in products if p.stock_qty < 100)
        pending_boqs = sum(1 for b in boqs if b.status in ["under_review", "pending"])

        merchant_list = [
            {
                "id": m.id,
                "name": m.name,
                "ownerName": m.owner_name,
                "phone": m.phone,
                "email": m.email,
                "address": m.address,
                "verified": m.verified,
                "rating": m.rating,
                "walletBalance": m.wallet_balance,
                "isOnline": m.is_online,
                "pincode": m.pincode,
                "gstin": m.gstin
            } for m in merchants
        ]

        rate_list = [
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

        recent_orders_list = [
            {
                "orderId": o.id,
                "userId": o.user_id,
                "merchantId": o.merchant_id,
                "invoiceNumber": o.invoice_number,
                "grandTotal": o.grand_total,
                "itemsTotal": o.items_total,
                "deliveryFee": o.delivery_fee,
                "gstAmount": o.gst_amount,
                "paymentMode": o.payment_mode,
                "paymentId": o.payment_id,
                "status": o.status.value if hasattr(o.status, "value") else str(o.status),
                "deliveryAddress": o.delivery_address,
                "pincode": o.pincode,
                "createdAt": o.created_at.isoformat() if o.created_at else None
            } for o in orders[:10]
        ]

        return AdminOverviewCompositeResponse(
            totalGmv=round(total_gmv, 2),
            platformRevenue=round(platform_revenue, 2),
            netSettlements=round(net_settlements, 2),
            totalOrders=len(orders),
            ordersByStatus=orders_by_status,
            merchantsStats={
                "total": len(merchants),
                "verified": verified_merchants,
                "pending": pending_merchants,
                "online": online_merchants
            },
            driversStats={
                "total": len(drivers),
                "active": active_drivers
            },
            productsCount=len(products),
            lowStockCount=low_stock_count,
            pendingBoqQuotes=pending_boqs,
            todaysTonnageDispatched=round(total_tonnage, 2),
            categoryBreakdown=category_breakdown,
            recentOrders=recent_orders_list,
            merchantRoster=merchant_list,
            liveCommodityRates=rate_list,
            systemHealth={
                "dbStatus": "Operational (SQLAlchemy 2.0 Async Pool)",
                "activeRadius": f"{platform_cfg['serviceRadiusKm']} KM dispatch radius",
                "commissionPercent": platform_cfg["platformCommissionPercent"],
                "uptime": _format_uptime(),
                "autoDispatch": "Active" if platform_cfg["autoDispatchEnabled"] else "Disabled",
                "mode": app_config.ENVIRONMENT.capitalize()
            },
            failedPaymentsCount=failed_payments
        )

    @staticmethod
    async def get_orders(
        db: AsyncSession,
        status: Optional[str] = None,
        search: Optional[str] = None,
        page: int = 1,
        limit: int = 25
    ) -> Dict[str, Any]:
        query = select(Order).order_by(desc(Order.created_at))
        res = await db.execute(query)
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
        paged_orders = filtered[start_idx : start_idx + limit]

        out_items = []
        for o in paged_orders:
            items_res = await db.execute(select(OrderItem).where(OrderItem.order_id == o.id))
            items = items_res.scalars().all()

            trip_res = await db.execute(select(DeliveryTrip).where(DeliveryTrip.order_id == o.id))
            trip = trip_res.scalars().first()

            merch_res = await db.execute(select(HardwareMerchant).where(HardwareMerchant.id == o.merchant_id))
            merchant = merch_res.scalars().first()

            user_res = await db.execute(select(User).where(User.id == o.user_id))
            user = user_res.scalars().first()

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
                "paymentMode": o.payment_mode,
                "paymentId": o.payment_id,
                "paymentOrderId": o.payment_order_id,
                "paidAt": o.paid_at.isoformat() if o.paid_at else None,
                "createdAt": o.created_at.isoformat() if o.created_at else None,
                "buyer": {
                    "id": user.id if user else o.user_id,
                    "name": user.name if user else "Buyer",
                    "phone": user.phone if user else "N/A",
                    "email": user.email if user else "N/A"
                },
                "merchant": {
                    "id": merchant.id if merchant else o.merchant_id,
                    "name": merchant.name if merchant else "Hardware Store",
                    "phone": merchant.phone if merchant else "N/A",
                    "address": merchant.address if merchant else "N/A"
                },
                "trip": {
                    "id": trip.id if trip else None,
                    "driverId": trip.driver_id if trip else None,
                    "status": trip.status.value if trip and hasattr(trip.status, "value") else (str(trip.status) if trip else None),
                    "vehicleType": trip.vehicle_type if trip else None,
                    "vehicleReg": trip.vehicle_reg_number if trip else None
                } if trip else None,
                "items": [
                    {
                        "id": i.id,
                        "title": i.product_title,
                        "quantity": i.quantity,
                        "unit": i.unit,
                        "unitPrice": i.unit_price,
                        "subtotal": i.subtotal,
                        "weightKg": i.weight_kg
                    } for i in items
                ]
            })

        return {
            "orders": out_items,
            "totalCount": total_count,
            "page": page,
            "limit": limit
        }

    @staticmethod
    async def get_order_detail(db: AsyncSession, order_id: str) -> Optional[Dict[str, Any]]:
        res = await db.execute(select(Order).where(Order.id == order_id))
        order = res.scalars().first()
        if not order:
            return None

        items_res = await db.execute(select(OrderItem).where(OrderItem.order_id == order.id))
        items = items_res.scalars().all()

        trip_res = await db.execute(select(DeliveryTrip).where(DeliveryTrip.order_id == order.id))
        trip = trip_res.scalars().first()

        merch_res = await db.execute(select(HardwareMerchant).where(HardwareMerchant.id == order.merchant_id))
        merchant = merch_res.scalars().first()

        user_res = await db.execute(select(User).where(User.id == order.user_id))
        user = user_res.scalars().first()

        driver = None
        if trip and trip.driver_id:
            driver_res = await db.execute(select(User).where(User.id == trip.driver_id))
            driver = driver_res.scalars().first()

        return {
            "id": order.id,
            "invoiceNumber": order.invoice_number,
            "status": order.status.value if hasattr(order.status, "value") else str(order.status),
            "grandTotal": order.grand_total,
            "itemsTotal": order.items_total,
            "deliveryFee": order.delivery_fee,
            "gstAmount": order.gst_amount,
            "totalWeightKg": order.total_weight_kg,
            "vehicleRecommended": order.vehicle_recommended,
            "deliveryAddress": order.delivery_address,
            "pincode": order.pincode,
            "siteConstraints": order.site_constraints,
            "paymentMode": order.payment_mode,
            "paymentId": order.payment_id,
            "paymentOrderId": order.payment_order_id,
            "paidAt": order.paid_at.isoformat() if order.paid_at else None,
            "createdAt": order.created_at.isoformat() if order.created_at else None,
            "updatedAt": order.updated_at.isoformat() if order.updated_at else None,
            "buyer": {
                "id": user.id if user else order.user_id,
                "name": user.name if user else "Buyer",
                "phone": user.phone if user else "N/A",
                "email": user.email if user else "N/A"
            },
            "merchant": {
                "id": merchant.id if merchant else order.merchant_id,
                "name": merchant.name if merchant else "Hardware Store",
                "ownerName": merchant.owner_name if merchant else "N/A",
                "phone": merchant.phone if merchant else "N/A",
                "address": merchant.address if merchant else "N/A",
                "gstin": merchant.gstin if merchant else "N/A"
            },
            "trip": {
                "id": trip.id if trip else None,
                "driverId": trip.driver_id if trip else None,
                "driverName": driver.name if driver else "Unassigned",
                "driverPhone": driver.phone if driver else "N/A",
                "status": trip.status.value if trip and hasattr(trip.status, "value") else (str(trip.status) if trip else None),
                "vehicleType": trip.vehicle_type if trip else None,
                "vehicleReg": trip.vehicle_reg_number if trip else None,
                "tripFare": trip.trip_fare if trip else 0.0,
                "currentGps": trip.current_gps if trip else None
            } if trip else None,
            "items": [
                {
                    "id": i.id,
                    "productId": i.product_id,
                    "title": i.product_title,
                    "quantity": i.quantity,
                    "unit": i.unit,
                    "unitPrice": i.unit_price,
                    "subtotal": i.subtotal,
                    "weightKg": i.weight_kg
                } for i in items
            ]
        }

    @staticmethod
    async def update_order_status(
        db: AsyncSession,
        order_id: str,
        new_status_str: str,
        reason: Optional[str],
        admin_id: str
    ) -> bool:
        res = await db.execute(select(Order).where(Order.id == order_id).with_for_update())
        order = res.scalars().first()
        if not order:
            return False

        try:
            valid_status = OrderStatus(new_status_str.lower())
        except ValueError:
            return False

        old_status = order.status.value if hasattr(order.status, "value") else str(order.status)
        if valid_status == OrderStatus.CANCELLED:
            if not await order_cancellation.cancel_order(db, order, "cancelled_by_admin"):
                raise HTTPException(status_code=409, detail="This order cannot be cancelled here. Paid orders require a refund.")
        elif valid_status != order.status:
            if order.status in (OrderStatus.CANCELLED, OrderStatus.REFUNDED, OrderStatus.DELIVERED):
                raise HTTPException(status_code=409, detail="This order is closed")
            if order.status != OrderStatus.CONFIRMED or valid_status != OrderStatus.PACKING:
                raise HTTPException(status_code=409, detail="Use the payment, dispatch, or delivery verification workflow for this status")
            changed = await db.execute(update(Order).where(Order.id == order.id, Order.status == OrderStatus.CONFIRMED)
                                       .values(status=OrderStatus.PACKING))
            if changed.rowcount != 1:
                raise HTTPException(status_code=409, detail="The order status changed. Reload this order.")
            record_order_update(db, order, 'packing')

        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="order.admin_status_update",
            actor_id=admin_id,
            actor_role="admin",
            target_type="order",
            target_id=order.id,
            changes={"oldStatus": old_status, "newStatus": valid_status.value, "reason": reason},
            status="success"
        )
        db.add(audit_entry)
        await db.commit()
        return True

    @staticmethod
    async def reassign_order_driver(
        db: AsyncSession,
        order_id: str,
        driver_id: str,
        reason: Optional[str],
        admin_id: str
    ) -> bool:
        driver_res = await db.execute(select(User).where(User.id == driver_id).with_for_update())
        driver = driver_res.scalars().first()
        if not driver or driver.role != UserRole.DRIVER or not driver.is_active or not driver.is_verified or not driver.is_online:
            return False

        order = await db.get(Order, order_id, with_for_update=True)
        if not order or order.status not in (OrderStatus.CONFIRMED, OrderStatus.PACKING):
            raise HTTPException(status_code=409, detail="This order is not available for reassignment")
        pending_refund = await db.scalar(select(PaymentRefund.id).where(
            PaymentRefund.order_id == order.id, PaymentRefund.status.in_(("submitting", "pending")),
        ).limit(1))
        if pending_refund:
            raise HTTPException(status_code=409, detail="This order is awaiting a refund decision")
        trip_res = await db.execute(select(DeliveryTrip).where(DeliveryTrip.order_id == order_id))
        trip = trip_res.scalars().first()
        if not trip or trip.status not in (TripStatus.UNASSIGNED, TripStatus.ASSIGNED, TripStatus.ACCEPTED):
            return False

        busy = await db.scalar(select(DeliveryTrip.id).where(
            DeliveryTrip.driver_id == driver_id, DeliveryTrip.id != trip.id,
            DeliveryTrip.status.in_((TripStatus.ASSIGNED, TripStatus.ACCEPTED, TripStatus.ARRIVED_AT_STORE,
                                     TripStatus.LOADED, TripStatus.IN_TRANSIT, TripStatus.ARRIVED_AT_SITE)),
        ).limit(1))
        if busy:
            raise HTTPException(status_code=409, detail="Driver already has an active trip")
        capacity = driver_capacity_tons(driver)
        if capacity is None or capacity < required_tons(trip):
            raise HTTPException(status_code=409, detail="Driver vehicle capacity is insufficient for this trip")

        old_driver_id = trip.driver_id
        trip.driver_id = driver.id
        trip.vehicle_type = driver.vehicle_type or trip.vehicle_type
        trip.vehicle_reg_number = driver.vehicle_reg_number
        trip.status = TripStatus.ASSIGNED
        trip.dispatch_status = "assigned"
        await db.execute(update(DispatchOffer).where(
            DispatchOffer.trip_id == trip.id, DispatchOffer.status == "offered",
        ).values(status="cancelled", responded_at=datetime.now(timezone.utc)))

        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="dispatch.admin_reassign_driver",
            actor_id=admin_id,
            actor_role="admin",
            target_type="delivery_trip",
            target_id=trip.id,
            changes={"oldDriverId": old_driver_id, "newDriverId": driver.id, "reason": reason},
            status="success"
        )
        db.add(audit_entry)
        await db.commit()
        return True

    @staticmethod
    async def get_merchants(
        db: AsyncSession,
        status: Optional[str] = None,
        search: Optional[str] = None,
        page: int = 1,
        limit: int = 25
    ) -> Dict[str, Any]:
        query = select(HardwareMerchant).order_by(HardwareMerchant.name)
        res = await db.execute(query)
        merchants = res.scalars().all()

        total_all = len(merchants)
        total_verified = sum(1 for m in merchants if m.verified)
        total_pending = sum(1 for m in merchants if not m.verified)
        total_online = sum(1 for m in merchants if m.is_online)
        stats = {
            "total": total_all,
            "verified": total_verified,
            "pending": total_pending,
            "online": total_online
        }

        filtered = []
        for m in merchants:
            if status == "verified" and not m.verified:
                continue
            if status == "pending" and m.verified:
                continue
            if status == "online" and not m.is_online:
                continue
            if status == "offline" and m.is_online:
                continue
            if search:
                term = search.lower()
                matches_name = term in m.name.lower()
                matches_owner = term in m.owner_name.lower()
                matches_phone = term in m.phone.lower()
                matches_gst = m.gstin and term in m.gstin.lower()
                if not (matches_name or matches_owner or matches_phone or matches_gst):
                    continue
            filtered.append(m)

        total_count = len(filtered)
        start_idx = (page - 1) * limit
        paged = filtered[start_idx : start_idx + limit]

        out_merchants = []
        for m in paged:
            prod_count_res = await db.execute(select(Product).where(Product.merchant_id == m.id))
            prod_count = len(prod_count_res.scalars().all())

            order_count_res = await db.execute(select(Order).where(Order.merchant_id == m.id))
            orders = order_count_res.scalars().all()
            revenue = sum(o.grand_total for o in orders if o.status == OrderStatus.DELIVERED)

            user_res = await db.execute(select(User).where(User.merchant_id == m.id))
            user = user_res.scalars().first()

            out_merchants.append({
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
                "brands": m.brands,
                "isOnline": m.is_online,
                "gstin": m.gstin,
                "panNumber": m.pan_number,
                "tradeLicense": m.trade_license,
                "walletBalance": m.wallet_balance,
                "productsCount": prod_count,
                "ordersCount": len(orders),
                "totalDeliveredRevenue": round(revenue, 2),
                "createdAt": m.created_at.isoformat() if m.created_at else None,
                "user": {
                    "id": user.id,
                    "name": user.name,
                    "email": user.email,
                    "phone": user.phone,
                    "isVerified": user.is_verified,
                    "isActive": user.is_active,
                    "createdAt": user.created_at.isoformat() if user.created_at else None
                } if user else None
            })

        return {
            "merchants": out_merchants,
            "totalCount": total_count,
            "stats": stats,
            "page": page,
            "limit": limit
        }

    @staticmethod
    async def get_merchant_detail(db: AsyncSession, merchant_id: str) -> Optional[Dict[str, Any]]:
        res = await db.execute(select(HardwareMerchant).where(HardwareMerchant.id == merchant_id))
        m = res.scalars().first()
        if not m:
            return None

        prod_res = await db.execute(select(Product).where(Product.merchant_id == m.id))
        products = prod_res.scalars().all()

        order_res = await db.execute(select(Order).where(Order.merchant_id == m.id).order_by(desc(Order.created_at)))
        orders = order_res.scalars().all()

        user_res = await db.execute(select(User).where(User.merchant_id == m.id))
        user = user_res.scalars().first()
        proofs = merchant_proofs(m, user)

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
            "brands": m.brands,
            "isOnline": m.is_online,
            "gstin": m.gstin,
            "panNumber": m.pan_number,
            "tradeLicense": m.trade_license,
            "proofKinds": document_kinds(proofs),
            "bankAccount": f"•••• {m.bank_account[-4:]}" if m.bank_account else None,
            "walletBalance": m.wallet_balance,
            "createdAt": m.created_at.isoformat() if m.created_at else None,
            "user": {
                "id": user.id,
                "name": user.name,
                "email": user.email,
                "phone": user.phone,
                "isVerified": user.is_verified,
                "isActive": user.is_active,
                "createdAt": user.created_at.isoformat() if user.created_at else None
            } if user else None,
            "products": [
                {
                    "id": p.id,
                    "title": p.title,
                    "category": p.category,
                    "brand": p.brand,
                    "price": p.price,
                    "unit": p.unit,
                    "stockQty": p.stock_qty
                } for p in products
            ],
            "recentOrders": [
                {
                    "id": o.id,
                    "invoiceNumber": o.invoice_number,
                    "grandTotal": o.grand_total,
                    "status": o.status.value if hasattr(o.status, "value") else str(o.status),
                    "createdAt": o.created_at.isoformat() if o.created_at else None
                } for o in orders[:5]
            ]
        }

    @staticmethod
    async def verify_merchant(
        db: AsyncSession,
        merchant_id: str,
        verified: bool,
        is_online: bool,
        reason: Optional[str],
        admin_id: str
    ) -> bool:
        res = await db.execute(select(HardwareMerchant).where(HardwareMerchant.id == merchant_id))
        merchant = res.scalars().first()
        if not merchant:
            return False

        old_state = {"verified": merchant.verified, "is_online": merchant.is_online}
        merchant.verified = verified
        merchant.is_online = is_online

        vendor_res = await db.execute(select(User).where(User.merchant_id == merchant.id, User.role == UserRole.VENDOR))
        for vendor_user in vendor_res.scalars().all():
            vendor_user.is_verified = verified

        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="merchant.admin_verification_update",
            actor_id=admin_id,
            actor_role="admin",
            target_type="merchant",
            target_id=merchant.id,
            changes={"old": old_state, "new": {"verified": verified, "is_online": is_online}, "reason": reason},
            status="success"
        )
        db.add(audit_entry)
        await db.commit()
        return True

    @staticmethod
    async def update_merchant(
        db: AsyncSession,
        merchant_id: str,
        data: Dict[str, Any],
        admin_id: str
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
            action="merchant.admin_profile_update",
            actor_id=admin_id,
            actor_role="admin",
            target_type="merchant",
            target_id=merchant.id,
            changes=data,
            status="success"
        )
        db.add(audit_entry)
        await db.commit()
        return True

    @staticmethod
    async def toggle_merchant(
        db: AsyncSession,
        merchant_id: str,
        field: str = "verified"
    ) -> bool:
        res = await db.execute(select(HardwareMerchant).where(HardwareMerchant.id == merchant_id))
        merchant = res.scalars().first()
        if not merchant:
            return False
        if field == "verified":
            merchant.verified = not merchant.verified
        elif field == "is_online":
            merchant.is_online = not merchant.is_online
        await db.commit()
        return True

    @staticmethod
    async def get_products(
        db: AsyncSession,
        category: Optional[str] = None,
        brand: Optional[str] = None,
        search: Optional[str] = None,
        status: Optional[str] = None,
        page: int = 1,
        limit: int = 50
    ) -> Dict[str, Any]:
        query = select(Product).order_by(Product.title)
        res = await db.execute(query)
        all_prods = res.scalars().all()

        filtered = []
        for p in all_prods:
            if status and status != "all":
                current_status = (p.status or "approved").lower()
                if current_status != status.lower():
                    continue
            if category and category != "all" and p.category.lower() != category.lower():
                continue
            if brand and brand != "all" and p.brand.lower() != brand.lower():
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

        merch_res = await db.execute(select(HardwareMerchant))
        merch_dict = {m.id: {"name": m.name, "address": m.address} for m in merch_res.scalars().all()}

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
                "merchantId": p.merchant_id or "merchant_materialhub_direct",
                "merchantName": merch_dict.get(p.merchant_id, {}).get("name", "MaterialHub Direct Central Depot"),
                "merchantAddress": merch_dict.get(p.merchant_id, {}).get("address", "NH-66 Bypass, Central Wholesale Yard, Kochi"),
                "status": p.status or "approved",
                "rejectionReason": p.rejection_reason,
                "createdAt": p.created_at.isoformat() if p.created_at else None
            } for p in paged
        ]

        return {
            "products": out_items,
            "totalCount": total_count,
            "page": page,
            "limit": limit
        }

    @staticmethod
    async def create_product(
        db: AsyncSession,
        data: Dict[str, Any],
        admin_id: str
    ) -> Dict[str, Any]:
        merchant_id = data.get("merchant_id")
        if not merchant_id or merchant_id == 'merchant_materialhub_direct' or not await db.get(HardwareMerchant, merchant_id):
            raise HTTPException(status_code=422, detail="Select an existing fulfillment merchant before creating a material SKU")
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
            status="approved"
        )
        db.add(prod)
        await db.flush()
        price_history.record_initial(db, prod, admin_id)
        stock_history.record(db, product_id=prod.id, merchant_id=prod.merchant_id, unit=prod.unit,
                             kind='initial', before=None, after=prod.stock_qty, actor_id=admin_id, actor_role='admin')

        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="catalog.admin_create_product",
            actor_id=admin_id,
            actor_role="admin",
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
        product_id: str,
        data: Dict[str, Any],
        admin_id: str
    ) -> bool:
        await db.execute(update(Product).where(Product.id == product_id).values(id=Product.id))
        res = await db.execute(select(Product).where(Product.id == product_id).with_for_update())
        prod = res.scalars().first()
        if not prod:
            return False

        await ensure_sku_identity_change_safe(db, prod, data)
        if data.get('merchant_id') not in (None, prod.merchant_id) and not await db.get(HardwareMerchant, data['merchant_id']):
            raise HTTPException(status_code=422, detail='Select an existing fulfillment merchant')
        if data.get('stock_qty') is not None:
            await ensure_available_stock_fits(db, prod.id, data['stock_qty'])

        old_stock = prod.stock_qty
        identity_changed = data.get('merchant_id') not in (None, prod.merchant_id) or data.get('unit') not in (None, prod.unit)

        if data.get("merchant_id") not in (None, prod.merchant_id) or data.get("unit") not in (None, prod.unit):
            await promotion_history.withdraw_product_deals(db, prod.id, admin_id, 'product_changed')

        if data.get('price') is not None:
            await price_history.record_change(db, prod, data['price'], admin_id)
        for k, v in data.items():
            if v is not None and hasattr(prod, k):
                setattr(prod, k, v)

        if identity_changed or old_stock != prod.stock_qty:
            stock_history.record(db, product_id=prod.id, merchant_id=prod.merchant_id, unit=prod.unit,
                                 kind='identity_changed' if identity_changed else 'admin_edit',
                                 before=None if identity_changed else old_stock, after=prod.stock_qty,
                                 actor_id=admin_id, actor_role='admin')

        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="catalog.admin_update_product",
            actor_id=admin_id,
            actor_role="admin",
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
        product_id: str,
        admin_id: str
    ) -> bool:
        res = await db.execute(select(Product).where(Product.id == product_id))
        prod = res.scalars().first()
        if not prod:
            return False

        await archive_product(db, prod, admin_id)
        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="catalog.admin_archive_product",
            actor_id=admin_id,
            actor_role="admin",
            target_type="product",
            target_id=product_id,
            changes={"status": "archived"},
            status="success"
        )
        db.add(audit_entry)
        await db.commit()
        return True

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
    async def save_category(
        db: AsyncSession,
        data: Dict[str, Any],
        admin_id: str
    ) -> bool:
        cat_id = data.get("id")
        if not cat_id:
            title = data.get("title", "").strip()
            cat_id = re.sub(r'[^a-z0-9]+', '_', title.lower()).strip('_')
            if not cat_id:
                cat_id = f"cat_{uuid.uuid4().hex[:6]}"

        res = await db.execute(select(MaterialCategory).where(MaterialCategory.id == cat_id))
        cat = res.scalars().first()
        if cat:
            for k, v in data.items():
                if v is not None and hasattr(cat, k):
                    setattr(cat, k, v)
        else:
            cat = MaterialCategory(
                id=cat_id,
                title=data["title"],
                subtitle=data.get("subtitle") or f"Wholesale {data['title']} supplies",
                icon_name=data.get("icon_name") or "FaBoxesStacked",
                color_bg=data.get("color_bg") or "bg-[#FF6500]",
                item_count=data.get("item_count") or 100,
                trending_badge=data.get("trending_badge"),
                image=data.get("image") or "/images/cement_aggregates.png",
                subcategories=data.get("subcategories") or [],
                featured_brands=data.get("featured_brands") or []
            )
            db.add(cat)

        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="catalog.admin_save_category",
            actor_id=admin_id,
            actor_role="admin",
            target_type="category",
            target_id=cat_id,
            changes=data,
            status="success"
        )
        db.add(audit_entry)
        await db.commit()
        return True

    @staticmethod
    async def delete_category(
        db: AsyncSession,
        category_id: str,
        admin_id: str
    ) -> bool:
        res = await db.execute(select(MaterialCategory).where(MaterialCategory.id == category_id))
        cat = res.scalars().first()
        if not cat:
            return False

        await db.delete(cat)
        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="catalog.admin_delete_category",
            actor_id=admin_id,
            actor_role="admin",
            target_type="category",
            target_id=category_id,
            changes={"deleted": True},
            status="success"
        )
        db.add(audit_entry)
        await db.commit()
        return True

    @staticmethod
    async def approve_product(
        db: AsyncSession,
        product_id: str,
        admin_id: str
    ) -> bool:
        res = await db.execute(select(Product).where(Product.id == product_id))
        prod = res.scalars().first()
        if not prod:
            return False

        prod.status = "approved"
        prod.rejection_reason = None

        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="catalog.admin_approve_product",
            actor_id=admin_id,
            actor_role="admin",
            target_type="product",
            target_id=product_id,
            changes={"status": "approved"},
            status="success"
        )
        db.add(audit_entry)
        await db.commit()
        return True

    @staticmethod
    async def reject_product(
        db: AsyncSession,
        product_id: str,
        reason: str,
        admin_id: str
    ) -> bool:
        res = await db.execute(select(Product).where(Product.id == product_id))
        prod = res.scalars().first()
        if not prod:
            return False

        prod.status = "rejected"
        prod.rejection_reason = reason

        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="catalog.admin_reject_product",
            actor_id=admin_id,
            actor_role="admin",
            target_type="product",
            target_id=product_id,
            changes={"status": "rejected", "reason": reason},
            status="success"
        )
        db.add(audit_entry)
        await db.commit()
        return True

    @staticmethod
    async def get_buyers(
        db: AsyncSession,
        search: Optional[str] = None,
        page: int = 1,
        limit: int = 25
    ) -> Dict[str, Any]:
        res = await db.execute(select(User).where(User.role == UserRole.BUYER))
        buyers = res.scalars().all()

        filtered = []
        for b in buyers:
            if search:
                term = search.lower()
                matches_name = term in b.name.lower()
                matches_phone = term in b.phone.lower()
                matches_email = term in b.email.lower()
                if not (matches_name or matches_phone or matches_email):
                    continue
            filtered.append(b)

        total_count = len(filtered)
        start_idx = (page - 1) * limit
        paged = filtered[start_idx : start_idx + limit]

        out_list = []
        for b in paged:
            orders_res = await db.execute(select(Order).where(Order.user_id == b.id))
            orders = orders_res.scalars().all()
            total_spend = sum(o.grand_total for o in orders)

            out_list.append({
                "id": b.id,
                "name": b.name,
                "email": b.email,
                "phone": b.phone,
                "isActive": b.is_active,
                "isVerified": b.is_verified,
                "savedAddresses": b.saved_addresses or [],
                "ordersCount": len(orders),
                "totalSpend": round(total_spend, 2),
                "createdAt": b.created_at.isoformat() if b.created_at else None
            })

        return {
            "buyers": out_list,
            "totalCount": total_count,
            "page": page,
            "limit": limit
        }

    @staticmethod
    async def list_verification_queue(db: AsyncSession, role: str, status: str) -> Dict[str, Any]:
        user_role = UserRole.VENDOR if role == "vendor" else UserRole.DRIVER
        if status == "approved":
            res = await db.execute(select(User).where(User.role == user_role, User.is_verified == True))  # noqa: E712
            users = res.scalars().all()
        else:
            res = await db.execute(select(User).where(User.role == user_role, User.is_verified == False))  # noqa: E712
            users = res.scalars().all()

        items = []
        for user in users:
            is_rejected = bool(user.verification_reason)
            if status == "approved":
                pass
            elif (status == "rejected") != is_rejected:
                continue
            item = {
                "userId": user.id,
                "name": user.name,
                "email": user.email,
                "phone": user.phone,
                "submittedAt": user.created_at.isoformat() if user.created_at else None,
                "reason": user.verification_reason,
                "isVerified": user.is_verified,
                "proofKinds": document_kinds(user.proof_documents),
            }
            if user_role == UserRole.VENDOR:
                store = None
                if user.merchant_id:
                    store_res = await db.execute(select(HardwareMerchant).where(HardwareMerchant.id == user.merchant_id))
                    store = store_res.scalars().first()
                item.update({
                    "merchantId": store.id if store else None,
                    "storeName": store.name if store else None,
                    "address": store.address if store else None,
                    "pincode": store.pincode if store else None,
                    "gstin": store.gstin if store else None,
                    "panNumber": store.pan_number if store else None,
                    "tradeLicense": store.trade_license if store else None,
                    "minOrderValue": store.min_order_value if store else None,
                    "mainCategory": store.main_category if store else None,
                    "isOnline": store.is_online if store else False,
                    "walletBalance": store.wallet_balance if store else 0.0,
                    "proofKinds": document_kinds(merchant_proofs(store, user)),
                })
            else:
                item.update({
                    "vehicleType": user.vehicle_type,
                    "vehicleRegNumber": user.vehicle_reg_number,
                    "payloadCapacityTons": user.payload_capacity_tons,
                    "licenseNumber": user.driver_license,
                    "isOnline": user.is_online,
                })
            items.append(item)
        return {"items": items, "count": len(items)}

    @staticmethod
    async def decide_verification(
        db: AsyncSession,
        user_id: str,
        approve: bool,
        reason: Optional[str],
        admin_id: str
    ) -> Optional[bool]:
        user = (await db.execute(select(User).where(User.id == user_id))).scalars().first()
        if user is None or user.role not in (UserRole.VENDOR, UserRole.DRIVER):
            raise LookupError("Applicant not found")

        user.is_verified = approve
        user.verification_reason = None if approve else reason
        if not approve and user.role == UserRole.DRIVER:
            user.is_online = False
        if user.role == UserRole.VENDOR and user.merchant_id:
            store = (await db.execute(select(HardwareMerchant).where(HardwareMerchant.id == user.merchant_id))).scalars().first()
            if store:
                store.verified = approve

        db.add(AuditLog(
            id=str(uuid.uuid4()),
            action="user.admin_verification_decision",
            actor_id=admin_id,
            actor_role="admin",
            target_type="user",
            target_id=user.id,
            changes={"approved": approve, "reason": reason, "role": user.role.value},
            status="success"
        ))
        await db.commit()

        email_sent = None
        if approve and user.email:
            role_label = "Merchant Partner Store" if user.role == UserRole.VENDOR else "Commercial Carrier Driver"
            email_subject = "MaterialHub Account Approved - Welcome to the Platform"
            email_body = f"""<div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 24px; border: 1px solid #e2e8f0; border-radius: 16px;">
<h2 style="color: #FF6500; margin-bottom: 8px;">Congratulations, {user.name}!</h2>
<p style="color: #334155; font-size: 15px; line-height: 1.6;">Your application to partner with MaterialHub as a <strong>{role_label}</strong> has been thoroughly verified and <strong>approved</strong> by our Operations team.</p>
<div style="background-color: #f8fafc; padding: 16px; border-radius: 12px; margin: 20px 0; border: 1px solid #e2e8f0;">
<p style="margin: 0; color: #475569; font-size: 14px;"><strong>Account Name:</strong> {user.name}</p>
<p style="margin: 4px 0 0; color: #475569; font-size: 14px;"><strong>Registered Email:</strong> {user.email}</p>
<p style="margin: 4px 0 0; color: #475569; font-size: 14px;"><strong>Account Status:</strong> Active & Verified</p>
</div>
<p style="color: #334155; font-size: 14px; line-height: 1.6;">You can now log in to your dedicated panel and access all platform features immediately.</p>
<p style="color: #64748b; font-size: 13px; margin-top: 24px;">Thank you for partnering with MaterialHub.</p>
</div>"""
            try:
                email_sent = await notification_service.send_email(
                    to_email=user.email,
                    subject=email_subject,
                    html_content=email_body,
                    plain_text_content=f"Congratulations {user.name}! Your MaterialHub {role_label} account has been approved. You can now log in."
                )
            except Exception:
                email_sent = False
                # The decision is already saved; a failed email must not undo it, but it must be visible.
                logger.exception("Could not send the verification decision email to user_id=%s", user.id)
        elif not approve and user.email:
            role_label = "Merchant Partner Store" if user.role == UserRole.VENDOR else "Commercial Carrier Driver"
            email_subject = "MaterialHub Application Status Update"
            email_body = f"""<div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 24px; border: 1px solid #e2e8f0; border-radius: 16px;">
<h2 style="color: #dc2626; margin-bottom: 8px;">Application Status Update</h2>
<p style="color: #334155; font-size: 15px; line-height: 1.6;">Thank you for applying to partner with MaterialHub as a <strong>{role_label}</strong>.</p>
<p style="color: #334155; font-size: 14px; line-height: 1.6;">Our Operations team reviewed your submitted credentials and documents. Unfortunately, we cannot approve your application at this stage for the following reason:</p>
<div style="background-color: #fef2f2; padding: 16px; border-radius: 12px; margin: 20px 0; border: 1px solid #fecaca;">
<p style="margin: 0; color: #991b1b; font-size: 14px;"><strong>Reviewer Feedback:</strong> {reason or 'Incomplete or unverified documentation.'}</p>
</div>
<p style="color: #334155; font-size: 14px; line-height: 1.6;">Please contact MaterialHub operations support if you would like to resubmit updated documents.</p>
</div>"""
            try:
                email_sent = await notification_service.send_email(
                    to_email=user.email,
                    subject=email_subject,
                    html_content=email_body,
                    plain_text_content=f"Hello {user.name}, your MaterialHub {role_label} application was not approved. Reason: {reason}."
                )
            except Exception:
                email_sent = False
                # The decision is already saved; a failed email must not undo it, but it must be visible.
                logger.exception("Could not send the verification decision email to user_id=%s", user.id)

        return email_sent

    @staticmethod
    async def toggle_user_status(
        db: AsyncSession,
        user_id: str,
        field: str,
        admin_id: str
    ) -> bool:
        res = await db.execute(select(User).where(User.id == user_id))
        user = res.scalars().first()
        if not user:
            return False

        old_val = getattr(user, field, None)
        if field == "is_active":
            user.is_active = not user.is_active
        elif field == "is_verified":
            user.is_verified = not user.is_verified

        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action=f"user.admin_toggle_{field}",
            actor_id=admin_id,
            actor_role="admin",
            target_type="user",
            target_id=user.id,
            changes={"field": field, "old": old_val, "new": getattr(user, field, None)},
            status="success"
        )
        db.add(audit_entry)
        await db.commit()
        return True

    @staticmethod
    async def get_drivers(
        db: AsyncSession,
        search: Optional[str] = None,
        page: int = 1,
        limit: int = 25
    ) -> Dict[str, Any]:
        res = await db.execute(select(User).where(User.role == UserRole.DRIVER))
        drivers = res.scalars().all()

        filtered = []
        for d in drivers:
            if search:
                term = search.lower()
                matches_name = term in d.name.lower()
                matches_phone = term in d.phone.lower()
                matches_veh = d.vehicle_type and term in d.vehicle_type.lower()
                matches_lic = d.driver_license and term in d.driver_license.lower()
                if not (matches_name or matches_phone or matches_veh or matches_lic):
                    continue
            filtered.append(d)

        total_count = len(filtered)
        start_idx = (page - 1) * limit
        paged = filtered[start_idx : start_idx + limit]

        out_list = []
        for d in paged:
            trips_res = await db.execute(select(DeliveryTrip).where(DeliveryTrip.driver_id == d.id))
            trips = trips_res.scalars().all()
            completed_trips = sum(1 for t in trips if t.status == TripStatus.UNLOADED_COMPLETED)
            total_earnings = sum(t.trip_fare + t.tip_amount for t in trips if t.status == TripStatus.UNLOADED_COMPLETED)

            active_trip = next((t for t in trips if t.status not in [TripStatus.UNASSIGNED, TripStatus.UNLOADED_COMPLETED]), None)

            out_list.append({
                "id": d.id,
                "name": d.name,
                "email": d.email,
                "phone": d.phone,
                "isActive": d.is_active,
                "isVerified": d.is_verified,
                "vehicleType": d.vehicle_type,
                "driverLicense": d.driver_license,
                "tripsCount": len(trips),
                "completedTripsCount": completed_trips,
                "totalEarnings": round(total_earnings, 2),
                "isBusy": active_trip is not None,
                "currentTripId": active_trip.id if active_trip else None,
                "createdAt": d.created_at.isoformat() if d.created_at else None
            })

        return {
            "drivers": out_list,
            "totalCount": total_count,
            "page": page,
            "limit": limit
        }

    @staticmethod
    async def get_trips(
        db: AsyncSession,
        status: Optional[str] = None,
        search: Optional[str] = None,
        page: int = 1,
        limit: int = 25
    ) -> Dict[str, Any]:
        res = await db.execute(select(DeliveryTrip).order_by(desc(DeliveryTrip.created_at)))
        all_trips = res.scalars().all()

        filtered = []
        for t in all_trips:
            s_val = t.status.value if hasattr(t.status, "value") else str(t.status)
            if status and status != "all" and s_val != status:
                continue
            if search:
                term = search.lower()
                matches_id = term in t.id.lower()
                matches_ord = term in t.order_id.lower()
                matches_reg = term in t.vehicle_reg_number.lower()
                if not (matches_id or matches_ord or matches_reg):
                    continue
            filtered.append(t)

        total_count = len(filtered)
        start_idx = (page - 1) * limit
        paged = filtered[start_idx : start_idx + limit]

        out_list = []
        for t in paged:
            driver_name = "Unassigned"
            driver_phone = "N/A"
            if t.driver_id:
                d_res = await db.execute(select(User).where(User.id == t.driver_id))
                driver = d_res.scalars().first()
                if driver:
                    driver_name = driver.name
                    driver_phone = driver.phone

            out_list.append({
                "id": t.id,
                "orderId": t.order_id,
                "driverId": t.driver_id,
                "driverName": driver_name,
                "driverPhone": driver_phone,
                "vehicleType": t.vehicle_type,
                "vehicleReg": t.vehicle_reg_number,
                "pickupAddress": t.pickup_address,
                "dropAddress": t.drop_address,
                "distanceKm": t.distance_km,
                "tripFare": t.trip_fare,
                "tipAmount": t.tip_amount,
                "status": t.status.value if hasattr(t.status, "value") else str(t.status),
                "currentGps": t.current_gps,
                "createdAt": t.created_at.isoformat() if t.created_at else None,
                "completedAt": t.completed_at.isoformat() if t.completed_at else None
            })

        return {
            "trips": out_list,
            "totalCount": total_count,
            "page": page,
            "limit": limit
        }

    @staticmethod
    async def update_trip_status(
        db: AsyncSession,
        trip_id: str,
        new_status_str: str,
        admin_id: str
    ) -> bool:
        res = await db.execute(select(DeliveryTrip).where(DeliveryTrip.id == trip_id))
        trip = res.scalars().first()
        if not trip:
            return False

        try:
            valid_status = TripStatus(new_status_str.lower())
        except ValueError:
            return False

        old_status = trip.status.value if hasattr(trip.status, "value") else str(trip.status)
        if valid_status != trip.status:
            raise HTTPException(status_code=409, detail="Use driver reassignment, the driver workflow, or order cancellation to change trip status")

        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="dispatch.admin_trip_status_update",
            actor_id=admin_id,
            actor_role="admin",
            target_type="delivery_trip",
            target_id=trip.id,
            changes={"oldStatus": old_status, "newStatus": valid_status.value},
            status="success"
        )
        db.add(audit_entry)
        await db.commit()
        return True

    @staticmethod
    async def get_payments(
        db: AsyncSession,
        status: Optional[str] = None,
        search: Optional[str] = None,
        page: int = 1,
        limit: int = 25
    ) -> Dict[str, Any]:
        res = await db.execute(select(Order).order_by(desc(Order.created_at)))
        orders = res.scalars().all()
        cod_totals = await cash_totals_for_orders(db, [order.id for order in orders if order.payment_mode == COD_PAYMENT_MODE])

        filtered = []
        for o in orders:
            order_status = o.status.value if hasattr(o.status, "value") else str(o.status)
            is_refunded = order_status == "refunded"
            is_paid = o.paid_at is not None or o.payment_id is not None
            payment_status = "Refunded" if is_refunded else ("Captured" if is_paid else "Pending")
            if o.payment_mode == COD_PAYMENT_MODE:
                cash_status = cash_summary(o, cod_totals.get(o.id, {}))["status"]
                payment_status = {
                    "cancelled": "Cancelled", "reconciled": "Cash reconciled", "awaiting_remittance": "Cash held by driver",
                    "partially_collected": "Cash short", "awaiting_collection": "Pending",
                }[cash_status]

            if status and status != "all":
                if status.lower() != payment_status.lower():
                    continue

            if search:
                term = search.lower()
                matches_id = term in o.id.lower()
                matches_pid = o.payment_id and term in o.payment_id.lower()
                matches_poid = o.payment_order_id and term in o.payment_order_id.lower()
                if not (matches_id or matches_pid or matches_poid):
                    continue

            filtered.append((o, payment_status))

        total_count = len(filtered)
        start_idx = (page - 1) * limit
        paged = filtered[start_idx : start_idx + limit]

        booked = {}
        for order_id, commission, vendor in await db.execute(select(
            SettlementEntry.order_id, func.sum(SettlementEntry.commission_paise), func.sum(SettlementEntry.vendor_paise),
        ).where(SettlementEntry.order_id.in_([order.id for order, _ in paged])).group_by(SettlementEntry.order_id)):
            booked[order_id] = (int(commission), int(vendor))
        out_list = []
        for o, p_status in paged:
            refund_rows = list(await db.scalars(select(PaymentRefund).where(PaymentRefund.order_id == o.id)))
            refunded = sum(row.amount for row in refund_rows if row.status == "processed")
            reserved = sum(row.amount for row in refund_rows if row.status in ("pending", "submitting"))
            remaining = max(0, paise(o.grand_total) - refunded - reserved) if o.payment_id and p_status != "Refunded" else 0
            user_res = await db.execute(select(User).where(User.id == o.user_id))
            user = user_res.scalars().first()

            merch_res = await db.execute(select(HardwareMerchant).where(HardwareMerchant.id == o.merchant_id))
            merchant = merch_res.scalars().first()

            commission, net_settlement = booked.get(o.id, (0, 0))

            out_list.append({
                "orderId": o.id,
                "invoiceNumber": o.invoice_number,
                "paymentId": o.payment_id,
                "paymentOrderId": o.payment_order_id,
                "refundedAmount": refunded / 100,
                "pendingRefundAmount": reserved / 100,
                "refundableAmount": remaining / 100,
                "refundsAwaitingSubmission": [
                    {"key": row.request_key, "amount": row.amount / 100} for row in refund_rows
                    if row.status == "submitting" and row.dispute_id is None
                ],
                "paymentMode": o.payment_mode,
                "paymentStatus": p_status,
                "cash": cash_summary(o, cod_totals.get(o.id, {})) if o.payment_mode == COD_PAYMENT_MODE else None,
                "orderStatus": o.status.value if hasattr(o.status, "value") else str(o.status),
                "grandTotal": o.grand_total,
                "itemsTotal": o.items_total,
                "deliveryFee": o.delivery_fee,
                "gstAmount": o.gst_amount,
                "platformFee": commission / 100,
                "netSettlement": net_settlement / 100,
                "buyerName": user.name if user else "Contractor",
                "merchantName": merchant.name if merchant else "Merchant Store",
                "paidAt": o.paid_at.isoformat() if o.paid_at else None,
                "createdAt": o.created_at.isoformat() if o.created_at else None
            })

        return {
            "payments": out_list,
            "totalCount": total_count,
            "page": page,
            "limit": limit
        }

    @staticmethod
    async def process_refund(
        db: AsyncSession, order_id: str, amount: Optional[float], reason: str, admin_id: str,
        request_key: str | None = None,
    ) -> Optional[Dict[str, Any]]:
        order = await db.get(Order, order_id)
        if not order:
            return None
        refund = await refund_order(db, order, paise(amount) if amount is not None else None, request_key, admin_id, reason)
        return {
            "orderId": order_id, "refundId": refund.provider_id or refund.id,
            "amount": refund.amount / 100, "status": refund.status,
        }

    @staticmethod
    async def get_boq_quotes(
        db: AsyncSession,
        status: Optional[str] = None,
        page: int = 1,
        limit: int = 25
    ) -> Dict[str, Any]:
        res = await db.execute(select(BoqQuote).order_by(desc(BoqQuote.created_at)))
        quotes = res.scalars().all()

        filtered = []
        for q in quotes:
            if status and status != "all" and q.status != status:
                continue
            filtered.append(q)

        total_count = len(filtered)
        start_idx = (page - 1) * limit
        paged = filtered[start_idx : start_idx + limit]
        with_attachment = set(await db.scalars(select(BoqAttachment.quote_id).where(
            BoqAttachment.quote_id.in_([quote.id for quote in paged]),
        )))

        out_list = []
        for q in paged:
            user_res = await db.execute(select(User).where(User.id == q.user_id))
            user = user_res.scalars().first()

            out_list.append({
                "id": q.id,
                "projectName": q.project_name,
                "deliveryPincode": q.delivery_pincode,
                "siteAddress": q.site_address,
                "hasAttachment": q.id in with_attachment,
                "rawMaterialsText": q.raw_materials_text,
                "parsedItems": q.parsed_items or [],
                "estimatedTotal": q.estimated_total,
                "acceptedBidId": q.accepted_bid_id,
                "status": q.status,
                "buyer": {
                    "id": user.id if user else q.user_id,
                    "name": user.name if user else "Contractor",
                    "phone": user.phone if user else "N/A",
                    "email": user.email if user else "N/A"
                },
                "createdAt": q.created_at.isoformat() if q.created_at else None
            })

        return {
            "quotes": out_list,
            "totalCount": total_count,
            "page": page,
            "limit": limit
        }

    @staticmethod
    async def update_boq_quote(
        db: AsyncSession,
        quote_id: str,
        new_status: str,
        estimated_total: Optional[float],
        admin_id: str
    ) -> bool:
        await db.execute(update(BoqQuote).where(BoqQuote.id == quote_id).values(id=BoqQuote.id))
        res = await db.execute(select(BoqQuote).where(BoqQuote.id == quote_id))
        quote = res.scalars().first()
        if not quote:
            return False

        old_status = quote.status
        if quote.accepted_bid_id:
            raise HTTPException(status_code=409, detail="This request already has a buyer-accepted bid")
        quote.status = new_status
        if estimated_total is not None:
            quote.estimated_total = estimated_total

        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="boq.admin_quote_update",
            actor_id=admin_id,
            actor_role="admin",
            target_type="boq_quote",
            target_id=quote.id,
            changes={"oldStatus": old_status, "newStatus": new_status, "estimatedTotal": estimated_total},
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
                "wholesaleRate": r.wholesale_rate,
                "prevRate": r.prev_rate,
                "trend": r.trend,
                "changePercent": r.change_percent,
                "lastUpdated": r.last_updated
            } for r in rates
        ]

    @staticmethod
    async def update_commodity_rate(
        db: AsyncSession,
        rate_id: str,
        new_rate: float,
        trend: str = "stable",
        change_percent: float = 0.0,
        admin_id: Optional[str] = "u_admin_1"
    ) -> bool:
        res = await db.execute(select(CommodityRate).where(CommodityRate.id == rate_id))
        item = res.scalars().first()
        if not item:
            return False
        old_rate = item.wholesale_rate
        item.prev_rate = old_rate
        item.wholesale_rate = new_rate
        item.trend = trend
        item.change_percent = change_percent
        item.last_updated = "Updated today by operations"

        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="pricing.commodity_rate_update",
            actor_id=admin_id or "admin",
            actor_role="admin",
            target_type="commodity_rate",
            target_id=rate_id,
            changes={"oldRate": old_rate, "newRate": new_rate, "trend": trend},
            status="success"
        )
        db.add(audit_entry)
        await db.commit()
        return True

    @staticmethod
    async def get_deals(db: AsyncSession) -> List[Dict[str, Any]]:
        rows = await db.execute(
            select(Deal, Product).outerjoin(Product, Deal.product_id == Product.id)
            .order_by(Deal.created_at.desc(), Deal.id)
        )
        active_ids = {deal.id for deal, _ in await promotion_service.get_active_promotions(db)}
        return [
            {**promotion_service.serialize_promotion(deal, product), "active": deal.id in active_ids}
            for deal, product in rows
        ]

    @staticmethod
    async def save_deal(
        db: AsyncSession,
        req: AdminDealSaveRequest,
        admin_id: str
    ) -> bool:
        if req.id:
            deal = await db.get(Deal, req.id, with_for_update=True)
            if deal is None:
                raise HTTPException(status_code=404, detail="Promotion not found")
            await promotion_history.observe_legacy(db, deal, admin_id)
        else:
            deal = Deal(id=f"deal_{uuid.uuid4().hex[:8]}", status="approved", badge="Flash Deal")
            db.add(deal)

        terms = (req.productId, req.dealRate, req.minQuantity, req.expiresAt)
        if not req.id or any(term is not None for term in terms) or req.status == "approved":
            product_id = req.productId or deal.product_id
            rate = req.dealRate if req.dealRate is not None else deal.deal_rate
            minimum = req.minQuantity if req.minQuantity is not None else deal.min_quantity
            expires = req.expiresAt or deal.expires_at
            if product_id is None or rate is None or minimum is None or expires is None:
                raise HTTPException(status_code=422, detail="Select a material SKU and supply a rate, minimum quantity, and expiry")
            product = await promotion_service.get_promotion_product(db, product_id)
            promotion_service.set_promotion_terms(deal, product, rate, minimum, expires)

        if req.status:
            deal.status = req.status

        promotion_history.record(db, deal, admin_id, 'updated' if req.id else 'created')

        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="promotions.admin_deal_save",
            actor_id=admin_id,
            actor_role="admin",
            target_type="deal",
            target_id=deal.id,
            changes=req.model_dump(mode="json", exclude_none=True),
            status="success"
        )
        db.add(audit_entry)
        await db.commit()
        return True

    @staticmethod
    async def delete_deal(
        db: AsyncSession,
        deal_id: str,
        admin_id: str
    ) -> bool:
        res = await db.execute(select(Deal).where(Deal.id == deal_id))
        deal = res.scalars().first()
        if not deal:
            return False

        await promotion_history.observe_legacy(db, deal, admin_id)
        promotion_history.record(db, deal, admin_id, 'deleted')
        await db.delete(deal)
        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="promotions.admin_deal_delete",
            actor_id=admin_id,
            actor_role="admin",
            target_type="deal",
            target_id=deal_id,
            changes={"deleted": True},
            status="success"
        )
        db.add(audit_entry)
        await db.commit()
        return True

    @staticmethod
    async def get_disputes(db: AsyncSession) -> List[Dict[str, Any]]:
        res = await db.execute(select(Dispute).order_by(desc(Dispute.created_at)))
        disputes = res.scalars().all()
        refunds = await db.scalars(select(PaymentRefund).where(
            PaymentRefund.dispute_id.in_([dispute.id for dispute in disputes]),
        ).order_by(PaymentRefund.created_at.desc()))
        refund_by_dispute = {}
        for refund in refunds:
            refund_by_dispute.setdefault(refund.dispute_id, refund)

        receipts = (await db.scalars(select(ReturnReceipt).where(
            ReturnReceipt.dispute_id.in_([dispute.id for dispute in disputes]),
        ).order_by(ReturnReceipt.created_at))).all()
        receipts_by_dispute = {}
        for receipt in receipts:
            receipts_by_dispute.setdefault(receipt.dispute_id, []).append(receipt)
        damage_actions = (await db.scalars(select(DamagedStockAction).where(
            DamagedStockAction.receipt_id.in_([receipt.id for receipt in receipts]),
        ).order_by(DamagedStockAction.created_at))).all()
        actions_by_receipt = {}
        for action in damage_actions:
            actions_by_receipt.setdefault(action.receipt_id, []).append(action)
        completed_orders = set((await db.scalars(select(DeliveryTrip.order_id).where(
            DeliveryTrip.order_id.in_([dispute.order_id for dispute in disputes]),
            DeliveryTrip.status == TripStatus.UNLOADED_COMPLETED,
        ))).all())

        out = []
        for d in disputes:
            order = await db.get(Order, d.order_id)
            buyer = await db.get(User, d.raised_by)
            merchant = await db.get(HardwareMerchant, order.merchant_id) if order else None
            refund = refund_by_dispute.get(d.id)
            received = receipts_by_dispute.get(d.id, [])
            out.append({
                "id": d.id,
                "orderId": d.order_id,
                "buyerName": buyer.name if buyer else None,
                "merchantName": merchant.name if merchant else None,
                "issueType": d.issue_type,
                "description": d.description,
                "claimedItems": d.claimed_items or [],
                "returnReceipts": [{"id": r.id, "orderItemId": r.order_item_id, "quantity": r.quantity,
                                    "unit": r.unit, "disposition": r.disposition, "note": r.note,
                                    "damageActions": [{"id": a.id, "quantity": a.quantity, "action": a.action,
                                                       "note": a.note, "createdAt": a.created_at.isoformat()}
                                                      for a in actions_by_receipt.get(r.id, [])],
                                    "createdAt": r.created_at.isoformat()} for r in received],
                "canRecordReturn": bool(order and order.status in (OrderStatus.DELIVERED, OrderStatus.REFUNDED)
                                        and order.id in completed_orders and d.status in ('open', 'under_investigation', 'resolved_refund')),
                "status": d.status,
                "resolutionNotes": d.resolution_notes,
                "canRequestRefund": bool(order and order.payment_id and order.status != OrderStatus.OUT_FOR_DELIVERY
                                         and d.status in ("open", "under_investigation")),
                "refund": {
                    "id": refund.id, "reference": refund.provider_id or refund.id, "status": refund.status, "amountPaise": refund.amount,
                    "retryKey": refund.request_key if refund.status == "submitting" else None,
                } if refund else None,
                "createdAt": d.created_at.isoformat() if d.created_at else None,
            })
        return out

    @staticmethod
    async def update_dispute(
        db: AsyncSession,
        dispute_id: str,
        status: str,
        resolution_notes: str,
        admin_id: str
    ) -> bool:
        target = await db.get(Dispute, dispute_id)
        if not target:
            return False
        await db.execute(update(Order).where(Order.id == target.order_id).values(id=Order.id))
        await db.refresh(target)
        if target.status not in ("open", "under_investigation"):
            raise HTTPException(status_code=409, detail="This dispute is already closed")
        if status == "resolved_merchant_credit":
            raise HTTPException(status_code=409, detail="Merchant credit cannot be issued through this workflow")
        refund_statuses = set(await db.scalars(select(PaymentRefund.status).where(PaymentRefund.dispute_id == dispute_id)))
        if status == 'resolved':
            if target.issue_type != 'late_delivery' or target.claimed_items:
                raise HTTPException(status_code=409, detail='Only a delivery-delay report without material claims can be closed this way')
            if len(resolution_notes.strip()) < 10:
                raise HTTPException(status_code=422, detail='Describe how the delay was resolved')
            if refund_statuses.intersection(('submitting', 'pending', 'processed')):
                raise HTTPException(status_code=409, detail='This case has a pending or processed refund')
        if status == "resolved_refund" and "processed" not in refund_statuses:
            raise HTTPException(status_code=409, detail="Process this dispute's refund before closing it as refunded")
        if status == "dismissed" and refund_statuses.intersection(("submitting", "pending", "processed")):
            raise HTTPException(status_code=409, detail="This dispute has a pending or processed refund")
        target.status = status
        target.resolution_notes = resolution_notes

        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="dispute.admin_resolution",
            actor_id=admin_id,
            actor_role="admin",
            target_type="dispute",
            target_id=dispute_id,
            changes={"status": status, "resolutionNotes": resolution_notes},
            status="success"
        )
        db.add(audit_entry)
        await db.commit()
        return True

    @staticmethod
    async def get_notification_templates(db: AsyncSession) -> List[Dict[str, Any]]:
        return await platform_settings_service.list_templates(db)

    @staticmethod
    async def update_notification_template(
        db: AsyncSession,
        template_id: str,
        subject: Optional[str],
        body_text: str,
        is_active: bool,
        admin_id: str
    ) -> bool:
        tmpl = await platform_settings_service.get_template(db, template_id)
        if not tmpl:
            return False
        if subject is not None:
            tmpl.subject = subject
        tmpl.body_text = body_text
        tmpl.is_active = is_active

        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="notifications.admin_template_update",
            actor_id=admin_id,
            actor_role="admin",
            target_type="notification_template",
            target_id=template_id,
            changes={"subject": subject, "bodyText": body_text, "isActive": is_active},
            status="success"
        )
        db.add(audit_entry)
        await db.commit()
        return True

    @staticmethod
    async def get_settings(db: AsyncSession) -> Dict[str, Any]:
        return await platform_settings_service.get_platform_settings(db)

    @staticmethod
    async def update_settings(
        db: AsyncSession,
        data: Dict[str, Any],
        admin_id: str
    ) -> Dict[str, Any]:
        before = await platform_settings_service.get_platform_settings(db)
        saved = await platform_settings_service.save_platform_settings(db, data)
        changed = {k: {"from": before[k], "to": saved[k]} for k in saved if before[k] != saved[k]}

        audit_entry = AuditLog(
            id=str(uuid.uuid4()),
            action="settings.admin_platform_update",
            actor_id=admin_id,
            actor_role="admin",
            target_type="platform_settings",
            target_id="global_settings",
            changes=changed,
            status="success"
        )
        db.add(audit_entry)
        await db.commit()
        return saved

    @staticmethod
    async def get_audit_logs(
        db: AsyncSession,
        limit: int = 50
    ) -> List[Dict[str, Any]]:
        res = await db.execute(select(AuditLog).order_by(desc(AuditLog.created_at)).limit(limit))
        logs = res.scalars().all()
        return [
            {
                "id": log.id,
                "action": log.action,
                "actorId": log.actor_id,
                "actorRole": log.actor_role,
                "targetType": log.target_type,
                "targetId": log.target_id,
                "status": log.status,
                "changes": log.changes,
                "context": log.context,
                "ipAddress": log.ip_address,
                "userAgent": log.user_agent,
                "errorMessage": log.error_message,
                "createdAt": log.created_at.isoformat() if log.created_at else None
            } for log in logs
        ]

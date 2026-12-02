from typing import Optional
from datetime import datetime, timezone, timedelta
import math
from fastapi import APIRouter, Depends, Header, Query, Request, HTTPException
from pydantic import ValidationError
from fastapi.responses import Response
from html import escape
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import func, select, update
from app.core.config import settings
from app.core.database import get_db
from app.core.rate_limit import limiter
from app.api.deps import get_current_user
from app.models.user import User, UserRole
from app.models.boq_quote import BoqAttachment, BoqBid, BoqInvitation, BoqQuote
from app.models.audit_log import AuditAction
from app.services.onboarding_documents import read_application
from app.models.order import Order, OrderItem, OrderStatus
from app.models.order_tax_snapshot import OrderTaxSnapshot
from app.services.test_invoice_preview import render_test_invoice
from app.models.checkout import CheckoutAttempt
from app.models.payment import PaymentRefund
from app.models.platform import Dispute
from app.models.return_receipt import ReturnReceipt
from app.schemas.dispute_message import DisputeMessageRequest
from app.services.dispute_messages import accessible_case, list_messages, send_message
from app.services.cash_reconciliation import COD_PAYMENT_MODE, cash_summary, cash_totals
from app.services.checkout_payment_methods import checkout_payment_methods
from app.models.merchant import HardwareMerchant
from app.services.audit_service import audit_service
from app.services.buyer_service import BuyerService
from app.services import buyer_billing
from app.services import buyer_notifications
from app.services.boq_validity import bid_validity
from app.schemas.tax import BuyerBillingProfileInput
from app.schemas.buyer import (
    BuyerHomeCompositeResponse,
    BuyerCatalogCompositeResponse,
    ProductDetailResponse,
    OrderCalculationRequest,
    OrderCalculationResponse,
    OrderCreateRequest,
    OrderDetailResponse,
    BoqQuoteCreateRequest,
    BoqQuoteResponse,
    OrderCancelRequest,
    OrderRatingRequest,
    DisputeCreateRequest
)
from app.schemas.common import ApiResponse
from app.services.public_business import get_public_business

router = APIRouter(prefix="/buyer", tags=["Buyer BFF Endpoints"])


@router.get('/notifications', response_model=ApiResponse[dict])
async def get_notifications(offset: int = Query(0, ge=0, le=1000000),
                            limit: int = Query(50, ge=1, le=50),
                            current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if current_user.role != UserRole.BUYER:
        raise HTTPException(status_code=403, detail='Buyer account required')
    return ApiResponse(data=await buyer_notifications.list_updates(db, current_user.id, limit=limit, offset=offset))


@router.post('/notifications/{notification_id}/read', response_model=ApiResponse[dict])
async def read_notification(notification_id: str, current_user: User = Depends(get_current_user),
                            db: AsyncSession = Depends(get_db)):
    if current_user.role != UserRole.BUYER:
        raise HTTPException(status_code=403, detail='Buyer account required')
    if not await buyer_notifications.mark_read(db, current_user.id, notification_id):
        raise HTTPException(status_code=404, detail='Notification not found')
    return ApiResponse(data={'read': True})


@router.post('/notifications/read-all', response_model=ApiResponse[dict])
async def read_all_notifications(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if current_user.role != UserRole.BUYER:
        raise HTTPException(status_code=403, detail='Buyer account required')
    return ApiResponse(data={'markedRead': await buyer_notifications.mark_all_read(db, current_user.id)})


@router.get('/business-information', response_model=ApiResponse[dict | None])
async def read_public_business_information(db: AsyncSession = Depends(get_db)):
    return ApiResponse(data=await get_public_business(db))


@router.get('/billing-profile', response_model=ApiResponse[dict])
async def get_billing_profile(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if current_user.role != UserRole.BUYER:
        raise HTTPException(status_code=403, detail='Buyer account required')
    return ApiResponse(data=await buyer_billing.get_profile(db, current_user.id), message='Billing profile retrieved')


@router.put('/billing-profile', response_model=ApiResponse[dict])
async def put_billing_profile(req: BuyerBillingProfileInput, current_user: User = Depends(get_current_user),
                              db: AsyncSession = Depends(get_db)):
    if current_user.role != UserRole.BUYER:
        raise HTTPException(status_code=403, detail='Buyer account required')
    return ApiResponse(data=await buyer_billing.save_profile(db, current_user.id, req), message='Billing profile saved')


@router.get("/payment-methods", response_model=ApiResponse[list[str]])
async def get_checkout_payment_methods():
    return ApiResponse(data=checkout_payment_methods())


@router.get("/home", response_model=ApiResponse[BuyerHomeCompositeResponse])
async def get_buyer_home(
    db: AsyncSession = Depends(get_db)
):
    """
    SINGLE COMPOSITE API FOR BUYER HOME PAGE:
    Returns hero config, trending deals with countdown timers, all material categories,
    nearby verified hardware stores, and live market commodity rate index in one high-speed call.
    """
    data = await BuyerService.get_home_composite(db)
    return ApiResponse(data=data, message="Buyer home feed retrieved successfully")


@router.get("/products/{product_id}", response_model=ApiResponse[ProductDetailResponse])
async def get_buyer_product_detail(
    product_id: str,
    db: AsyncSession = Depends(get_db)
):
    data = await BuyerService.get_product_detail(db, product_id)
    return ApiResponse(data=data, message="Product details retrieved successfully")


@router.get("/catalog", response_model=ApiResponse[BuyerCatalogCompositeResponse])
async def get_buyer_catalog(
    category: Optional[str] = Query(None, description="Category filter (cement, steel, pvc, paints, electricals, tools)"),
    brand: Optional[str] = Query(None, description="Brand filter (UltraTech, Tata Tiscon, Supreme, etc.)"),
    merchant_id: Optional[str] = Query(None, description="Specific merchant store filter"),
    query: Optional[str] = Query(None, max_length=120, description="Search query"),
    db: AsyncSession = Depends(get_db)
):
    """
    SINGLE COMPOSITE API FOR BUYER CATALOG:
    Returns filtered products, merchant stock info, and category filter facets in one call.
    """
    data = await BuyerService.get_catalog_composite(db, category, brand, merchant_id, query)
    return ApiResponse(data=data, message="Catalog data retrieved successfully")


@router.post("/calculate-order", response_model=ApiResponse[OrderCalculationResponse])
@limiter.limit(settings.RATE_LIMIT_CALCULATE_ORDER)
async def calculate_order_logistics_and_taxes(
    request: Request,
    req: OrderCalculationRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    SINGLE API FOR CART & LOGISTICS CALCULATION:
    Calculates total tonnage, recommended delivery truck size, GST tax breakdown, and delivery fee.
    """
    data = await BuyerService.calculate_order_payload(db, req)
    return ApiResponse(data=data, message="Order payload calculated successfully")


@router.post("/orders", response_model=ApiResponse[OrderDetailResponse])
@limiter.limit(settings.RATE_LIMIT_CREATE_ORDER)
async def place_order(
    request: Request,
    req: OrderCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    idempotency_key: Optional[str] = Header(None, min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")
):
    """
    SINGLE ATOMIC API FOR ORDER PLACEMENT:
    Validates the cart, reserves stock, and creates a delivery trip.
    """
    data = await BuyerService.create_order(db, current_user, req, idempotency_key, request)
    return ApiResponse(data=data, message="Order received")


@router.get("/checkout-attempts/{key}", response_model=ApiResponse[dict])
async def recover_checkout(
    key: str, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    if len(key) > 128:
        raise HTTPException(status_code=404, detail="Checkout attempt not found")
    attempt = await db.get(CheckoutAttempt, (current_user.id, key))
    if not attempt or not attempt.order_id:
        raise HTTPException(status_code=404, detail="Checkout attempt not found")
    order = await db.get(Order, attempt.order_id)
    return ApiResponse(data={"orderId": order.id, "status": order.status.value})


@router.get("/orders", response_model=ApiResponse)
async def list_buyer_orders(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    Returns all recent orders for the current logged-in buyer.
    """
    res = await db.execute(
        select(Order).where(Order.user_id == current_user.id).order_by(Order.created_at.desc())
    )
    orders = res.scalars().all()
    orders_list = [
        {
            "orderId": o.id,
            "invoiceNumber": o.invoice_number,
            "grandTotal": o.grand_total,
            "itemsTotal": o.items_total,
            "status": o.status.value if hasattr(o.status, "value") else str(o.status),
            "deliveryAddress": o.delivery_address,
            "pincode": o.pincode,
            "totalWeightKg": o.total_weight_kg,
            "createdAt": o.created_at.isoformat() if o.created_at else None
        } for o in orders
    ]
    return ApiResponse(data={"orders": orders_list, "count": len(orders_list)})


@router.get('/orders/{order_id}/tax-snapshot', response_model=ApiResponse[dict])
async def get_order_tax_snapshot(order_id: str, response: Response, current_user: User = Depends(get_current_user),
                                 db: AsyncSession = Depends(get_db)):
    if current_user.role != UserRole.BUYER:
        raise HTTPException(status_code=403, detail='Buyer account required')
    order = await db.get(Order, order_id)
    if not order or order.user_id != current_user.id:
        raise HTTPException(status_code=404, detail='Order not found')
    snapshot = await db.get(OrderTaxSnapshot, order_id)
    if not snapshot:
        raise HTTPException(status_code=404, detail='No checkout tax snapshot exists for this order')
    response.headers['Cache-Control'] = 'private, no-store'
    return ApiResponse(data=snapshot.payload)


@router.get("/orders/{order_id}/tracking", response_model=ApiResponse[dict])
async def get_buyer_order_tracking(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    from app.models.delivery import DeliveryTrip, TripStatus
    from app.models.merchant import HardwareMerchant
    from app.models.dispatch import DispatchOffer
    from app.services.dispatch_service import haversine_km
    from app.services.otp_service import otp_service

    order = (await db.execute(select(Order).where(Order.id == order_id))).scalars().first()
    if not order or order.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Order not found")

    trip = (await db.execute(select(DeliveryTrip).where(DeliveryTrip.order_id == order.id))).scalars().first()
    store = (await db.execute(select(HardwareMerchant).where(HardwareMerchant.id == order.merchant_id))).scalars().first()

    driver_info = None
    driver_location = None
    eta_minutes = None
    distance_to_drop_km = None
    if trip and trip.driver_id:
        driver = (await db.execute(select(User).where(User.id == trip.driver_id))).scalars().first()
        if driver and driver.is_active and driver.is_verified and driver.is_online:
            driver_info = {
                "id": driver.id,
                "name": driver.name,
                "phone": driver.phone,
                "vehicleType": trip.vehicle_type or driver.vehicle_type,
                "regNumber": trip.vehicle_reg_number or driver.vehicle_reg_number,
            }
        gps = trip.current_gps or {} if driver_info else {}
        if not isinstance(gps, dict):
            gps = {}
        try:
            recorded = datetime.fromisoformat(gps.get("timestamp", "").replace("Z", "+00:00"))
            if recorded.tzinfo is None:
                recorded = recorded.replace(tzinfo=timezone.utc)
            age = datetime.now(timezone.utc) - recorded
            lat, lng = float(gps["lat"]), float(gps["lng"])
            valid_gps = -timedelta(minutes=1) <= age <= timedelta(minutes=10) and math.isfinite(lat) and math.isfinite(lng) and -90 <= lat <= 90 and -180 <= lng <= 180
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
            valid_gps = False
        if valid_gps:
            driver_location = {"lat": lat, "lng": lng, "updatedAt": gps.get("timestamp")}
            if trip.status in (TripStatus.ASSIGNED, TripStatus.ACCEPTED, TripStatus.ARRIVED_AT_STORE):
                target_lat, target_lng = trip.pickup_lat, trip.pickup_lng
            else:
                target_lat, target_lng = trip.drop_lat, trip.drop_lng
            if target_lat is not None and target_lng is not None:
                distance_to_drop_km = round(haversine_km(lat, lng, target_lat, target_lng), 2)
                eta_minutes = max(1, round(distance_to_drop_km * 1.3 / 25 * 60))

    stored_otp_data = await otp_service.get_stored_otp(db, f"delivery_{order.id}")
    active_otp = stored_otp_data.get("otp") if stored_otp_data and trip and trip.status == TripStatus.ARRIVED_AT_SITE else None

    pending_offers = 0
    if trip and trip.driver_id is None:
        pending_offers = len((await db.execute(
            select(DispatchOffer.id).where(DispatchOffer.trip_id == trip.id, DispatchOffer.status == "offered")
        )).all())
    refunds = await db.execute(select(PaymentRefund.status, func.sum(PaymentRefund.amount)).where(
        PaymentRefund.order_id == order.id, PaymentRefund.status.in_(("processed", "pending", "submitting")),
    ).group_by(PaymentRefund.status))
    refund_amounts = {state: amount for state, amount in refunds}
    latest_dispute = await db.scalar(select(Dispute).where(
        Dispute.order_id == order.id, Dispute.raised_by == current_user.id,
    ).order_by(Dispute.created_at.desc()).limit(1))
    received_returns = (await db.execute(select(ReturnReceipt, OrderItem.product_title).join(
        OrderItem, OrderItem.id == ReturnReceipt.order_item_id,
    ).where(ReturnReceipt.order_id == order.id).order_by(ReturnReceipt.created_at))).all()

    cash = cash_summary(order, await cash_totals(db, order.id)) if order.payment_mode == COD_PAYMENT_MODE else None
    return ApiResponse(
        data={
            "orderId": order.id,
            "status": order.status.value if hasattr(order.status, "value") else str(order.status),
            "paymentMode": order.payment_mode,
            "cash": cash,
            "paidAt": order.paid_at.isoformat() if order.paid_at else None,
            "refundedAmount": refund_amounts.get("processed", 0) / 100,
            "pendingRefundAmount": (refund_amounts.get("pending", 0) + refund_amounts.get("submitting", 0)) / 100,
            "dispute": {"id": latest_dispute.id, "status": latest_dispute.status} if latest_dispute else None,
            "receivedReturns": [{"id": receipt.id, "title": title, "quantity": receipt.quantity,
                                  "unit": receipt.unit} for receipt, title in received_returns],
            "createdAt": order.created_at.isoformat() if order.created_at else None,
            "grandTotal": order.grand_total,
            "deliveryAddress": order.delivery_address,
            "invoiceNumber": order.invoice_number,
            "store": {
                "name": store.name if store else None,
                "address": store.address if store else None,
                "phone": store.phone if store else None,
                "lat": store.latitude if store else None,
                "lng": store.longitude if store else None,
            },
            "trip": {
                "tripId": trip.id,
                "status": trip.status.value,
                "vehicleType": trip.vehicle_type,
                "dispatchStatus": trip.dispatch_status,
                "pendingOffers": pending_offers,
                "distanceKm": trip.distance_km,
                "pickup": {"lat": trip.pickup_lat, "lng": trip.pickup_lng, "address": trip.pickup_address},
                "drop": {"lat": trip.drop_lat, "lng": trip.drop_lng, "address": trip.drop_address},
                "driverLocation": driver_location,
                "etaMinutes": eta_minutes,
                "distanceToTargetKm": distance_to_drop_km,
                "driverUnavailable": bool(trip.driver_id and not driver_info),
                "driver": driver_info,
            } if trip else None,
            "verificationOtp": active_otp,
        },
        message="Tracking telemetry retrieved"
    )


@router.get('/orders/{order_id}/test-invoice-preview')
async def download_test_invoice_preview(order_id: str, current_user: User = Depends(get_current_user),
                                        db: AsyncSession = Depends(get_db)):
    if settings.ENVIRONMENT.lower() not in ('development', 'test'):
        raise HTTPException(status_code=404, detail='Test preview is unavailable')
    if current_user.role != UserRole.BUYER:
        raise HTTPException(status_code=403, detail='Buyer account required')
    order = await db.get(Order, order_id)
    if not order or order.user_id != current_user.id:
        raise HTTPException(status_code=404, detail='Order not found')
    snapshot = await db.get(OrderTaxSnapshot, order_id)
    if not snapshot or snapshot.payload.get('kind') != 'development_scenario_not_invoice':
        raise HTTPException(status_code=404, detail='No development tax scenario exists for this order')
    return Response(render_test_invoice(order.id, snapshot.payload), media_type='text/html', headers={
        'Content-Disposition': 'attachment; filename="test-invoice-preview.html"',
        'Cache-Control': 'private, no-store', 'Content-Security-Policy': "sandbox; default-src 'none'",
    })


@router.get("/orders/{order_id}/receipt")
async def download_order_receipt(
    order_id: str, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    order = await db.scalar(select(Order).where(Order.id == order_id, Order.user_id == current_user.id))
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.status in (OrderStatus.PENDING, OrderStatus.CANCELLED, OrderStatus.REFUNDED):
        raise HTTPException(status_code=409, detail="No order receipt is available in this status")
    merchant = await db.get(HardwareMerchant, order.merchant_id)
    cash = cash_summary(order, await cash_totals(db, order.id)) if order.payment_mode == COD_PAYMENT_MODE else None
    payment_status = "Payment captured" if order.payment_id else "Payment collection pending"
    if cash and cash["collectedPaise"]:
        payment_status = f"Cash collected INR {cash['collectedPaise'] / 100:.2f}"
    items = await db.scalars(select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.id))
    rows = "".join(
        "<tr>" + "".join(f"<td>{escape(str(value))}</td>" for value in (
            item.product_title, item.quantity, item.unit, f"{item.unit_price:.2f}", f"{item.subtotal:.2f}",
        )) + "</tr>" for item in items
    )
    contents = f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>MaterialHub order receipt</title>
<h1>MaterialHub order receipt</h1><p>Order {escape(order.id)} · {escape(order.created_at.isoformat())}</p>
<p>Fulfilment depot {escape(merchant.name)}</p><p>Buyer {escape(current_user.name)}</p>
<p>Delivery site {escape(order.delivery_address)} {escape(order.pincode)}</p>
<p>Payment method {escape(order.payment_mode)} · {payment_status}</p>
<table><thead><tr><th>Material</th><th>Qty</th><th>Unit</th><th>Unit price INR</th><th>Subtotal INR</th></tr></thead>
<tbody>{rows}</tbody></table><p>Materials INR {order.items_total:.2f}</p><p>Delivery and unloading INR {order.delivery_fee:.2f}</p>
<p>Estimated tax component INR {order.gst_amount:.2f}</p><p><strong>Total INR {order.grand_total:.2f}</strong></p><p>This order receipt is not a tax invoice.</p></html>"""
    return Response(contents, media_type="text/html", headers={
        "Content-Disposition": f'attachment; filename="receipt-{order.id}.html"',
        "Cache-Control": "private, no-store", "Content-Security-Policy": "sandbox; default-src 'none'",
    })


@router.post("/boq-quotes", response_model=ApiResponse[BoqQuoteResponse])
async def submit_buyer_boq_quote(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    BUYER BOQ QUOTE SUBMISSION:
    Allows contractors and builders to submit their Bill of Quantities (BOQ),
    site drawings, and bulk material requests for direct wholesale factory pricing.
    """
    if current_user.role != UserRole.BUYER:
        raise HTTPException(status_code=403, detail="Buyer account required")
    attachment = None
    if request.headers.get("content-type", "").startswith("multipart/form-data"):
        req, documents = await read_application(request, BoqQuoteCreateRequest, ("attachment",), require_document=False)
        if "attachment" in documents:
            extension, attachment = documents["attachment"]
            if extension != ".pdf":
                raise HTTPException(status_code=422, detail="BOQ attachments must be PDF")
    else:
        try:
            req = BoqQuoteCreateRequest.model_validate(await request.json())
        except (ValueError, ValidationError):
            raise HTTPException(status_code=422, detail="Invalid BOQ request") from None
    data = await BuyerService.create_boq_quote(db, current_user.id, req, attachment)
    return ApiResponse(data=data, message="BOQ quote request submitted successfully")


@router.get("/boq-quotes", response_model=ApiResponse)
async def list_buyer_boq_quotes(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    Returns all submitted BOQ quotes and live review status for the authenticated buyer.
    """
    quotes = await BuyerService.list_boq_quotes(db, current_user.id)
    return ApiResponse(data={"quotes": [q.model_dump() for q in quotes], "count": len(quotes)})


@router.get("/boq-quotes/{quote_id}/attachment")
async def download_boq_attachment(
    quote_id: str, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    quote = await db.get(BoqQuote, quote_id)
    if not quote:
        raise HTTPException(status_code=404, detail="BOQ attachment not found")
    vendor_invited = current_user.role == UserRole.VENDOR and current_user.merchant_id and await db.get(
        BoqInvitation, (quote_id, current_user.merchant_id),
    )
    if quote.user_id != current_user.id and current_user.role != UserRole.ADMIN and not vendor_invited:
        raise HTTPException(status_code=404, detail="BOQ attachment not found")
    attachment = await db.get(BoqAttachment, quote_id)
    if not attachment:
        raise HTTPException(status_code=404, detail="BOQ attachment not found")
    return Response(attachment.content, media_type="application/pdf", headers={
        "Content-Disposition": 'attachment; filename="bill-of-quantities.pdf"',
        "Cache-Control": "private, no-store", "Content-Security-Policy": "sandbox; default-src 'none'",
    })


@router.post("/boq-quotes/{quote_id}/bids/{bid_id}/accept", response_model=ApiResponse[dict])
async def accept_boq_bid(
    quote_id: str, bid_id: str, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    if current_user.role != UserRole.BUYER:
        raise HTTPException(status_code=403, detail="Buyer account required")
    locked = await db.execute(update(BoqQuote).where(
        BoqQuote.id == quote_id, BoqQuote.user_id == current_user.id,
    ).values(id=BoqQuote.id))
    if locked.rowcount != 1:
        raise HTTPException(status_code=404, detail="BOQ request not found")
    quote = await db.get(BoqQuote, quote_id)
    if quote.accepted_bid_id == bid_id:
        return ApiResponse(data={"acceptedBidId": bid_id, "status": "accepted"})
    if quote.status != "quoted" or quote.accepted_bid_id:
        raise HTTPException(status_code=409, detail="This request is closed for bid acceptance")
    bid = await db.get(BoqBid, bid_id)
    if not bid or bid.quote_id != quote_id:
        raise HTTPException(status_code=404, detail="Supplier bid not found")
    latest = await db.scalar(select(BoqBid.id).where(
        BoqBid.quote_id == quote_id, BoqBid.merchant_id == bid.merchant_id,
    ).order_by(BoqBid.created_at.desc(), BoqBid.id.desc()).limit(1))
    if latest != bid_id:
        raise HTTPException(status_code=409, detail="This supplier has submitted a newer bid")
    validity = bid_validity(bid.valid_until)
    if validity != 'valid':
        raise HTTPException(status_code=409, detail="This quote has expired or has no validity period. Ask the store for an updated quote.")
    quote.accepted_bid_id = bid_id
    quote.status = "accepted"
    await audit_service.log_action(db, AuditAction.USER_UPDATED, current_user.id, actor_role="buyer", target_type="boq_quote",
                                   target_id=quote_id, changes={"acceptedBidId": bid_id}, commit=False)
    await db.commit()
    return ApiResponse(data={"acceptedBidId": bid_id, "status": "accepted"})


@router.post("/orders/{order_id}/cancel", response_model=ApiResponse[dict])
async def cancel_buyer_order(
    request: Request,
    order_id: str,
    req: Optional[OrderCancelRequest] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    BUYER ORDER CANCELLATION:
    Allows buyers to cancel un-dispatched orders in pending or confirmed status.
    Automatically restocks inventory and cancels pending delivery dispatches.
    """
    reason = req.reason if req else "Cancelled by buyer"
    result = await BuyerService.cancel_order(db, current_user.id, order_id, reason)
    await audit_service.log_order_cancelled(db, current_user, order_id, reason, request)
    return ApiResponse(data=result, message="Order cancelled successfully")


@router.post("/orders/{order_id}/rate", response_model=ApiResponse[dict])
async def rate_buyer_order(
    order_id: str,
    req: OrderRatingRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    DELIVERED ORDER & MERCHANT RATING:
    Enables contractors to rate their material delivery, merchant fulfillment speed, and service quality.
    """
    result = await BuyerService.rate_order(db, current_user.id, order_id, req.rating, req.reviewText)
    return ApiResponse(data=result, message="Thank you for rating your delivery")


@router.post("/orders/{order_id}/dispute", response_model=ApiResponse[dict])
async def raise_buyer_order_dispute(
    order_id: str,
    req: DisputeCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    ORDER DISPUTE:
    Lets a buyer report a problem with one of their own confirmed orders (damaged or wrong material,
    short quantity, late delivery). An admin reviews and resolves it.
    """
    result = await BuyerService.create_dispute(db, current_user.id, order_id, req.issueType, req.description, req.items)
    return ApiResponse(data=result, message="Your dispute has been submitted for review")


@router.get("/orders/{order_id}/dispute-items", response_model=ApiResponse[list[dict]])
async def get_buyer_dispute_items(
    order_id: str, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    order = await db.get(Order, order_id)
    if not order or order.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Order not found")
    lines = await db.scalars(select(OrderItem).where(OrderItem.order_id == order_id).order_by(OrderItem.id))
    return ApiResponse(data=[{
        "orderItemId": line.id, "title": line.product_title, "unit": line.unit, "quantity": line.quantity,
    } for line in lines])


@router.get('/disputes/{dispute_id}/messages', response_model=ApiResponse[dict])
async def get_buyer_dispute_messages(dispute_id: str, offset: int = Query(0, ge=0, le=100000),
                                     limit: int = Query(50, ge=1, le=100), current_user: User = Depends(get_current_user),
                                     db: AsyncSession = Depends(get_db)):
    if current_user.role != UserRole.BUYER:
        raise HTTPException(403, 'Buyer account required')
    case = await accessible_case(db, dispute_id, current_user)
    return ApiResponse(data=await list_messages(db, case, offset, limit))


@router.post('/disputes/{dispute_id}/messages', response_model=ApiResponse[dict])
async def post_buyer_dispute_message(dispute_id: str, req: DisputeMessageRequest,
                                    idempotency_key: str = Header(min_length=1, max_length=128, pattern=r'^[A-Za-z0-9._:-]+$'),
                                    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if current_user.role != UserRole.BUYER:
        raise HTTPException(403, 'Buyer account required')
    case = await accessible_case(db, dispute_id, current_user)
    return ApiResponse(data=await send_message(db, case, current_user, req.body, idempotency_key))

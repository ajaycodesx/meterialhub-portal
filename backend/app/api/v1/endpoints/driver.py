from typing import Optional, List, Dict, Any
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from datetime import datetime, timezone
from app.core.database import get_db
from app.core.rate_limit import limiter
from app.api.deps import get_current_user
from app.models.user import User, UserRole
from app.models.delivery import DeliveryTrip, TripStatus
from app.models.order import Order, OrderStatus
from app.services.driver_service import DriverService
from app.services import dispatch_service
from app.services.otp_service import otp_service
from app.services.audit_service import audit_service
from app.services.buyer_notifications import record_order_update
from app.schemas.cash import CashAmount
from app.services.cash_reconciliation import COD_PAYMENT_MODE, cash_totals, record_cash_movement
from app.services.payment_reconciliation import paise
from app.services.settlement_ledger import accrue_payables
from app.services.settlement_payouts import statement
from app.schemas.driver import (
    DriverFeedCompositeResponse,
    DriverProfileResponse,
    DriverProfileUpdateRequest,
    DriverTripHistoryItem,
    DriverExceptionReportRequest,
    DriverLocationUpdateRequest,
    UpdateTripStatusRequest,
    DeliveryOtpRequest,
    VerifyDeliveryOtpRequest
)
from app.schemas.common import ApiResponse

router = APIRouter(prefix="/driver", tags=["Driver BFF Endpoints"])

# Delivery OTPs are only issued and accepted at the delivery site.
DELIVERY_OTP_TRIP_STATUSES = [TripStatus.ARRIVED_AT_SITE]


@router.get("/feed", response_model=ApiResponse[DriverFeedCompositeResponse])
async def get_driver_feed(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.DRIVER:
        raise HTTPException(status_code=403, detail="Access denied. Driver role required.")

    driver_id = current_user.id
    data = await DriverService.get_driver_feed_composite(db, driver_id)
    return ApiResponse(data=data, message="Driver feed data retrieved successfully")


@router.get("/settlements", response_model=ApiResponse[dict])
async def get_driver_settlements(
    page: int = Query(1, ge=1, le=10_000), current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if current_user.role != UserRole.DRIVER:
        raise HTTPException(status_code=403, detail="Driver role required")
    return ApiResponse(data=await statement(db, "driver", current_user.id, page))


@router.get("/profile", response_model=ApiResponse[DriverProfileResponse])
async def get_driver_profile(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.DRIVER:
        raise HTTPException(status_code=403, detail="Access denied. Driver role required.")

    data = await DriverService.get_driver_profile(db, current_user.id)
    return ApiResponse(data=data, message="Driver profile retrieved successfully")


@router.put("/profile", response_model=ApiResponse[DriverProfileResponse])
async def update_driver_profile(
    req: DriverProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.DRIVER:
        raise HTTPException(status_code=403, detail="Access denied. Driver role required.")

    data = await DriverService.update_driver_profile(db, current_user.id, req)
    return ApiResponse(data=data, message="Driver profile updated successfully")


@router.post("/toggle-online", response_model=ApiResponse[Dict[str, Any]])
async def toggle_online(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.DRIVER:
        raise HTTPException(status_code=403, detail="Access denied. Driver role required.")

    res = await DriverService.toggle_online(db, current_user.id)
    return ApiResponse(data=res, message="Driver availability updated")


@router.get("/trips/history", response_model=ApiResponse[List[DriverTripHistoryItem]])
async def get_trip_history(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.DRIVER:
        raise HTTPException(status_code=403, detail="Access denied. Driver role required.")

    history = await DriverService.get_trip_history(db, current_user.id)
    return ApiResponse(data=history, message="Trip history retrieved successfully")


@router.post("/trips/exception", response_model=ApiResponse[Dict[str, Any]])
async def report_trip_exception(
    req: DriverExceptionReportRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.DRIVER:
        raise HTTPException(status_code=403, detail="Access denied. Driver role required.")

    result = await DriverService.report_trip_exception(db, current_user.id, req)
    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("message", "Unable to report exception"))

    return ApiResponse(data=result, message="Exception reported successfully")


@router.post("/location", response_model=ApiResponse[Dict[str, Any]])
async def update_location_telemetry(
    req: DriverLocationUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.DRIVER:
        raise HTTPException(status_code=403, detail="Access denied. Driver role required.")

    result = await DriverService.update_location_telemetry(db, current_user.id, req)
    return ApiResponse(data=result, message="Driver location telemetry updated")


@router.post("/update-trip", response_model=ApiResponse[dict])
@router.post("/update-trip-status", response_model=ApiResponse[dict])
async def update_trip_status(
    req: UpdateTripStatusRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.DRIVER:
        raise HTTPException(status_code=403, detail="Access denied. Driver role required.")

    success = await DriverService.update_trip_status(db, req, current_user.id)
    if not success:
        raise HTTPException(status_code=404, detail="Trip not found or access denied")
    return ApiResponse(data={"updated": True, "tripId": req.tripId, "newStatus": req.status}, message="Trip status updated")


@router.post("/request-delivery-otp", response_model=ApiResponse[dict])
@limiter.limit("3/minute")
async def request_delivery_otp(
    request: Request,
    req: Optional[DeliveryOtpRequest] = None,
    trip_id: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.DRIVER:
        raise HTTPException(status_code=403, detail="Access denied. Driver role required.")

    target_trip_id = (req.tripId if req else None) or trip_id
    if not target_trip_id:
        raise HTTPException(status_code=400, detail="tripId is required")

    trip_result = await db.execute(
        select(DeliveryTrip).where(DeliveryTrip.id == target_trip_id)
    )
    trip = trip_result.scalar_one_or_none()

    if not trip:
        raise HTTPException(status_code=404, detail="Trip not found")

    if trip.driver_id != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied. Trip does not belong to current driver.")

    if trip.status not in DELIVERY_OTP_TRIP_STATUSES:
        raise HTTPException(status_code=400, detail="Delivery OTP is only available once the truck reaches the site")

    order_result = await db.execute(
        select(Order).where(Order.id == trip.order_id)
    )
    order = order_result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    user_result = await db.execute(
        select(User).where(User.id == order.user_id)
    )
    customer = user_result.scalar_one_or_none()

    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    otp, sms_sent = await otp_service.generate_delivery_otp(db, order.id, customer.phone)

    from app.core.websocket import manager, EventType
    try:
        await manager.send_personal_message({
            "event": EventType.DELIVERY_VERIFICATION,
            "data": {
                "orderId": order.id,
                "tripId": target_trip_id,
                "verificationOtp": otp,
                "message": "Delivery verification OTP generated"
            }
        }, order.user_id)
    except Exception:
        pass

    return ApiResponse(
        data={"otpSent": sms_sent, "otpAvailable": True, "tripId": target_trip_id, "orderId": order.id},
        message="OTP is available in the buyer's order tracking" + (" and was sent by SMS" if sms_sent else "; SMS delivery was unavailable")
    )


@router.post("/verify-delivery-otp", response_model=ApiResponse[dict])
async def verify_delivery_otp(
    req: Optional[VerifyDeliveryOtpRequest] = None,
    trip_id: Optional[str] = None,
    otp: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.DRIVER:
        raise HTTPException(status_code=403, detail="Access denied. Driver role required.")

    target_trip_id = (req.tripId if req else None) or trip_id
    target_otp = (req.otp if req else None) or otp
    if not target_trip_id or not target_otp:
        raise HTTPException(status_code=400, detail="tripId and otp are required")

    trip_result = await db.execute(
        select(DeliveryTrip).where(DeliveryTrip.id == target_trip_id)
    )
    trip = trip_result.scalar_one_or_none()

    if not trip:
        raise HTTPException(status_code=404, detail="Trip not found")

    if trip.driver_id != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied. Trip does not belong to current driver.")

    if trip.status not in DELIVERY_OTP_TRIP_STATUSES:
        raise HTTPException(status_code=400, detail="Delivery OTP is only accepted once the truck reaches the site")

    await db.execute(update(Order).where(Order.id == trip.order_id).values(id=Order.id))
    order = await db.get(Order, trip.order_id, populate_existing=True)
    if not order or order.status != OrderStatus.OUT_FOR_DELIVERY:
        raise HTTPException(status_code=409, detail="This order is no longer out for delivery")
    if order.payment_mode == COD_PAYMENT_MODE:
        totals = await cash_totals(db, order.id)
        if totals.get("collection", 0) != paise(order.grand_total):
            raise HTTPException(status_code=409, detail="Record the full cash amount before completing handover")

    is_valid = await otp_service.validate_delivery_otp(db, trip.order_id, target_otp)

    if not is_valid:
        raise HTTPException(status_code=400, detail="Invalid or expired OTP")

    await db.execute(
        update(DeliveryTrip)
        .where(DeliveryTrip.id == target_trip_id)
        .values(
            status=TripStatus.UNLOADED_COMPLETED,
            completed_at=datetime.now(timezone.utc)
        )
    )

    await db.execute(
        update(Order)
        .where(Order.id == trip.order_id)
        .values(status=OrderStatus.DELIVERED)
    )

    record_order_update(db, order, 'delivered')
    await accrue_payables(db, order)
    await db.commit()

    from app.core.websocket import manager, EventType
    try:
        order_res = await db.execute(select(Order).where(Order.id == trip.order_id))
        order_obj = order_res.scalar_one_or_none()
        if order_obj:
            await manager.send_personal_message({
                "event": EventType.ORDER_STATUS_UPDATE,
                "data": {
                    "orderId": trip.order_id,
                    "orderStatus": "delivered",
                    "tripId": target_trip_id,
                    "tripStatus": "unloaded_completed",
                    "message": "Delivery verified and completed successfully"
                }
            }, order_obj.user_id)
    except Exception:
        pass

    await audit_service.log_delivery_verified(
        db, current_user.id, current_user.role.value, trip.order_id, target_trip_id
    )

    return ApiResponse(
        data={"verified": True, "tripId": target_trip_id, "orderId": trip.order_id},
        message="OTP verified successfully. Delivery completed."
    )


@router.post("/trips/{trip_id}/cash", response_model=ApiResponse[dict])
async def collect_delivery_cash(
    trip_id: str, req: CashAmount,
    idempotency_key: str = Header(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$"),
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    if current_user.role != UserRole.DRIVER:
        raise HTTPException(status_code=403, detail="Driver role required")
    trip = await db.get(DeliveryTrip, trip_id)
    if not trip or trip.driver_id != current_user.id:
        raise HTTPException(status_code=404, detail="Trip not found")
    result = await record_cash_movement(db, trip.order_id, current_user.id, "collection", req.amountPaise, idempotency_key, trip_id=trip_id)
    return ApiResponse(data=result, message="Cash collection recorded")


@router.get("/offers", response_model=ApiResponse[List[Dict[str, Any]]])
async def list_dispatch_offers(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Incoming trip requests that are still open, with the seconds left to respond."""
    if current_user.role != UserRole.DRIVER:
        raise HTTPException(status_code=403, detail="Access denied. Driver role required.")
    offers = await dispatch_service.get_driver_offers(db, current_user.id)
    return ApiResponse(data=offers, message="Dispatch offers retrieved")


@router.post("/offers/{offer_id}/accept", response_model=ApiResponse[Dict[str, Any]])
async def accept_dispatch_offer(
    offer_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.DRIVER:
        raise HTTPException(status_code=403, detail="Access denied. Driver role required.")
    try:
        data = await dispatch_service.accept_offer(db, offer_id, current_user.id)
    except dispatch_service.DispatchError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return ApiResponse(data=data, message="Trip accepted")


@router.post("/offers/{offer_id}/decline", response_model=ApiResponse[Dict[str, Any]])
async def decline_dispatch_offer(
    offer_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.DRIVER:
        raise HTTPException(status_code=403, detail="Access denied. Driver role required.")
    try:
        data = await dispatch_service.decline_offer(db, offer_id, current_user.id)
    except dispatch_service.DispatchError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return ApiResponse(data=data, message="Trip declined")

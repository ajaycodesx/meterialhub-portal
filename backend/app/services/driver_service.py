from datetime import datetime, timedelta, timezone
from typing import List, Dict, Any
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import case, desc, func, select, update
from app.models.delivery import DeliveryTrip, TripStatus
from app.models.dispatch import DispatchOffer
from app.models.order import Order, OrderStatus
from app.services.buyer_notifications import record_order_update
from app.models.payment import PaymentRefund
from app.models.user import User, UserRole
from app.services import dispatch_service
from app.services.cash_reconciliation import COD_PAYMENT_MODE, cash_summary, cash_totals
from app.schemas.driver import (
    DriverFeedCompositeResponse,
    DriverProfileResponse,
    DriverProfileUpdateRequest,
    DriverTripHistoryItem,
    DriverExceptionReportRequest,
    DriverLocationUpdateRequest,
    UpdateTripStatusRequest
)


# Order in which a trip moves from dispatch to delivery.
TRIP_PROGRESSION = [
    TripStatus.UNASSIGNED,
    TripStatus.ASSIGNED,
    TripStatus.ACCEPTED,
    TripStatus.ARRIVED_AT_STORE,
    TripStatus.LOADED,
    TripStatus.IN_TRANSIT,
    TripStatus.ARRIVED_AT_SITE,
    TripStatus.UNLOADED_COMPLETED,
]

# Statuses a driver may set directly. UNLOADED_COMPLETED is intentionally absent:
# it is only reachable through customer OTP verification.
DRIVER_SETTABLE_STATUSES = [
    TripStatus.ACCEPTED,
    TripStatus.ARRIVED_AT_STORE,
    TripStatus.LOADED,
    TripStatus.IN_TRANSIT,
    TripStatus.ARRIVED_AT_SITE,
]

# Orders a driver may pick up. Online-payment orders stay PENDING until paid.
DISPATCHABLE_ORDER_STATUSES = [
    OrderStatus.CONFIRMED,
    OrderStatus.PACKING,
    OrderStatus.OUT_FOR_DELIVERY,
]


class DriverService:

    @staticmethod
    async def get_driver_feed_composite(
        db: AsyncSession,
        driver_id: str
    ) -> DriverFeedCompositeResponse:
        driver = (await db.execute(select(User).where(User.id == driver_id))).scalars().first()
        if driver is None:
            raise HTTPException(status_code=404, detail="Driver not found")

        active_trip_obj = (await db.execute(
            select(DeliveryTrip).where(
                DeliveryTrip.driver_id == driver_id,
                DeliveryTrip.status.in_(dispatch_service.ACTIVE_TRIP_STATUSES),
            )
        )).scalars().first()

        india_time = timezone(timedelta(hours=5, minutes=30))
        now = datetime.now(india_time)
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        week_start = day_start - timedelta(days=day_start.weekday())
        today = DeliveryTrip.completed_at >= day_start.astimezone(timezone.utc)
        fare = func.coalesce(DeliveryTrip.trip_fare, 0) + func.coalesce(DeliveryTrip.tip_amount, 0)
        earnings = (await db.execute(select(
            func.coalesce(func.sum(case((today, fare), else_=0)), 0).label("today_total"),
            func.count(case((today, 1))).label("today_count"),
            func.coalesce(func.sum(fare), 0).label("week_total"),
            func.count().label("week_count"),
        ).where(
            DeliveryTrip.driver_id == driver_id, DeliveryTrip.status == TripStatus.UNLOADED_COMPLETED,
            DeliveryTrip.completed_at >= week_start.astimezone(timezone.utc),
            DeliveryTrip.completed_at <= now.astimezone(timezone.utc),
        ))).one()

        active_trip_dict = None
        if active_trip_obj:
            order = await db.get(Order, active_trip_obj.order_id)
            cash = cash_summary(order, await cash_totals(db, order.id)) if order and order.payment_mode == COD_PAYMENT_MODE else None
            active_trip_dict = {
                "tripId": active_trip_obj.id,
                "orderId": active_trip_obj.order_id,
                "status": active_trip_obj.status.value,
                "pickupAddress": active_trip_obj.pickup_address,
                "dropAddress": active_trip_obj.drop_address,
                "vehicleType": active_trip_obj.vehicle_type,
                "tripFare": active_trip_obj.trip_fare,
                "cash": cash,
            }

        offers = await dispatch_service.get_driver_offers(db, driver_id)

        return DriverFeedCompositeResponse(
            driverId=driver_id,
            driverName=driver.name,
            vehicleType=driver.vehicle_type,
            vehicleRegNumber=driver.vehicle_reg_number,
            isOnline=bool(driver.is_online),
            todayEarnings=round(earnings.today_total, 2),
            todayTripsCount=earnings.today_count,
            activeTrip=active_trip_dict,
            availableTrips=offers,
            weeklyPayoutSummary={
                "weekTotal": round(earnings.week_total, 2),
                "completedTrips": earnings.week_count,
            }
        )

    @staticmethod
    async def get_driver_profile(
        db: AsyncSession,
        driver_id: str
    ) -> DriverProfileResponse:
        driver = (await db.execute(select(User).where(User.id == driver_id))).scalars().first()
        if driver is None:
            raise HTTPException(status_code=404, detail="Driver not found")

        completed_count = len((await db.execute(
            select(DeliveryTrip.id).where(
                DeliveryTrip.driver_id == driver_id,
                DeliveryTrip.status == TripStatus.UNLOADED_COMPLETED,
            )
        )).all())

        license_masked = None
        if driver.driver_license:
            license_masked = "•" * max(0, len(driver.driver_license) - 4) + driver.driver_license[-4:]

        # Only values stored for this driver are returned. Anything not recorded is null.
        return DriverProfileResponse(
            driverId=driver.id,
            name=driver.name,
            phone=driver.phone,
            email=driver.email,
            isOnline=bool(driver.is_online),
            isVerified=bool(driver.is_verified),
            verificationReason=driver.verification_reason,
            licenseNumberMasked=license_masked,
            vehicleType=driver.vehicle_type,
            vehicleRegNumber=driver.vehicle_reg_number,
            payloadCapacityTons=driver.payload_capacity_tons,
            completedTripsLifetime=completed_count,
        )

    @staticmethod
    async def update_driver_profile(
        db: AsyncSession,
        driver_id: str,
        req: DriverProfileUpdateRequest
    ) -> DriverProfileResponse:
        driver = (await db.execute(select(User).where(User.id == driver_id))).scalars().first()
        if driver is None:
            raise HTTPException(status_code=404, detail="Driver not found")

        if req.name:
            driver.name = req.name
        if req.phone:
            driver.phone = req.phone
        if req.vehicleType:
            driver.vehicle_type = req.vehicleType
        if req.vehicleRegNumber:
            driver.vehicle_reg_number = req.vehicleRegNumber.upper()
        if req.payloadCapacityTons is not None:
            driver.payload_capacity_tons = req.payloadCapacityTons
        await db.commit()
        return await DriverService.get_driver_profile(db, driver_id)

    @staticmethod
    async def toggle_online(
        db: AsyncSession,
        driver_id: str
    ) -> Dict[str, Any]:
        driver = (await db.execute(select(User).where(User.id == driver_id).with_for_update())).scalars().first()
        if driver is None:
            raise HTTPException(status_code=404, detail="Driver not found")
        if not driver.is_verified:
            raise HTTPException(status_code=403, detail="Driver account is pending admin verification")
        if driver.is_online and await db.scalar(select(DeliveryTrip.id).where(
            DeliveryTrip.driver_id == driver_id,
            DeliveryTrip.status.in_(dispatch_service.ACTIVE_TRIP_STATUSES),
        ).limit(1)):
            raise HTTPException(status_code=409, detail="Complete your active delivery before going offline")
        driver.is_online = not bool(driver.is_online)
        if not driver.is_online:
            await db.execute(update(DispatchOffer).where(
                DispatchOffer.driver_id == driver_id, DispatchOffer.status == "offered",
            ).values(status="expired", responded_at=datetime.now(timezone.utc)))
        await db.commit()
        return {"driverId": driver_id, "isOnline": bool(driver.is_online)}

    @staticmethod
    async def get_trip_history(
        db: AsyncSession,
        driver_id: str
    ) -> List[DriverTripHistoryItem]:
        res = await db.execute(
            select(DeliveryTrip)
            .where(DeliveryTrip.driver_id == driver_id)
            .order_by(desc(DeliveryTrip.created_at))
            .limit(50)
        )
        trips = res.scalars().all()

        history_items = []
        for t in trips:
            status_str = t.status.value if hasattr(t.status, "value") else str(t.status)
            history_items.append(
                DriverTripHistoryItem(
                    tripId=t.id,
                    orderId=t.order_id,
                    pickupAddress=t.pickup_address,
                    dropAddress=t.drop_address,
                    distanceKm=t.distance_km,
                    tripFare=t.trip_fare,
                    tipAmount=t.tip_amount,
                    totalEarned=t.trip_fare + t.tip_amount,
                    status=status_str,
                    completedAt=t.completed_at.isoformat() if t.completed_at else None,
                    vehicleType=t.vehicle_type
                )
            )

        return history_items

    @staticmethod
    async def report_trip_exception(
        db: AsyncSession,
        driver_id: str,
        req: DriverExceptionReportRequest
    ) -> Dict[str, Any]:
        res = await db.execute(select(DeliveryTrip).where(DeliveryTrip.id == req.tripId))
        trip = res.scalars().first()
        if not trip:
            return {"success": False, "message": "Trip not found"}

        if trip.driver_id != driver_id:
            return {"success": False, "message": "Access denied to trip"}

        from app.services.audit_service import audit_service
        from app.models.audit_log import AuditAction
        await audit_service.log_action(
            db=db,
            actor_id=driver_id,
            actor_role="driver",
            action=AuditAction.TRIP_EXCEPTION_REPORTED,
            target_id=req.tripId,
            target_type="delivery_trip",
            context={
                "exceptionType": req.exceptionType,
                "description": req.description,
                "orderId": trip.order_id
            }
        )

        from app.core.websocket import manager, EventType
        try:
            admins = await db.scalars(select(User.id).where(User.role == UserRole.ADMIN, User.is_active.is_(True)))
            event = {
                "event": EventType.SYSTEM_ALERT,
                "data": {
                    "alertType": "DRIVER_EXCEPTION",
                    "tripId": trip.id,
                    "orderId": trip.order_id,
                    "driverId": driver_id,
                    "exceptionType": req.exceptionType,
                    "description": req.description
                }
            }
            for admin_id in admins:
                await manager.send_personal_message(event, admin_id)
        except Exception:
            pass

        return {
            "success": True,
            "tripId": req.tripId,
            "exceptionType": req.exceptionType,
            "message": "Exception recorded and dispatched to operations supervisor"
        }

    @staticmethod
    async def update_location_telemetry(
        db: AsyncSession,
        driver_id: str,
        req: DriverLocationUpdateRequest
    ) -> Dict[str, Any]:
        now = datetime.now(timezone.utc)
        gps_data = {
            "lat": req.latitude,
            "lng": req.longitude,
            "speed": req.speedKmh,
            "heading": req.heading,
            "timestamp": now.isoformat()
        }

        driver = (await db.execute(select(User).where(User.id == driver_id))).scalars().first()
        if driver is None:
            raise HTTPException(status_code=404, detail="Driver not found")
        driver.latitude = req.latitude
        driver.longitude = req.longitude
        driver.location_updated_at = now

        active_trip = (await db.execute(
            select(DeliveryTrip).where(
                DeliveryTrip.driver_id == driver_id,
                DeliveryTrip.status.in_(dispatch_service.ACTIVE_TRIP_STATUSES),
            )
        )).scalars().first()
        if active_trip:
            active_trip.current_gps = gps_data
        await db.commit()

        if active_trip and driver.is_active and driver.is_verified and driver.is_online:
            # Live position goes only to the buyer whose order this trip serves.
            from app.core.websocket import manager, EventType
            order = (await db.execute(select(Order).where(Order.id == active_trip.order_id))).scalars().first()
            if order:
                try:
                    await manager.send_personal_message({
                        "event": EventType.DRIVER_LOCATION_UPDATE,
                        "data": {
                            "orderId": order.id,
                            "tripId": active_trip.id,
                            "gps": gps_data
                        }
                    }, order.user_id)
                except Exception:
                    pass

        return {"updated": True, "gps": gps_data, "tripId": active_trip.id if active_trip else None}

    @staticmethod
    async def update_trip_status(
        db: AsyncSession,
        req: UpdateTripStatusRequest,
        driver_id: str
    ) -> bool:
        if req.status not in DRIVER_SETTABLE_STATUSES:
            raise HTTPException(
                status_code=400,
                detail="Delivery completion requires customer OTP verification"
            )

        res = await db.execute(select(DeliveryTrip).where(DeliveryTrip.id == req.tripId))
        trip = res.scalars().first()
        if not trip:
            return False

        await db.execute(update(Order).where(Order.id == trip.order_id).values(id=Order.id))
        order = await db.get(Order, trip.order_id, populate_existing=True)
        await db.refresh(trip)

        # Trips are only given to a driver through an accepted dispatch offer.
        if trip.driver_id != driver_id:
            return False

        if not order or order.status not in DISPATCHABLE_ORDER_STATUSES or trip.status not in TRIP_PROGRESSION:
            raise HTTPException(status_code=409, detail="This trip is closed")
        pending_refund = await db.scalar(select(PaymentRefund.id).where(
            PaymentRefund.order_id == order.id, PaymentRefund.status.in_(("submitting", "pending")),
        ).limit(1))
        if pending_refund:
            raise HTTPException(status_code=409, detail="Operations is resolving a refund for this order")

        current_index = TRIP_PROGRESSION.index(trip.status)
        requested_index = TRIP_PROGRESSION.index(req.status)
        if requested_index != current_index + 1:
            raise HTTPException(
                status_code=400,
                detail=f"Trip cannot move from {trip.status.value} to {req.status.value}"
            )

        if req.status == TripStatus.LOADED:
            if order.status != OrderStatus.PACKING:
                raise HTTPException(status_code=409, detail="The depot needs to mark the materials ready before pickup")
        if req.status in (TripStatus.LOADED, TripStatus.IN_TRANSIT, TripStatus.ARRIVED_AT_SITE):
            order.status = OrderStatus.OUT_FOR_DELIVERY
        trip.status = req.status
        if req.status == TripStatus.IN_TRANSIT:
            record_order_update(db, order, 'in_transit')
        elif req.status == TripStatus.ARRIVED_AT_SITE:
            record_order_update(db, order, 'arrived')
        if req.currentLat is not None and req.currentLng is not None:
            trip.current_gps = {"lat": req.currentLat, "lng": req.currentLng, "timestamp": datetime.now(timezone.utc).isoformat()}
        await db.commit()

        from app.core.websocket import manager, EventType
        event_data = {
            "orderId": order.id, "orderStatus": order.status.value, "tripId": trip.id,
            "tripStatus": trip.status.value, "gps": trip.current_gps, "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        try:
            await manager.send_personal_message({"event": EventType.ORDER_STATUS_UPDATE, "data": event_data}, order.user_id)
            await manager.send_personal_message({"event": EventType.TRIP_STATUS_UPDATE, "data": {
                "orderId": order.id, "tripId": trip.id, "tripStatus": trip.status.value, "timestamp": event_data["timestamp"],
            }}, driver_id)
        except Exception:
            pass
        return True

from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field, model_validator
from app.models.delivery import TripStatus


class DriverFeedCompositeResponse(BaseModel):
    driverId: str
    driverName: str
    vehicleType: Optional[str] = None
    vehicleRegNumber: Optional[str] = None
    isOnline: bool
    todayEarnings: float
    todayTripsCount: int
    activeTrip: Optional[Dict[str, Any]] = None
    availableTrips: List[Dict[str, Any]] = []
    weeklyPayoutSummary: Dict[str, Any]


class DriverProfileResponse(BaseModel):
    # Every field is null until the driver or admin has recorded it.
    driverId: str
    name: str
    phone: str
    email: Optional[str] = None
    isOnline: bool
    isVerified: bool
    verificationReason: Optional[str] = None
    licenseNumberMasked: Optional[str] = None
    vehicleType: Optional[str] = None
    vehicleRegNumber: Optional[str] = None
    payloadCapacityTons: Optional[float] = None
    completedTripsLifetime: int = 0


class DriverProfileUpdateRequest(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    vehicleType: Optional[str] = None
    vehicleRegNumber: Optional[str] = None
    payloadCapacityTons: Optional[float] = None


class DriverTripHistoryItem(BaseModel):
    tripId: str
    orderId: str
    pickupAddress: str
    dropAddress: str
    distanceKm: float
    tripFare: float
    tipAmount: float
    totalEarned: float
    status: str
    completedAt: Optional[str] = None
    vehicleType: Optional[str] = None


class DriverExceptionReportRequest(BaseModel):
    tripId: str
    exceptionType: str
    description: str
    photoEvidenceUrl: Optional[str] = None


class DriverLocationUpdateRequest(BaseModel):
    tripId: Optional[str] = None
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    speedKmh: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    heading: Optional[float] = Field(default=None, ge=0, le=360, allow_inf_nan=False)


class UpdateTripStatusRequest(BaseModel):
    tripId: str
    status: TripStatus
    currentLat: Optional[float] = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    currentLng: Optional[float] = Field(default=None, ge=-180, le=180, allow_inf_nan=False)

    @model_validator(mode='after')
    def validate_coordinates(self):
        if (self.currentLat is None) != (self.currentLng is None):
            raise ValueError('Latitude and longitude must be provided together')
        return self


class DeliveryOtpRequest(BaseModel):
    tripId: str


class VerifyDeliveryOtpRequest(BaseModel):
    tripId: str
    otp: str

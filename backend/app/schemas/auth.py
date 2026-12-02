from typing import Annotated, Optional, List, Dict, Any
from pydantic import BaseModel, EmailStr, ConfigDict, Field, StringConstraints, field_validator
from app.models.user import UserRole


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: str
    name: str
    email: str
    phone: str
    role: UserRole


class TokenPayload(BaseModel):
    sub: Optional[str] = None


class LoginRequest(BaseModel):
    phone_or_email: str
    password: str


class PasswordRecoveryRequest(BaseModel):
    email: EmailStr


class PasswordRecoveryConfirm(BaseModel):
    email: EmailStr
    code: str = Field(pattern=r'^[0-9]{6}$')
    new_password: str = Field(min_length=8, max_length=72)

    @field_validator('new_password')
    @classmethod
    def check_password_bytes(cls, value):
        if len(value.encode('utf-8')) > 72:
            raise ValueError('Password must not exceed 72 UTF-8 bytes')
        return value


class RegisterRequest(BaseModel):
    name: str
    email: EmailStr
    phone: str
    password: str = Field(min_length=8, max_length=128)
    role: UserRole = UserRole.BUYER
    site_address: Optional[str] = None
    pincode: Optional[str] = None


class VendorOnboardingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    owner_name: str
    store_name: str
    email: EmailStr
    phone: str
    password: str = Field(min_length=8, max_length=128)
    address: str
    pincode: str
    city: Optional[str] = "Kochi"
    main_category: Optional[str] = "All Hardware & Building Materials"
    gstin: str
    pan_number: Optional[str] = None
    trade_license: Optional[str] = None
    min_order_value: Optional[int] = 1000


class DriverOnboardingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    email: EmailStr
    phone: str
    password: str = Field(min_length=8, max_length=128)
    vehicle_type: str
    vehicle_reg_number: str
    payload_capacity_tons: Optional[float] = 2.5
    driver_license: str
    license_expiry: Optional[str] = None
    city: Optional[str] = "Kochi"


class OnboardingResponse(BaseModel):
    user_id: str
    status: str = "pending_approval"
    role: UserRole
    email: str
    message: str


class AddressItem(BaseModel):
    id: str
    label: str
    address: str
    pincode: str


class BuyerProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class BuyerSiteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    address: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    pincode: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[1-9][0-9]{5}$")]


class UserResponse(BaseModel):
    id: str
    name: str
    email: str
    phone: str
    role: UserRole
    is_verified: bool
    saved_addresses: List[Dict[str, Any]] = []
    merchant_id: Optional[str] = None
    proof_documents: Optional[Dict[str, Any]] = None

    model_config = ConfigDict(from_attributes=True)

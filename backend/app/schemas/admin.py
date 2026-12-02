from datetime import datetime
from typing import List, Dict, Any, Literal, Optional
from pydantic import BaseModel, Field, field_validator
from app.schemas.buyer import MAX_LINE_QUANTITY


class AdminReturnReceiptRequest(BaseModel):
    orderItemId: str = Field(min_length=1, max_length=50)
    quantity: int = Field(strict=True, ge=1, le=MAX_LINE_QUANTITY)
    disposition: Literal['restocked', 'damaged']
    note: str = Field(min_length=3, max_length=500)
    confirmReceived: Literal[True]

    @field_validator('note')
    @classmethod
    def clean_note(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 3:
            raise ValueError('Please describe the received material')
        return value


class AdminDamagedStockActionRequest(BaseModel):
    quantity: int = Field(strict=True, ge=1, le=MAX_LINE_QUANTITY)
    action: Literal['restocked', 'disposed']
    note: str = Field(min_length=3, max_length=500)
    confirmAction: Literal[True]

    @field_validator('note')
    @classmethod
    def clean_note(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 3:
            raise ValueError('Please describe the action taken')
        return value


class AdminOverviewCompositeResponse(BaseModel):
    totalGmv: float
    platformRevenue: float
    netSettlements: float
    totalOrders: int
    ordersByStatus: Dict[str, int]
    merchantsStats: Dict[str, int]
    driversStats: Dict[str, int]
    productsCount: int
    lowStockCount: int
    pendingBoqQuotes: int
    todaysTonnageDispatched: float
    categoryBreakdown: List[Dict[str, Any]] = []
    recentOrders: List[Dict[str, Any]]
    merchantRoster: List[Dict[str, Any]]
    liveCommodityRates: List[Dict[str, Any]]
    systemHealth: Dict[str, Any]
    failedPaymentsCount: int


class UpdateCommodityRateRequest(BaseModel):
    id: str
    wholesale_rate: float
    trend: Optional[str] = "stable"
    change_percent: Optional[float] = 0.0


class ToggleMerchantRequest(BaseModel):
    merchantId: str
    field: Optional[str] = "verified"


class AdminMerchantVerifyRequest(BaseModel):
    merchantId: str
    verified: bool
    is_online: Optional[bool] = True
    reason: Optional[str] = None


class AdminMerchantUpdateRequest(BaseModel):
    name: Optional[str] = None
    owner_name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None
    pincode: Optional[str] = None
    min_order_value: Optional[int] = None
    delivery_eta_minutes: Optional[int] = None
    gstin: Optional[str] = None
    bank_account: Optional[str] = None


class AdminOrderStatusUpdateRequest(BaseModel):
    status: str
    reason: Optional[str] = None


class AdminOrderReassignDriverRequest(BaseModel):
    driverId: str
    reason: Optional[str] = None


class AdminProductCreateRequest(BaseModel):
    title: str
    category: str
    brand: str
    price: float = Field(ge=0.01, le=1_000_000_000, allow_inf_nan=False)
    unit: str
    moq: int = Field(1, strict=True, ge=1, le=MAX_LINE_QUANTITY)
    weight_spec: Optional[str] = "Standard"
    image: str
    grade: Optional[str] = None
    gauge: Optional[str] = None
    weight_kg: float = Field(50.0, gt=0, allow_inf_nan=False)
    stock_qty: int = Field(500, strict=True, ge=0, le=2_147_483_647)
    merchant_id: Optional[str] = None


class AdminProductUpdateRequest(BaseModel):
    title: Optional[str] = None
    category: Optional[str] = None
    brand: Optional[str] = None
    price: Optional[float] = Field(None, ge=0.01, le=1_000_000_000, allow_inf_nan=False)
    unit: Optional[str] = None
    moq: Optional[int] = Field(None, strict=True, ge=1, le=MAX_LINE_QUANTITY)
    weight_spec: Optional[str] = None
    image: Optional[str] = None
    grade: Optional[str] = None
    gauge: Optional[str] = None
    weight_kg: Optional[float] = Field(None, gt=0, allow_inf_nan=False)
    stock_qty: Optional[int] = Field(None, strict=True, ge=0, le=2_147_483_647)
    merchant_id: Optional[str] = None


class AdminProductRejectRequest(BaseModel):
    reason: str


class AdminCategorySaveRequest(BaseModel):
    id: Optional[str] = None
    title: str
    subtitle: Optional[str] = "Wholesale Material Supplies"
    icon_name: Optional[str] = "FaBoxesStacked"
    color_bg: Optional[str] = "bg-[#FF6500]"
    item_count: Optional[int] = 100
    trending_badge: Optional[str] = None
    image: Optional[str] = "/images/cement_aggregates.png"
    subcategories: Optional[List[str]] = []
    featured_brands: Optional[List[str]] = []


class AdminVerificationDecisionRequest(BaseModel):
    approve: bool
    # Required when rejecting; the applicant sees it on their panel.
    reason: Optional[str] = Field(None, min_length=5, max_length=500)


class AdminUserToggleRequest(BaseModel):
    userId: str
    field: str = "is_active"


class AdminTripStatusUpdateRequest(BaseModel):
    tripId: str
    status: str


class AdminRefundProcessRequest(BaseModel):
    orderId: str
    amount: Optional[float] = Field(None, gt=0, allow_inf_nan=False)
    reason: str


class AdminBoqQuoteUpdateRequest(BaseModel):
    status: Literal["under_review", "quoted", "rejected"]
    estimated_total: Optional[float] = Field(None, ge=0, le=1_000_000_000_000, allow_inf_nan=False)


class AdminDealSaveRequest(BaseModel):
    id: Optional[str] = None
    productId: Optional[str] = Field(None, min_length=1, max_length=50)
    dealRate: Optional[float] = Field(None, gt=0, allow_inf_nan=False)
    minQuantity: Optional[int] = Field(None, ge=1, le=MAX_LINE_QUANTITY)
    expiresAt: Optional[datetime] = None
    status: Optional[Literal["pending", "approved", "rejected"]] = None


class AdminDisputeUpdateRequest(BaseModel):
    status: Literal["under_investigation", "resolved", "resolved_refund", "resolved_merchant_credit", "dismissed"]
    resolutionNotes: str = Field(max_length=2000)


class AdminDisputeRefundRequest(BaseModel):
    amountPaise: int = Field(strict=True, gt=0, le=100_000_000_000_000)
    reason: str = Field(min_length=3, max_length=500)


class AdminNotificationTemplateUpdateRequest(BaseModel):
    templateId: str
    subject: Optional[str] = None
    bodyText: str
    isActive: bool = True


class AdminSettingsUpdateRequest(BaseModel):
    platformCommissionPercent: Optional[float] = Field(None, ge=0, le=100, allow_inf_nan=False)
    defaultGstPercent: Optional[float] = None
    serviceRadiusKm: Optional[float] = None
    autoDispatchEnabled: Optional[bool] = None
    maintenanceMode: Optional[bool] = None

    @field_validator('defaultGstPercent')
    @classmethod
    def tax_rate_is_not_configurable(cls, value):
        if value is not None and value != 18:
            raise ValueError('Checkout currently uses a fixed 18% estimate; configurable tax rates are not available yet')
        return value

from datetime import datetime
from decimal import Decimal
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field, field_validator, model_validator
from app.services.money import paise
from app.schemas.buyer import MAX_LINE_QUANTITY


class VendorDashboardCompositeResponse(BaseModel):
    merchantId: str
    storeName: str
    isOnline: bool
    verified: bool
    walletBalance: float
    todayRevenue: float
    grossSales: float
    platformFees: float
    netSettlementBalance: float
    ordersAwaitingActionCount: int
    ordersPreparingCount: int
    ordersReadyPickupCount: int
    ordersFulfilledCount: int
    lowStockCount: int
    recentOrders: List[Dict[str, Any]]
    inventoryOverview: List[Dict[str, Any]]
    quickStats: Dict[str, Any]


class StockUpdateRequest(BaseModel):
    productId: str
    newStockQty: int = Field(..., strict=True, ge=0, le=2_147_483_647)
    newPrice: Optional[float] = Field(None, ge=0.01, le=1_000_000_000, allow_inf_nan=False)
    reason: Optional[str] = "Manual stock reconciliation"


class VendorOrderUpdateRequest(BaseModel):
    orderId: str
    status: str
    reason: Optional[str] = None


class VendorProfileUpdateRequest(BaseModel):
    # GSTIN and bank account are deliberately not editable by vendors. Changing
    # them redirects settlements, so they go through admin verification instead.
    name: Optional[str] = None
    owner_name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None
    pincode: Optional[str] = None
    min_order_value: Optional[int] = Field(None, ge=0)
    delivery_eta_minutes: Optional[int] = Field(None, ge=0)
    # Store location for driver dispatch: drivers are matched within 15 km of this point.
    latitude: Optional[float] = Field(None, ge=-90, le=90)
    longitude: Optional[float] = Field(None, ge=-180, le=180)


class VendorProductCreateRequest(BaseModel):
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


class VendorProductUpdateRequest(BaseModel):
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


class VendorStockAdjustRequest(BaseModel):
    productId: str
    adjustmentQty: int = Field(strict=True, ge=-2_147_483_647, le=2_147_483_647)
    reason: str = Field(min_length=1, max_length=500)


class QuoteMaterialLine(BaseModel):
    description: str = Field(min_length=1, max_length=200)
    quantity: Decimal = Field(gt=0, le=1000000, max_digits=12, decimal_places=3, allow_inf_nan=False)
    unit: str = Field(min_length=1, max_length=30)
    lineAmountPaise: int = Field(strict=True, ge=1, le=100_000_000_000_000)
    substituteFor: Optional[str] = Field(None, max_length=200)

    @field_validator('description', 'unit', 'substituteFor')
    @classmethod
    def clean_text(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError('Enter a value or leave the optional field empty')
        return value


class QuoteDetailedTerms(BaseModel):
    items: List[QuoteMaterialLine] = Field(min_length=1, max_length=30)
    deliveryChargePaise: int = Field(strict=True, ge=0, le=100_000_000_000_000)
    taxPaise: int = Field(strict=True, ge=0, le=100_000_000_000_000)
    deliveryDays: int = Field(strict=True, ge=1, le=365)


class VendorBoqQuoteSubmitRequest(BaseModel):
    quoteId: str
    estimatedTotal: float = Field(ge=0.01, le=1_000_000_000_000, allow_inf_nan=False)
    notes: Optional[str] = Field(None, max_length=1000)
    validForDays: int = Field(strict=True, ge=1, le=30)
    detailedTerms: Optional[QuoteDetailedTerms] = None

    @field_validator('estimatedTotal')
    @classmethod
    def validate_currency_precision(cls, value: float) -> float:
        amount = Decimal(str(value)) * 100
        if amount != amount.to_integral_value():
            raise ValueError('Quoted total must have at most two decimal places')
        return value

    @model_validator(mode='after')
    def validate_breakdown(self):
        if self.detailedTerms:
            total = (sum(item.lineAmountPaise for item in self.detailedTerms.items)
                     + self.detailedTerms.deliveryChargePaise + self.detailedTerms.taxPaise)
            if total != paise(self.estimatedTotal):
                raise ValueError('Material amounts, delivery charge and tax must add up to the quoted total')
        return self


class VendorDealProposeRequest(BaseModel):
    productId: str = Field(..., min_length=1, max_length=50)
    dealRate: float = Field(..., gt=0, allow_inf_nan=False)
    minQuantity: int = Field(..., ge=1, le=MAX_LINE_QUANTITY)
    expiresAt: datetime

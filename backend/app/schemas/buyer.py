from datetime import datetime
from typing import Annotated, List, Optional, Dict, Any, Literal
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from app.models.order import OrderStatus

MAX_LINE_QUANTITY = 10000

PaymentMode = Literal["Cash on Unloading", "Wholesale B2B Credit", "Online Payment (Razorpay)"]
DeliveryPincode = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[1-9][0-9]{5}$")]


class CommodityRateSchema(BaseModel):
    id: str
    materialName: str
    unit: str
    wholesaleRate: float
    prevRate: float
    trend: str
    changePercent: float
    lastUpdated: str


class ProductPromotionSchema(BaseModel):
    id: str
    dealRate: float
    minQuantity: int
    expiresAt: datetime


class DealSchema(ProductPromotionSchema):
    productId: str
    material: str
    brand: str
    image: str
    originalRate: float
    unit: str
    discountPct: int
    minOrder: str
    badge: str
    badgeColor: str
    expiresInSeconds: int


class CategorySchema(BaseModel):
    id: str
    title: str
    subtitle: str
    iconName: str
    colorBg: str
    itemCount: int
    trendingBadge: Optional[str] = None
    image: str
    subcategories: List[str] = []
    featuredBrands: List[str] = []


class MerchantSchema(BaseModel):
    id: str
    name: str
    ownerName: str
    phone: str
    verified: bool
    rating: Optional[float] = None
    reviewsCount: int = 0
    distanceKm: Optional[float] = None
    deliveryEtaMinutes: Optional[int] = None
    minOrderValue: Optional[int] = None
    brands: List[str] = []
    mainCategory: Optional[str] = None
    address: str
    pincode: str
    isOnline: bool
    avatarUrl: Optional[str] = None


class ProductSchema(BaseModel):
    id: str
    title: str
    category: str
    brand: str
    price: float
    unit: str
    moq: int
    weightSpec: str
    image: str
    grade: Optional[str] = None
    gauge: Optional[str] = None
    weightKg: float
    stockQty: int = 500
    merchantId: Optional[str] = None
    promotions: List[ProductPromotionSchema] = Field(default_factory=list)


class BuyerHomeCompositeResponse(BaseModel):
    hero: Dict[str, Any]
    trendingDeals: List[DealSchema]
    categories: List[CategorySchema]
    nearbyMerchants: List[MerchantSchema]
    rateTicker: List[CommodityRateSchema]
    serviceRadiusKm: int = 20
    featuredProducts: List[ProductSchema] = []


class ProductDetailResponse(BaseModel):
    product: ProductSchema
    merchant: Optional[MerchantSchema] = None
    category: Optional[CategorySchema] = None
    relatedProducts: List[ProductSchema] = []


class BuyerCatalogCompositeResponse(BaseModel):
    products: List[ProductSchema]
    merchants: List[MerchantSchema]
    categories: List[CategorySchema]
    totalCount: int
    activeCategory: Optional[str] = None
    activeMerchant: Optional[str] = None
    priceRange: Dict[str, float]


class CartItemInput(BaseModel):
    productId: str = Field(min_length=1, max_length=50)
    quantity: int = Field(strict=True, gt=0, le=MAX_LINE_QUANTITY)


class DevelopmentTaxScenario(BaseModel):
    """Explicit test assumptions. This does not represent a verified tax determination."""
    model_config = ConfigDict(extra='forbid')
    placeOfSupplyStateCode: str = Field(pattern=r'^[0-9]{2}$')
    taxTreatment: Literal['cgst_sgst', 'cgst_utgst', 'igst']
    freightTaxRateBps: int = Field(strict=True, ge=0, le=10000)


class OrderCalculationRequest(BaseModel):
    items: List[CartItemInput] = Field(min_length=1, max_length=100)
    pincode: DeliveryPincode = "682030"
    deliveryAddress: Optional[str] = Field(None, max_length=255)
    distanceKm: float = Field(3.5, ge=0, le=20050, allow_inf_nan=False)
    craneNeeded: bool = False
    merchantId: Optional[str] = None
    deliveryLatitude: Optional[float] = Field(None, ge=-90, le=90)
    deliveryLongitude: Optional[float] = Field(None, ge=-180, le=180)
    developmentTaxScenario: Optional[DevelopmentTaxScenario] = None


class OrderCalculationResponse(BaseModel):
    itemsTotal: float
    totalWeightKg: float
    totalTonnage: float
    deliveryFee: float
    craneFee: float
    gstBreakdown: Dict[str, float]
    gstTotal: float
    grandTotal: float
    recommendedVehicle: str
    isDeliverable: bool = True
    taxCalculation: Literal['legacy_estimate', 'development_scenario'] = 'legacy_estimate'
    taxFingerprint: Optional[str] = None
    taxDetails: Optional[Dict[str, Any]] = None


class SiteConstraintsInput(BaseModel):
    roadWidth: str = "12ft+"
    craneNeeded: bool = False
    unloadingTimeSlot: str = "Morning (8 AM - 12 PM)"


class OrderCreateRequest(BaseModel):
    merchantId: str
    items: List[CartItemInput] = Field(min_length=1, max_length=100)
    deliveryAddress: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    pincode: DeliveryPincode
    siteConstraints: SiteConstraintsInput
    paymentMode: PaymentMode = "Cash on Unloading"
    deliveryLatitude: Optional[float] = Field(None, ge=-90, le=90)
    deliveryLongitude: Optional[float] = Field(None, ge=-180, le=180)
    expectedGrandTotal: Optional[float] = Field(None, ge=0, allow_inf_nan=False)
    developmentTaxScenario: Optional[DevelopmentTaxScenario] = None
    expectedTaxFingerprint: Optional[str] = Field(None, pattern=r'^[0-9a-f]{64}$')


class OrderDetailResponse(BaseModel):
    orderId: str
    invoiceNumber: str
    merchantName: str
    merchantPhone: str
    itemsTotal: float
    deliveryFee: float
    gstAmount: float
    grandTotal: float
    totalWeightKg: float
    status: OrderStatus
    deliveryAddress: str
    pincode: str
    createdAt: str
    items: List[Dict[str, Any]]
    driverTrip: Optional[Dict[str, Any]] = None


class BoqQuoteCreateRequest(BaseModel):
    projectName: str = Field(min_length=1, max_length=150)
    deliveryPincode: DeliveryPincode
    siteAddress: str = Field(min_length=1, max_length=255)
    rawMaterialsText: Optional[str] = Field(None, max_length=1000)
    merchantIds: List[str] = Field(default_factory=list, max_length=5)


class BoqQuoteResponse(BaseModel):
    id: str
    projectName: str
    deliveryPincode: str
    siteAddress: str
    rawMaterialsText: Optional[str] = None
    fileUrl: Optional[str] = None
    estimatedTotal: float = 0.0
    status: str = "under_review"
    createdAt: str
    hasAttachment: bool = False
    bids: List[Dict[str, Any]] = Field(default_factory=list)
    acceptedBidId: Optional[str] = None


class OrderCancelRequest(BaseModel):
    reason: Optional[str] = "Cancelled by buyer"


class OrderRatingRequest(BaseModel):
    rating: int = Field(..., ge=1, le=5)
    reviewText: Optional[str] = None


DISPUTE_ISSUE_TYPES = ("damaged_material", "wrong_material", "short_quantity", "late_delivery", "other")


class DisputeItemRequest(BaseModel):
    orderItemId: str = Field(min_length=1, max_length=50)
    quantity: int = Field(strict=True, ge=1, le=MAX_LINE_QUANTITY)


class DisputeCreateRequest(BaseModel):
    issueType: Literal["damaged_material", "wrong_material", "short_quantity", "late_delivery", "other"]
    description: str = Field(..., min_length=10, max_length=1000)
    items: list[DisputeItemRequest] = Field(default_factory=list, max_length=100)

from datetime import date
from typing import Literal, Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.api.deps import get_current_user
from app.models.user import User, UserRole
from app.models.merchant import HardwareMerchant
from app.models.platform import Dispute
from app.models.order import Order
from app.services.admin_service import AdminService
from app.services.audit_service import audit_service
from app.services.onboarding_documents import download_document, merchant_proofs
from app.services.promotion_service import get_promotion_skus
from app.schemas.admin import AdminVerificationDecisionRequest, AdminReturnReceiptRequest, AdminDamagedStockActionRequest
from app.services.return_receipts import record_return, record_damage_action
from app.schemas.dispute_message import DisputeMessageRequest
from app.services.dispute_messages import accessible_case, list_messages, send_message
from app.schemas.admin import (
    AdminOverviewCompositeResponse,
    UpdateCommodityRateRequest,
    ToggleMerchantRequest,
    AdminMerchantVerifyRequest,
    AdminMerchantUpdateRequest,
    AdminOrderStatusUpdateRequest,
    AdminOrderReassignDriverRequest,
    AdminProductCreateRequest,
    AdminProductUpdateRequest,
    AdminProductRejectRequest,
    AdminCategorySaveRequest,
    AdminUserToggleRequest,
    AdminTripStatusUpdateRequest,
    AdminRefundProcessRequest,
    AdminBoqQuoteUpdateRequest,
    AdminDealSaveRequest,
    AdminDisputeUpdateRequest,
    AdminDisputeRefundRequest,
    AdminNotificationTemplateUpdateRequest,
    AdminSettingsUpdateRequest
)
from app.schemas.common import ApiResponse
from app.schemas.cash import CashRemittanceRequest
from app.services.cash_reconciliation import cash_reconciliation_by_day, record_cash_movement
from app.services.payment_exceptions import get_payment_exceptions, retry_payment_exception
from app.services.payment_reconciliation import refund_order
from app.schemas.tax import ProductTaxProfile, SellerTaxProfile, TaxPreviewRequest
from app.services.tax_configuration import get_product_tax_profile, get_seller_profile, save_product_tax_profile, save_seller_profile
from app.services.tax_preview import preview_tax
from app.schemas.public_business import PublicBusinessInformation
from app.services.public_business import get_public_business, save_public_business
from app.services.price_history import list_base_price_history
from app.services.promotion_history import list_promotion_history
from app.schemas.test_credit import TestCreditAllocationRequest
from app.services.test_credit_allocation import eligible_test_credit, save_test_credit
from app.services.test_credit_preview import render_test_credit
from app.models.product import Product

router = APIRouter(prefix="/admin", tags=["Admin BFF Endpoints"])


@router.get('/test-credit-allocations/{refund_id}', response_model=ApiResponse[dict])
async def get_test_credit_allocation(refund_id: str, current_user: User = Depends(get_current_user),
                                     db: AsyncSession = Depends(get_db)):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail='Admin role required')
    return ApiResponse(data=await eligible_test_credit(db, refund_id))


@router.post('/test-credit-allocations', response_model=ApiResponse[dict])
async def create_test_credit_allocation(req: TestCreditAllocationRequest, current_user: User = Depends(get_current_user),
                                        db: AsyncSession = Depends(get_db)):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail='Admin role required')
    return ApiResponse(data=await save_test_credit(db, req, current_user.id), message='Development allocation recorded')


@router.get('/test-credit-allocations/{refund_id}/preview')
async def download_test_credit_preview(refund_id: str, current_user: User = Depends(get_current_user),
                                       db: AsyncSession = Depends(get_db)):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail='Admin role required')
    result = await eligible_test_credit(db, refund_id)
    if not result['existing']:
        raise HTTPException(status_code=404, detail='No test allocation exists for this refund')
    return Response(render_test_credit(result['existing']), media_type='text/html', headers={
        'Content-Disposition': 'attachment; filename="test-credit-allocation.html"',
        'Cache-Control': 'private, no-store', 'Content-Security-Policy': "sandbox; default-src 'none'",
    })


@router.post('/tax/preview', response_model=ApiResponse[dict])
async def calculate_tax_preview(req: TaxPreviewRequest, current_user: User = Depends(get_current_user),
                                db: AsyncSession = Depends(get_db)):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail='Admin role required')
    return ApiResponse(data=await preview_tax(db, req), message='Simulation calculated')


@router.get('/public-business', response_model=ApiResponse[dict | None])
async def read_public_business(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail='Admin role required')
    return ApiResponse(data=await get_public_business(db))


@router.put('/public-business', response_model=ApiResponse[dict])
async def put_public_business(req: PublicBusinessInformation, current_user: User = Depends(get_current_user),
                              db: AsyncSession = Depends(get_db)):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail='Admin role required')
    try:
        result = await save_public_business(db, req, current_user.id)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail='Information changed concurrently. Reload and retry.') from None
    return ApiResponse(data=result, message='Public business information published')


@router.get('/tax/seller', response_model=ApiResponse[dict])
async def get_tax_seller(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail='Admin role required')
    return ApiResponse(data=await get_seller_profile(db), message='Seller tax profile retrieved')


@router.put('/tax/seller', response_model=ApiResponse[dict])
async def put_tax_seller(req: SellerTaxProfile, current_user: User = Depends(get_current_user),
                         db: AsyncSession = Depends(get_db)):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail='Admin role required')
    try:
        saved = await save_seller_profile(db, req, current_user.id)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail='Seller details changed concurrently. Reload and try again.') from None
    return ApiResponse(data=saved, message='Seller tax profile saved')


@router.get('/tax/products/{product_id}', response_model=ApiResponse[dict])
async def get_tax_product(product_id: str, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail='Admin role required')
    return ApiResponse(data=await get_product_tax_profile(db, product_id), message='Material tax profile retrieved')


@router.put('/tax/products/{product_id}', response_model=ApiResponse[dict])
async def put_tax_product(product_id: str, req: ProductTaxProfile, current_user: User = Depends(get_current_user),
                          db: AsyncSession = Depends(get_db)):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail='Admin role required')
    try:
        saved = await save_product_tax_profile(db, product_id, req, current_user.id)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail='Material tax details changed concurrently. Reload and try again.') from None
    return ApiResponse(data=saved, message='Material tax profile saved')


@router.get("/overview", response_model=ApiResponse[AdminOverviewCompositeResponse])
async def get_admin_overview(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    data = await AdminService.get_overview_composite(db)
    return ApiResponse(data=data, message="Admin overview data retrieved successfully")


@router.get("/orders", response_model=ApiResponse[dict])
async def get_admin_orders(
    status: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(25, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    data = await AdminService.get_orders(db, status, search, page, limit)
    return ApiResponse(data=data, message="Admin orders retrieved successfully")


@router.get("/orders/{order_id}", response_model=ApiResponse[dict])
async def get_admin_order_detail(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    data = await AdminService.get_order_detail(db, order_id)
    if not data:
        raise HTTPException(status_code=404, detail="Order not found")
    return ApiResponse(data=data, message="Order details retrieved successfully")


@router.post("/orders/{order_id}/status", response_model=ApiResponse[dict])
async def update_admin_order_status(
    order_id: str,
    req: AdminOrderStatusUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    success = await AdminService.update_order_status(db, order_id, req.status, req.reason, current_user.id)
    if not success:
        raise HTTPException(status_code=400, detail="Failed to update order status or invalid status transition")
    return ApiResponse(data={"updated": True, "orderId": order_id, "status": req.status}, message="Order status updated successfully")


@router.post("/orders/{order_id}/reassign-driver", response_model=ApiResponse[dict])
async def reassign_admin_order_driver(
    order_id: str,
    req: AdminOrderReassignDriverRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    success = await AdminService.reassign_order_driver(db, order_id, req.driverId, req.reason, current_user.id)
    if not success:
        raise HTTPException(status_code=400, detail="Failed to assign driver. Verify order trip and driver existence.")
    return ApiResponse(data={"reassigned": True, "orderId": order_id, "driverId": req.driverId}, message="Driver reassigned successfully")


@router.get("/merchants", response_model=ApiResponse[dict])
async def get_admin_merchants(
    status: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(25, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    data = await AdminService.get_merchants(db, status, search, page, limit)
    return ApiResponse(data=data, message="Merchants retrieved successfully")


@router.get("/merchants/{merchant_id}", response_model=ApiResponse[dict])
async def get_admin_merchant_detail(
    merchant_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    data = await AdminService.get_merchant_detail(db, merchant_id)
    if not data:
        raise HTTPException(status_code=404, detail="Merchant not found")
    return ApiResponse(data=data, message="Merchant details retrieved successfully")


@router.get("/merchants/{merchant_id}/proofs/{kind}")
async def download_merchant_proof(
    merchant_id: str,
    kind: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    merchant = await db.get(HardwareMerchant, merchant_id)
    if not merchant:
        raise HTTPException(status_code=404, detail="Merchant not found.")
    user = await db.scalar(select(User).where(User.merchant_id == merchant_id, User.role == UserRole.VENDOR))
    response = await download_document(db, kind, merchant_proofs(merchant, user), user.id if user else None, allow_legacy=True)
    await audit_service.log_admin_action(db, current_user.id, f"Downloaded {kind} proof", "merchant", merchant_id, request=request)
    return response


@router.post("/merchants/verify", response_model=ApiResponse[dict])
async def verify_admin_merchant(
    req: AdminMerchantVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    success = await AdminService.verify_merchant(db, req.merchantId, req.verified, req.is_online if req.is_online is not None else True, req.reason, current_user.id)
    if not success:
        raise HTTPException(status_code=404, detail="Merchant not found")
    return ApiResponse(data={"updated": True, "merchantId": req.merchantId, "verified": req.verified}, message="Merchant verification status updated")


@router.post("/merchants/{merchant_id}/update", response_model=ApiResponse[dict])
async def update_admin_merchant_profile(
    merchant_id: str,
    req: AdminMerchantUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    success = await AdminService.update_merchant(db, merchant_id, req.model_dump(exclude_unset=True), current_user.id)
    if not success:
        raise HTTPException(status_code=404, detail="Merchant not found")
    return ApiResponse(data={"updated": True, "merchantId": merchant_id}, message="Merchant profile updated successfully")


@router.post("/merchants/toggle", response_model=ApiResponse[dict])
async def toggle_merchant_status(
    req: ToggleMerchantRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    success = await AdminService.toggle_merchant(db, req.merchantId, req.field or "verified")
    if not success:
        raise HTTPException(status_code=404, detail="Merchant record not found")
    return ApiResponse(data={"toggled": True, "merchantId": req.merchantId, "field": req.field}, message="Merchant status toggled successfully")


@router.get("/products", response_model=ApiResponse[dict])
async def get_admin_products(
    category: Optional[str] = Query(None),
    brand: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    data = await AdminService.get_products(db, category, brand, search, status, page, limit)
    return ApiResponse(data=data, message="Products retrieved successfully")


@router.post("/products", response_model=ApiResponse[dict])
async def create_admin_product(
    req: AdminProductCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    res = await AdminService.create_product(db, req.model_dump(), current_user.id)
    return ApiResponse(data=res, message="Product created successfully")


@router.get('/products/{product_id}/price-history', response_model=ApiResponse[dict])
async def get_admin_price_history(product_id: str, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail='Admin role required')
    if not await db.get(Product, product_id):
        raise HTTPException(status_code=404, detail='Material SKU not found')
    return ApiResponse(data=await list_base_price_history(db, product_id))


@router.get('/products/{product_id}/stock-history', response_model=ApiResponse[dict])
async def get_admin_stock_history(product_id: str, current_user: User = Depends(get_current_user),
                                  db: AsyncSession = Depends(get_db)):
    from app.services.stock_history import list_movements
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail='Admin role required')
    if not await db.get(Product, product_id):
        raise HTTPException(status_code=404, detail='Material not found')
    return ApiResponse(data=await list_movements(db, product_id))


@router.get('/products/{product_id}/promotion-history', response_model=ApiResponse[dict])
async def get_admin_promotion_history(product_id: str, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail='Admin role required')
    if not await db.get(Product, product_id):
        raise HTTPException(status_code=404, detail='Material SKU not found')
    return ApiResponse(data=await list_promotion_history(db, product_id))


@router.put("/products/{product_id}", response_model=ApiResponse[dict])
async def update_admin_product(
    product_id: str,
    req: AdminProductUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    success = await AdminService.update_product(db, product_id, req.model_dump(exclude_unset=True), current_user.id)
    if not success:
        raise HTTPException(status_code=404, detail="Product not found")
    return ApiResponse(data={"updated": True, "productId": product_id}, message="Product updated successfully")


@router.delete("/products/{product_id}", response_model=ApiResponse[dict])
async def delete_admin_product(
    product_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    success = await AdminService.delete_product(db, product_id, current_user.id)
    if not success:
        raise HTTPException(status_code=404, detail="Product not found")
    return ApiResponse(data={"deleted": True, "archived": True, "productId": product_id}, message="Product archived")


@router.post("/products/{product_id}/approve", response_model=ApiResponse[dict])
async def approve_admin_product(
    product_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    success = await AdminService.approve_product(db, product_id, current_user.id)
    if not success:
        raise HTTPException(status_code=404, detail="Product not found")
    return ApiResponse(data={"approved": True, "productId": product_id}, message="Product approved successfully")


@router.post("/products/{product_id}/reject", response_model=ApiResponse[dict])
async def reject_admin_product(
    product_id: str,
    req: AdminProductRejectRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    success = await AdminService.reject_product(db, product_id, req.reason, current_user.id)
    if not success:
        raise HTTPException(status_code=404, detail="Product not found")
    return ApiResponse(data={"rejected": True, "productId": product_id, "reason": req.reason}, message="Product rejected successfully")


@router.get("/categories", response_model=ApiResponse[list])
async def get_admin_categories(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    data = await AdminService.get_categories(db)
    return ApiResponse(data=data, message="Categories retrieved successfully")


@router.post("/categories", response_model=ApiResponse[dict])
async def save_admin_category(
    req: AdminCategorySaveRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    await AdminService.save_category(db, req.model_dump(), current_user.id)
    return ApiResponse(data={"saved": True, "categoryId": req.id}, message="Category saved successfully")


@router.delete("/categories/{category_id}", response_model=ApiResponse[dict])
async def delete_admin_category(
    category_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    success = await AdminService.delete_category(db, category_id, current_user.id)
    if not success:
        raise HTTPException(status_code=404, detail="Category not found")
    return ApiResponse(data={"deleted": True, "categoryId": category_id}, message="Category deleted successfully")


@router.get("/buyers", response_model=ApiResponse[dict])
async def get_admin_buyers(
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(25, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    data = await AdminService.get_buyers(db, search, page, limit)
    return ApiResponse(data=data, message="Buyers retrieved successfully")


@router.post("/users/toggle", response_model=ApiResponse[dict])
async def toggle_admin_user_status(
    req: AdminUserToggleRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    success = await AdminService.toggle_user_status(db, req.userId, req.field, current_user.id)
    if not success:
        raise HTTPException(status_code=404, detail="User not found")
    return ApiResponse(data={"toggled": True, "userId": req.userId, "field": req.field}, message="User status toggled successfully")


@router.get("/drivers", response_model=ApiResponse[dict])
async def get_admin_drivers(
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(25, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    data = await AdminService.get_drivers(db, search, page, limit)
    return ApiResponse(data=data, message="Drivers retrieved successfully")


@router.get("/trips", response_model=ApiResponse[dict])
async def get_admin_trips(
    status: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(25, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    data = await AdminService.get_trips(db, status, search, page, limit)
    return ApiResponse(data=data, message="Dispatch trips retrieved successfully")


@router.post("/trips/status", response_model=ApiResponse[dict])
async def update_admin_trip_status(
    req: AdminTripStatusUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    success = await AdminService.update_trip_status(db, req.tripId, req.status, current_user.id)
    if not success:
        raise HTTPException(status_code=400, detail="Failed to update trip status")
    return ApiResponse(data={"updated": True, "tripId": req.tripId, "status": req.status}, message="Trip status updated successfully")


@router.get("/payments", response_model=ApiResponse[dict])
async def get_admin_payments(
    status: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(25, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    data = await AdminService.get_payments(db, status, search, page, limit)
    return ApiResponse(data=data, message="Payment records retrieved successfully")


@router.post("/payments/refund", response_model=ApiResponse[dict])
async def process_admin_refund(
    req: AdminRefundProcessRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    idempotency_key: str | None = Header(None, max_length=128),
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    refund = await AdminService.process_refund(db, req.orderId, req.amount, req.reason, current_user.id, idempotency_key)
    if not refund:
        raise HTTPException(status_code=404, detail="Order not found for refund")
    return ApiResponse(data=refund, message="Refund request recorded")


@router.get("/payments/exceptions", response_model=ApiResponse[dict])
async def list_admin_payment_exceptions(
    kind: Literal["event", "setup", "refund"] = "event",
    page: int = Query(1, ge=1, le=10000), limit: int = Query(15, ge=1, le=100),
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Admin role required")
    return ApiResponse(data=await get_payment_exceptions(db, kind, page, limit))


@router.post("/payments/exceptions/{kind}/{identifier}/check", response_model=ApiResponse[dict])
async def check_admin_payment_exception(
    kind: Literal["event", "setup", "refund"], identifier: str,
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Admin role required")
    result = await retry_payment_exception(db, kind, identifier, current_user.id)
    return ApiResponse(data={"result": result})


@router.post("/payments/{order_id}/cash-remittance", response_model=ApiResponse[dict])
async def reconcile_cash_remittance(
    order_id: str, req: CashRemittanceRequest,
    idempotency_key: str = Header(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$"),
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Admin role required")
    result = await record_cash_movement(db, order_id, current_user.id, "remittance", req.amountPaise, idempotency_key, reference=req.reference)
    return ApiResponse(data=result, message="Cash deposit reconciled")


@router.get("/payments/cash-reconciliation", response_model=ApiResponse[dict])
async def get_admin_cash_reconciliation(
    day: date, page: int = Query(1, ge=1, le=10000), limit: int = Query(15, ge=1, le=100),
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Admin role required")
    if not date(2000, 1, 1) <= day < date(9999, 1, 1):
        raise HTTPException(status_code=422, detail="Choose a valid reconciliation date")
    return ApiResponse(data=await cash_reconciliation_by_day(db, day, page, limit))


@router.get("/boq-quotes", response_model=ApiResponse[dict])
async def get_admin_boq_quotes(
    status: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(25, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    data = await AdminService.get_boq_quotes(db, status, page, limit)
    return ApiResponse(data=data, message="BOQ quotes retrieved successfully")


@router.post("/boq-quotes/{quote_id}/status", response_model=ApiResponse[dict])
async def update_admin_boq_quote_status(
    quote_id: str,
    req: AdminBoqQuoteUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    success = await AdminService.update_boq_quote(db, quote_id, req.status, req.estimated_total, current_user.id)
    if not success:
        raise HTTPException(status_code=404, detail="BOQ quote not found")
    return ApiResponse(data={"updated": True, "quoteId": quote_id, "status": req.status}, message="BOQ quote updated successfully")


@router.get("/commodity-rates", response_model=ApiResponse[list])
async def get_admin_commodity_rates(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    data = await AdminService.get_commodity_rates(db)
    return ApiResponse(data=data, message="Commodity rates retrieved successfully")


@router.post("/commodity-rates", response_model=ApiResponse[dict])
async def update_admin_commodity_rate(
    req: UpdateCommodityRateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    success = await AdminService.update_commodity_rate(
        db, req.id, req.wholesale_rate, req.trend or "stable", req.change_percent or 0.0, current_user.id
    )
    if not success:
        raise HTTPException(status_code=404, detail="Commodity rate record not found")
    return ApiResponse(data={"updated": True, "id": req.id, "newRate": req.wholesale_rate}, message="Commodity rate updated successfully")


@router.get("/deals", response_model=ApiResponse[list])
async def get_admin_deals(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    data = await AdminService.get_deals(db)
    return ApiResponse(data=data, message="Deals retrieved successfully")


@router.get("/deals/skus", response_model=ApiResponse[list])
async def get_admin_promotion_skus(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    return ApiResponse(data=await get_promotion_skus(db))


@router.post("/deals", response_model=ApiResponse[dict])
async def save_admin_deal(
    req: AdminDealSaveRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    await AdminService.save_deal(db, req, current_user.id)
    return ApiResponse(data={"saved": True}, message="Deal saved successfully")


@router.delete("/deals/{deal_id}", response_model=ApiResponse[dict])
async def delete_admin_deal(
    deal_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    success = await AdminService.delete_deal(db, deal_id, current_user.id)
    if not success:
        raise HTTPException(status_code=404, detail="Deal not found")
    return ApiResponse(data={"deleted": True, "dealId": deal_id}, message="Deal deleted successfully")


@router.get("/disputes", response_model=ApiResponse[list])
async def get_admin_disputes(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")

    data = await AdminService.get_disputes(db)
    return ApiResponse(data=data, message="Disputes retrieved successfully")


@router.post("/disputes/{dispute_id}", response_model=ApiResponse[dict])
async def update_admin_dispute(
    dispute_id: str,
    req: AdminDisputeUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    success = await AdminService.update_dispute(db, dispute_id, req.status, req.resolutionNotes, current_user.id)
    if not success:
        raise HTTPException(status_code=404, detail="Dispute not found")
    return ApiResponse(data={"updated": True, "disputeId": dispute_id}, message="Dispute updated successfully")


@router.post("/disputes/{dispute_id}/refund", response_model=ApiResponse[dict])
async def refund_admin_dispute(
    dispute_id: str, req: AdminDisputeRefundRequest,
    idempotency_key: str = Header(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$"),
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Admin role required")
    dispute = await db.get(Dispute, dispute_id)
    if not dispute:
        raise HTTPException(status_code=404, detail="Dispute not found")
    order = await db.get(Order, dispute.order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    refund = await refund_order(db, order, req.amountPaise, idempotency_key, current_user.id, req.reason, dispute_id=dispute_id)
    return ApiResponse(data={"id": refund.id, "reference": refund.provider_id or refund.id, "status": refund.status, "amountPaise": refund.amount})


@router.get('/disputes/{dispute_id}/messages', response_model=ApiResponse[dict])
async def get_dispute_messages(dispute_id: str, offset: int = Query(0, ge=0, le=100000),
                               limit: int = Query(50, ge=1, le=100), current_user: User = Depends(get_current_user),
                               db: AsyncSession = Depends(get_db)):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(403, 'Admin role required')
    case = await accessible_case(db, dispute_id, current_user)
    return ApiResponse(data=await list_messages(db, case, offset, limit))


@router.post('/disputes/{dispute_id}/messages', response_model=ApiResponse[dict])
async def post_dispute_message(dispute_id: str, req: DisputeMessageRequest,
                               idempotency_key: str = Header(min_length=1, max_length=128, pattern=r'^[A-Za-z0-9._:-]+$'),
                               current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(403, 'Admin role required')
    case = await accessible_case(db, dispute_id, current_user)
    return ApiResponse(data=await send_message(db, case, current_user, req.body, idempotency_key))


@router.post('/disputes/{dispute_id}/returns', response_model=ApiResponse[dict])
async def receive_dispute_return(dispute_id: str, req: AdminReturnReceiptRequest,
                                 idempotency_key: str = Header(min_length=1, max_length=128, pattern=r'^[A-Za-z0-9._:-]+$'),
                                 current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail='Admin role required')
    return ApiResponse(data=await record_return(db, dispute_id, req, idempotency_key, current_user.id),
                       message='Return receipt recorded')


@router.post('/return-receipts/{receipt_id}/damaged-actions', response_model=ApiResponse[dict])
async def handle_damaged_return(receipt_id: str, req: AdminDamagedStockActionRequest,
                                idempotency_key: str = Header(min_length=1, max_length=128, pattern=r'^[A-Za-z0-9._:-]+$'),
                                current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail='Admin role required')
    return ApiResponse(data=await record_damage_action(db, receipt_id, req, idempotency_key, current_user.id),
                       message='Damaged material action recorded')


@router.get("/templates", response_model=ApiResponse[list])
async def get_admin_notification_templates(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")

    data = await AdminService.get_notification_templates(db)
    return ApiResponse(data=data, message="Communication templates retrieved successfully")


@router.post("/templates/{template_id}", response_model=ApiResponse[dict])
async def update_admin_notification_template(
    template_id: str,
    req: AdminNotificationTemplateUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    success = await AdminService.update_notification_template(db, template_id, req.subject, req.bodyText, req.isActive, current_user.id)
    if not success:
        raise HTTPException(status_code=404, detail="Template not found")
    return ApiResponse(data={"updated": True, "templateId": template_id}, message="Communication template updated")


@router.get("/settings", response_model=ApiResponse[dict])
async def get_admin_settings(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")

    data = await AdminService.get_settings(db)
    return ApiResponse(data=data, message="Platform settings retrieved successfully")


@router.post("/settings", response_model=ApiResponse[dict])
async def update_admin_settings(
    req: AdminSettingsUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    data = await AdminService.update_settings(db, req.model_dump(exclude_unset=True), current_user.id)
    return ApiResponse(data=data, message="Platform settings updated successfully")


@router.get("/audit-logs", response_model=ApiResponse[list])
async def get_admin_audit_logs(
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    
    logs = await AdminService.get_audit_logs(db, limit)
    return ApiResponse(data=logs, message="Audit logs retrieved successfully")


@router.get("/verifications", response_model=ApiResponse[dict])
async def list_verification_queue(
    role: str = Query("vendor", pattern="^(vendor|driver)$"),
    status: str = Query("pending", pattern="^(pending|approved|rejected)$"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Vendors and drivers waiting for approval, or previously rejected with a reason."""
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    data = await AdminService.list_verification_queue(db, role, status)
    return ApiResponse(data=data, message="Verification queue retrieved")


@router.get("/verifications/{user_id}/proofs/{kind}")
async def download_applicant_proof(
    user_id: str,
    kind: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    applicant = await db.get(User, user_id)
    if not applicant or applicant.role not in (UserRole.VENDOR, UserRole.DRIVER):
        raise HTTPException(status_code=404, detail="Applicant not found.")
    proofs = applicant.proof_documents
    if applicant.role == UserRole.VENDOR and applicant.merchant_id:
        merchant = await db.get(HardwareMerchant, applicant.merchant_id)
        proofs = merchant_proofs(merchant, applicant)
    response = await download_document(db, kind, proofs, user_id, allow_legacy=True)
    await audit_service.log_admin_action(db, current_user.id, f"Downloaded {kind} proof", "user", user_id, request=request)
    return response


@router.post("/verifications/{user_id}/decision", response_model=ApiResponse[dict])
async def decide_verification(
    user_id: str,
    req: AdminVerificationDecisionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Access denied. Admin role required.")
    if not req.approve and not req.reason:
        raise HTTPException(status_code=400, detail="A reason is required when rejecting")
    try:
        email_sent = await AdminService.decide_verification(db, user_id, req.approve, req.reason, current_user.id)
    except LookupError:
        raise HTTPException(status_code=404, detail="Applicant not found") from None
    return ApiResponse(
        data={"userId": user_id, "approved": req.approve, "reason": None if req.approve else req.reason, "emailSent": email_sent},
        message="Applicant approved" if req.approve else "Applicant rejected with reason"
    )

import logging
import uuid
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_, update
from app.core.config import settings
from app.core.database import get_db
from app.core.rate_limit import limiter
from app.core.security import create_access_token, verify_password, get_password_hash
from app.models.user import User, UserRole
from app.models.merchant import HardwareMerchant
from app.schemas.auth import (
    LoginRequest,
    PasswordRecoveryRequest,
    PasswordRecoveryConfirm,
    BuyerProfileUpdate,
    BuyerSiteRequest,
    RegisterRequest,
    VendorOnboardingRequest,
    DriverOnboardingRequest,
    OnboardingResponse,
    Token,
    UserResponse
)
from app.schemas.common import ApiResponse
from app.api.deps import get_current_user
from app.services.audit_service import audit_service
from app.services import password_recovery
from app.services.onboarding_documents import (
    DRIVER_DOCUMENTS,
    VENDOR_DOCUMENTS,
    application_openapi,
    attach_documents,
    document_kinds,
    download_document,
    read_application,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post('/password-recovery/request', response_model=ApiResponse[dict])
@limiter.limit(settings.RATE_LIMIT_REGISTER)
async def request_password_recovery(request: Request, req: PasswordRecoveryRequest, background: BackgroundTasks,
                                    db: AsyncSession = Depends(get_db)):
    await password_recovery.request_recovery(db, str(req.email), background)
    return ApiResponse(data={'requested': True}, message='If an eligible account exists and email delivery is available, a code will be sent.')


@router.post('/password-recovery/confirm', response_model=ApiResponse[dict])
@limiter.limit(settings.RATE_LIMIT_LOGIN)
async def confirm_password_recovery(request: Request, req: PasswordRecoveryConfirm, db: AsyncSession = Depends(get_db)):
    if not await password_recovery.confirm_recovery(db, str(req.email), req.code, req.new_password):
        raise HTTPException(status_code=400, detail='The code is invalid or expired. Request a new code and try again.')
    return ApiResponse(data={'passwordUpdated': True}, message='Password updated. Sign in with your new password.')


@router.post("/login", response_model=ApiResponse[Token])
@limiter.limit(settings.RATE_LIMIT_LOGIN)
async def login(
    request: Request,
    req: LoginRequest,
    db: AsyncSession = Depends(get_db)
):
    stmt = select(User).where(
        or_(User.email == req.phone_or_email, User.phone == req.phone_or_email)
    )
    res = await db.execute(stmt)
    user = res.scalars().first()

    if not user or not verify_password(req.password, user.hashed_password):
        logger.warning("Failed login attempt for identifier: %s", req.phone_or_email)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect phone/email or password"
        )

    if not user.is_active:
        logger.warning("Inactive account login attempt: user_id=%s", user.id)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive. Please contact support."
        )

    if user.role in [UserRole.VENDOR, UserRole.DRIVER] and not user.is_verified:
        logger.warning("Unverified login attempt: user_id=%s, role=%s", user.id, user.role.value)
        if user.verification_reason:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Your application was not approved by MaterialHub Operations: {user.verification_reason}. Please contact support."
            )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your application is currently pending administrative verification. You will receive an email once approved."
        )

    access_token = create_access_token(subject=user.id, token_version=user.token_version or 0)
    token_data = Token(
        access_token=access_token,
        token_type="bearer",
        user_id=user.id,
        name=user.name,
        email=user.email,
        phone=user.phone,
        role=user.role
    )
    logger.info("User login successful: user_id=%s, role=%s", user.id, user.role.value)

    await audit_service.log_user_login(db, user, request)

    return ApiResponse(data=token_data, message="Login successful")


@router.post("/register", response_model=ApiResponse[Token])
@limiter.limit(settings.RATE_LIMIT_REGISTER)
async def register(
    request: Request,
    req: RegisterRequest,
    db: AsyncSession = Depends(get_db)
):
    if req.role in [UserRole.VENDOR, UserRole.DRIVER, UserRole.ADMIN]:
        logger.warning("Blocked self-registration attempt for privileged role: %s", req.role.value)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Please use the dedicated onboarding procedure for {req.role.value}."
        )

    stmt = select(User).where(or_(User.email == req.email, User.phone == req.phone))
    res = await db.execute(stmt)
    if res.scalars().first():
        logger.warning("Registration conflict: email/phone already registered")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User with this email or phone already exists"
        )

    saved_addresses = []
    if req.site_address:
        saved_addresses.append({
            "id": f"addr_{uuid.uuid4().hex[:6]}",
            "label": "Primary Construction Site",
            "address": req.site_address,
            "pincode": req.pincode or "682030"
        })

    new_user = User(
        id=f"u_{uuid.uuid4().hex[:8]}",
        email=req.email,
        phone=req.phone,
        name=req.name,
        hashed_password=get_password_hash(req.password),
        role=UserRole.BUYER,
        is_active=True,
        is_verified=True,
        saved_addresses=saved_addresses
    )
    db.add(new_user)
    await db.commit()
    await db.refresh(new_user)

    access_token = create_access_token(subject=new_user.id, token_version=new_user.token_version or 0)
    token_data = Token(
        access_token=access_token,
        token_type="bearer",
        user_id=new_user.id,
        name=new_user.name,
        email=new_user.email,
        phone=new_user.phone,
        role=new_user.role
    )
    logger.info("New buyer registered: user_id=%s", new_user.id)
    return ApiResponse(data=token_data, message="Buyer registered successfully")


@router.post(
    "/onboard/vendor", response_model=ApiResponse[OnboardingResponse], openapi_extra=application_openapi(VENDOR_DOCUMENTS)
)
@limiter.limit(settings.RATE_LIMIT_REGISTER)
async def onboard_vendor(
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    req, documents = await read_application(request, VendorOnboardingRequest, VENDOR_DOCUMENTS)
    stmt = select(User).where(or_(User.email == req.email, User.phone == req.phone))
    res = await db.execute(stmt)
    if res.scalars().first():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A user with this email or phone is already registered."
        )

    merchant_id = f"m_{uuid.uuid4().hex[:6]}"
    new_merchant = HardwareMerchant(
        id=merchant_id,
        name=req.store_name,
        owner_name=req.owner_name,
        phone=req.phone,
        email=req.email,
        address=req.address,
        pincode=req.pincode,
        verified=False,
        reviews_count=0,
        main_category=req.main_category,
        brands=[],
        is_online=False,
        gstin=req.gstin,
        pan_number=req.pan_number,
        trade_license=req.trade_license,
        min_order_value=req.min_order_value or 1000,
        wallet_balance=0.0
    )
    db.add(new_merchant)

    user_id = f"u_vendor_{uuid.uuid4().hex[:6]}"
    new_user = User(
        id=user_id,
        email=req.email,
        phone=req.phone,
        name=req.owner_name,
        hashed_password=get_password_hash(req.password),
        role=UserRole.VENDOR,
        merchant_id=merchant_id,
        is_active=True,
        is_verified=False
    )
    await save_application(db, new_user, documents)

    logger.info("Vendor onboarded awaiting approval: user_id=%s, merchant_id=%s", user_id, merchant_id)
    return ApiResponse(
        data=OnboardingResponse(
            user_id=new_user.id,
            status="pending_approval",
            role=new_user.role,
            email=new_user.email,
            message="Merchant application submitted successfully. Awaiting administrative review."
        ),
        message="Merchant application submitted successfully. Your account is pending administrative review. You will receive an email once approved."
    )


@router.post(
    "/onboard/driver", response_model=ApiResponse[OnboardingResponse], openapi_extra=application_openapi(DRIVER_DOCUMENTS)
)
@limiter.limit(settings.RATE_LIMIT_REGISTER)
async def onboard_driver(
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    req, documents = await read_application(request, DriverOnboardingRequest, DRIVER_DOCUMENTS)
    stmt = select(User).where(or_(User.email == req.email, User.phone == req.phone))
    res = await db.execute(stmt)
    if res.scalars().first():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A driver with this email or phone is already registered."
        )

    user_id = f"u_driver_{uuid.uuid4().hex[:6]}"
    new_user = User(
        id=user_id,
        email=req.email,
        phone=req.phone,
        name=req.name,
        hashed_password=get_password_hash(req.password),
        role=UserRole.DRIVER,
        vehicle_type=req.vehicle_type,
        vehicle_reg_number=req.vehicle_reg_number,
        payload_capacity_tons=req.payload_capacity_tons or 2.5,
        driver_license=req.driver_license,
        is_active=True,
        is_verified=False
    )
    await save_application(db, new_user, documents)

    logger.info("Driver onboarded awaiting approval: user_id=%s, vehicle=%s", user_id, req.vehicle_type)
    return ApiResponse(
        data=OnboardingResponse(
            user_id=new_user.id,
            status="pending_approval",
            role=new_user.role,
            email=new_user.email,
            message="Driver application submitted successfully. Awaiting administrative review."
        ),
        message="Driver application submitted successfully. Your account is pending administrative review. You will receive an email once approved."
    )


async def save_application(db: AsyncSession, user: User, documents: dict[str, tuple[str, bytes]]) -> None:
    # Commit the account, merchant (if any), and proofs as one transaction.
    db.add(user)
    try:
        await db.flush()
        user.proof_documents = attach_documents(db, user.id, documents)
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="This application conflicts with an existing account.") from None


@router.get("/me", response_model=ApiResponse[UserResponse])
async def get_my_profile(
    current_user: User = Depends(get_current_user)
):
    return ApiResponse(
        data=UserResponse(
            id=current_user.id,
            name=current_user.name,
            email=current_user.email,
            phone=current_user.phone,
            role=current_user.role,
            is_verified=current_user.is_verified,
            saved_addresses=current_user.saved_addresses or [],
            merchant_id=current_user.merchant_id,
            proof_documents={
                kind: f"{settings.API_V1_STR}/auth/me/proofs/{kind}"
                for kind in document_kinds(current_user.proof_documents, allow_legacy=False)
            }
        )
    )


@router.patch("/me", response_model=ApiResponse[UserResponse])
async def update_my_profile(
    req: BuyerProfileUpdate, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    if current_user.role != UserRole.BUYER:
        raise HTTPException(status_code=403, detail="Buyer account required")
    current_user.name = req.name
    await db.commit()
    return await get_my_profile(current_user)


async def lock_buyer_sites(db: AsyncSession, user: User) -> list[dict]:
    if user.role != UserRole.BUYER:
        raise HTTPException(status_code=403, detail="Buyer account required")
    await db.execute(update(User).where(User.id == user.id).values(id=User.id))
    await db.refresh(user)
    return user.saved_addresses or []


@router.post("/me/sites", response_model=ApiResponse[UserResponse])
async def add_my_site(
    req: BuyerSiteRequest, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    sites = await lock_buyer_sites(db, current_user)
    values = req.model_dump()
    if any(all(site.get(key) == value for key, value in values.items()) for site in sites):
        return await get_my_profile(current_user)
    if len(sites) >= 25:
        raise HTTPException(status_code=409, detail="A buyer can save up to 25 delivery sites")
    current_user.saved_addresses = [*sites, {"id": uuid.uuid4().hex, **values}]
    await db.commit()
    return await get_my_profile(current_user)


@router.put("/me/sites/{site_id}", response_model=ApiResponse[UserResponse])
async def edit_my_site(
    site_id: str, req: BuyerSiteRequest, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    sites = await lock_buyer_sites(db, current_user)
    if not any(site.get("id") == site_id for site in sites):
        raise HTTPException(status_code=404, detail="Delivery site not found")
    current_user.saved_addresses = [
        {**site, **req.model_dump()} if site.get("id") == site_id else site for site in sites
    ]
    await db.commit()
    return await get_my_profile(current_user)


@router.delete("/me/sites/{site_id}", response_model=ApiResponse[UserResponse])
async def delete_my_site(
    site_id: str, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    sites = await lock_buyer_sites(db, current_user)
    current_user.saved_addresses = [site for site in sites if site.get("id") != site_id]
    if len(current_user.saved_addresses) == len(sites):
        raise HTTPException(status_code=404, detail="Delivery site not found")
    await db.commit()
    return await get_my_profile(current_user)


@router.get("/me/proofs/{kind}")
async def get_my_proof(
    kind: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await download_document(db, kind, current_user.proof_documents, current_user.id, allow_legacy=False)


@router.post("/logout", response_model=ApiResponse[dict])
async def logout(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Ends the session: every token issued to this user before now stops working."""
    current_user.token_version = (current_user.token_version or 0) + 1
    await db.commit()
    logger.info("User signed out: user_id=%s", current_user.id)
    return ApiResponse(data={"loggedOut": True}, message="Signed out")

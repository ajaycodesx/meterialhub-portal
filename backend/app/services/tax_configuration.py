"""Store MaterialHub's seller profile without issuing tax documents."""
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import HTTPException

from app.models.audit_log import AuditAction
from app.models.platform import PlatformSetting
from app.models.product import Product
from app.schemas.tax import ProductTaxProfile, SellerTaxProfile
from app.services.audit_service import audit_service

SELLER_PROFILE_KEY = 'materialhub_seller_tax_profile'
PRODUCT_PROFILE_PREFIX = 'tax_product:'


async def get_seller_profile(db: AsyncSession) -> dict:
    row = await db.get(PlatformSetting, SELLER_PROFILE_KEY)
    return {'configured': row is not None, 'profile': row.value if row else None,
            'updatedAt': row.updated_at.isoformat() if row and row.updated_at else None,
            'invoicingAvailable': False}


async def save_seller_profile(db: AsyncSession, profile: SellerTaxProfile, actor_id: str) -> dict:
    row = await db.get(PlatformSetting, SELLER_PROFILE_KEY, with_for_update=True)
    before = row.value if row else None
    if row is None:
        row = PlatformSetting(key=SELLER_PROFILE_KEY, value=profile.model_dump())
        db.add(row)
    else:
        row.value = profile.model_dump()
    await audit_service.log_action(db, AuditAction.ADMIN_ACTION, actor_id, actor_role='admin',
                                   target_type='tax_settings', target_id='seller_profile',
                                   changes={'before': before, 'after': profile.model_dump()}, commit=False)
    await db.commit()
    await db.refresh(row)
    return {'configured': True, 'profile': row.value, 'updatedAt': row.updated_at.isoformat(),
            'invoicingAvailable': False}


async def get_product_tax_profile(db: AsyncSession, product_id: str) -> dict:
    if not await db.get(Product, product_id):
        raise HTTPException(status_code=404, detail='Material SKU not found')
    row = await db.get(PlatformSetting, f'{PRODUCT_PROFILE_PREFIX}{product_id}')
    return {'productId': product_id, 'profile': row.value if row else None, 'appliedToCheckout': False}


async def save_product_tax_profile(db: AsyncSession, product_id: str, profile: ProductTaxProfile, actor_id: str) -> dict:
    if not await db.get(Product, product_id):
        raise HTTPException(status_code=404, detail='Material SKU not found')
    key = f'{PRODUCT_PROFILE_PREFIX}{product_id}'
    row = await db.get(PlatformSetting, key, with_for_update=True)
    before = row.value if row else None
    if row is None:
        row = PlatformSetting(key=key, value=profile.model_dump())
        db.add(row)
    else:
        row.value = profile.model_dump()
    await audit_service.log_action(db, AuditAction.ADMIN_ACTION, actor_id, actor_role='admin',
                                   target_type='tax_product', target_id=product_id,
                                   changes={'before': before, 'after': profile.model_dump()}, commit=False)
    await db.commit()
    return {'productId': product_id, 'profile': profile.model_dump(), 'appliedToCheckout': False}

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditAction
from app.models.billing import BuyerBillingProfile
from app.models.user import User
from app.schemas.tax import BuyerBillingProfileInput
from app.services.audit_service import audit_service


def serialize(row: BuyerBillingProfile | None) -> dict:
    if row is None:
        return {'profile': None}
    return {'profile': {'legalName': row.legal_name, 'gstin': row.gstin, 'address': row.address,
                        'stateName': row.state_name, 'stateCode': row.state_code, 'pincode': row.pincode}}


async def get_profile(db: AsyncSession, user_id: str) -> dict:
    return serialize(await db.get(BuyerBillingProfile, user_id))


async def save_profile(db: AsyncSession, user_id: str, data: BuyerBillingProfileInput) -> dict:
    user = await db.scalar(select(User).where(User.id == user_id).with_for_update())
    if user is None:
        raise HTTPException(status_code=404, detail='Account not found')
    row = await db.get(BuyerBillingProfile, user_id)
    if row is None:
        row = BuyerBillingProfile(user_id=user_id)
        db.add(row)
    row.legal_name, row.gstin, row.address = data.legalName, data.gstin, data.address
    row.state_name, row.state_code, row.pincode = data.stateName, data.stateCode, data.pincode
    await audit_service.log_action(db, AuditAction.USER_UPDATED, user_id, actor_role='buyer',
                                   target_type='buyer_billing', target_id=user_id,
                                   changes={'billingProfileUpdated': True}, commit=False)
    await db.commit()
    return serialize(row)

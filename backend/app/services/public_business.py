"""Published information supplied by an administrator, with no invented defaults."""
from app.models.audit_log import AuditAction
from app.models.platform import PlatformSetting
from app.schemas.public_business import PublicBusinessInformation
from app.services.audit_service import audit_service
from sqlalchemy.ext.asyncio import AsyncSession

KEY = 'public_business_information'


async def get_public_business(db: AsyncSession):
    row = await db.get(PlatformSetting, KEY)
    return row.value if row else None


async def save_public_business(db: AsyncSession, data: PublicBusinessInformation, actor_id: str):
    row = await db.get(PlatformSetting, KEY, with_for_update=True)
    if row is None:
        row = PlatformSetting(key=KEY, value=data.model_dump())
        db.add(row)
    else:
        row.value = data.model_dump()
    await audit_service.log_action(db, AuditAction.ADMIN_ACTION, actor_id, actor_role='admin',
                                   target_type='public_business', target_id=KEY,
                                   changes={'published': True}, commit=False)
    await db.commit()
    return row.value

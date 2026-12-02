"""Email-code recovery for non-admin accounts; codes are single-use and short-lived."""
import hashlib
import hmac
import logging
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import BackgroundTasks

from app.core.config import settings
from app.core.security import get_password_hash
from app.models.audit_log import AuditAction
from app.models.platform import OtpCode
from app.models.user import User, UserRole
from app.services.audit_service import audit_service
from app.services.notification_service import notification_service

logger = logging.getLogger(__name__)
PURPOSE = 'password_recovery'
CODE_TTL = timedelta(minutes=10)
RESEND_COOLDOWN = timedelta(minutes=1)
MAX_ATTEMPTS = 3


def _digest(identifier: str, code: str) -> str:
    # The existing OTP column holds ten characters. A keyed MAC prevents an
    # offline dictionary attack against a leaked six-digit code database.
    return hmac.new(settings.SECRET_KEY.encode(), f'{identifier}:{code}'.encode(), hashlib.sha256).hexdigest()[:10]


async def _account(db: AsyncSession, email: str) -> User | None:
    accounts = (await db.scalars(select(User).where(func.lower(User.email) == email.lower()).limit(2))).all()
    if len(accounts) != 1:
        return None
    user = accounts[0]
    return user if user.is_active and user.role != UserRole.ADMIN else None


async def _send_code(email: str, code: str) -> None:
    sent = await notification_service.send_email(
        to_email=email,
        subject='MaterialHub password recovery code',
        html_content=f'<p>Your MaterialHub password recovery code is <strong>{code}</strong>.</p><p>It expires in 10 minutes. If you did not request it, ignore this email.</p>',
        plain_text_content=f'Your MaterialHub password recovery code is {code}. It expires in 10 minutes. If you did not request it, ignore this email.',
    )
    if not sent:
        logger.warning('Password recovery email could not be delivered')


async def request_recovery(db: AsyncSession, email: str, background: BackgroundTasks) -> None:
    user = await _account(db, email)
    if not user:
        return
    identifier = f'password_recovery_{user.id}'
    now = datetime.now(timezone.utc)
    row = await db.get(OtpCode, identifier, with_for_update=True)
    if row:
        expiry = row.expires_at.replace(tzinfo=timezone.utc) if row.expires_at.tzinfo is None else row.expires_at
        if expiry > now + CODE_TTL - RESEND_COOLDOWN:
            return
    code = f'{secrets.randbelow(1_000_000):06d}'
    if row is None:
        row = OtpCode(identifier=identifier)
        db.add(row)
    row.otp = _digest(identifier, code)
    row.purpose = PURPOSE
    row.expires_at = now + CODE_TTL
    row.attempts = 0
    row.extra = {}
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        return
    background.add_task(_send_code, user.email, code)


async def confirm_recovery(db: AsyncSession, email: str, code: str, new_password: str) -> bool:
    user = await _account(db, email)
    if not user:
        return False
    identifier = f'password_recovery_{user.id}'
    now = datetime.now(timezone.utc)
    valid = await db.execute(delete(OtpCode).where(
        OtpCode.identifier == identifier, OtpCode.purpose == PURPOSE,
        OtpCode.otp == _digest(identifier, code), OtpCode.expires_at > now,
        OtpCode.attempts < MAX_ATTEMPTS,
    ))
    if valid.rowcount != 1:
        await db.execute(update(OtpCode).where(
            OtpCode.identifier == identifier, OtpCode.purpose == PURPOSE,
            OtpCode.expires_at > now, OtpCode.attempts < MAX_ATTEMPTS,
        ).values(attempts=OtpCode.attempts + 1))
        await db.commit()
        return False
    changed = await db.execute(update(User).where(
        User.id == user.id, User.is_active.is_(True), User.role != UserRole.ADMIN,
    ).values(hashed_password=get_password_hash(new_password), token_version=func.coalesce(User.token_version, 0) + 1))
    if changed.rowcount != 1:
        await db.rollback()
        return False
    await audit_service.log_action(db, AuditAction.USER_UPDATED, user.id, actor_role=user.role.value,
                                   target_type='user', target_id=user.id,
                                   changes={'passwordReset': True}, commit=False)
    await db.commit()
    return True

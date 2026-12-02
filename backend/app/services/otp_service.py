"""OTP Service for MaterialHub.

Handles OTP generation, validation, and expiry for delivery verification
and other authentication purposes. Codes live in the database, so they survive
a restart and work when more than one server process is running.
"""

import logging
import secrets
from typing import Optional, Dict, Any
from datetime import datetime, timezone, timedelta

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.platform import OtpCode
from app.services.notification_service import notification_service

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


class OTPService:
    """Service for OTP generation and validation."""

    def __init__(self):
        self.otp_expiry_seconds = 300
        self.otp_length = 6

    def generate_otp(self) -> str:
        """Generate a 6-digit OTP."""
        return f"{secrets.randbelow(1000000):06d}"

    async def store_otp(
        self,
        db: AsyncSession,
        identifier: str,
        otp: str,
        purpose: str = "verification",
        metadata: Optional[Dict[str, Any]] = None
    ) -> None:
        """Store an OTP with an expiry time, replacing any earlier code for the same identifier."""
        expiry_time = datetime.now(timezone.utc) + timedelta(seconds=self.otp_expiry_seconds)

        row = await db.get(OtpCode, identifier)
        if row:
            row.otp = otp
            row.purpose = purpose
            row.expires_at = expiry_time
            row.attempts = 0
            row.extra = metadata or {}
        else:
            db.add(OtpCode(
                identifier=identifier,
                otp=otp,
                purpose=purpose,
                expires_at=expiry_time,
                attempts=0,
                extra=metadata or {},
            ))
        await db.commit()

        logger.info("OTP stored for identifier=%s, purpose=%s, expires_at=%s", identifier, purpose, expiry_time)

    async def get_stored_otp(self, db: AsyncSession, identifier: str) -> Optional[Dict[str, Any]]:
        """Return the stored OTP if it exists and has not expired."""
        row = await db.get(OtpCode, identifier)
        if not row:
            return None

        if datetime.now(timezone.utc) > _aware(row.expires_at):
            logger.info("OTP expired for identifier=%s", identifier)
            await db.delete(row)
            await db.commit()
            return None

        return {
            "otp": row.otp,
            "purpose": row.purpose,
            "expires_at": _aware(row.expires_at).isoformat(),
            "attempts": row.attempts,
            "metadata": row.extra or {},
        }

    async def validate_otp(
        self,
        db: AsyncSession,
        identifier: str,
        otp: str,
        purpose: str = "verification",
        *,
        commit_success: bool = True,
    ) -> bool:
        """Check a submitted code. A correct code is used up; a wrong one counts as an attempt."""
        row = await db.get(OtpCode, identifier, with_for_update=True)
        if not row or datetime.now(timezone.utc) > _aware(row.expires_at):
            if row:
                await db.delete(row)
                await db.commit()
            logger.warning("OTP validation failed: no valid OTP found for identifier=%s", identifier)
            return False

        if row.purpose != purpose:
            logger.warning("OTP validation failed: purpose mismatch for identifier=%s", identifier)
            return False

        if row.attempts >= MAX_ATTEMPTS:
            logger.warning("OTP validation failed: max attempts exceeded for identifier=%s", identifier)
            await db.delete(row)
            await db.commit()
            return False

        row.attempts += 1

        if secrets.compare_digest(row.otp, otp):
            logger.info("OTP validated successfully for identifier=%s", identifier)
            await db.delete(row)
            if commit_success:
                await db.commit()
            return True

        await db.commit()
        logger.warning(
            "OTP validation failed: incorrect OTP for identifier=%s, attempt=%s", identifier, row.attempts
        )
        return False

    async def generate_and_send_otp(
        self,
        db: AsyncSession,
        identifier: str,
        phone: str,
        purpose: str = "verification",
        metadata: Optional[Dict[str, Any]] = None
    ) -> tuple[str, bool]:
        """Generate an in-app code and report whether the SMS provider accepted it."""
        otp = self.generate_otp()
        await self.store_otp(db, identifier, otp, purpose, metadata)

        sent = await notification_service.send_otp(phone, otp, purpose)

        if not sent:
            logger.warning("OTP SMS delivery failed; the code remains available to the buyer in-app")

        return otp, sent

    async def generate_delivery_otp(self, db: AsyncSession, order_id: str, phone: str) -> tuple[str, bool]:
        """Generate and send the OTP the buyer gives the driver at unloading."""
        return await self.generate_and_send_otp(
            db,
            identifier=f"delivery_{order_id}",
            phone=phone,
            purpose="delivery_verification",
            metadata={"order_id": order_id}
        )

    async def validate_delivery_otp(self, db: AsyncSession, order_id: str, otp: str) -> bool:
        """Validate the OTP entered by the driver at unloading."""
        return await self.validate_otp(
            db,
            identifier=f"delivery_{order_id}",
            otp=otp,
            purpose="delivery_verification",
            commit_success=False,
        )

    async def cleanup_expired_otps(self, db: AsyncSession) -> int:
        """Remove expired OTPs. Returns how many were removed."""
        result = await db.execute(delete(OtpCode).where(OtpCode.expires_at < datetime.now(timezone.utc)))
        await db.commit()
        cleaned = result.rowcount or 0
        if cleaned:
            logger.info("Cleaned up %s expired OTPs", cleaned)
        return cleaned


otp_service = OTPService()

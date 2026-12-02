"""Admin-controlled platform settings and message templates, stored in the database.

Every part of the backend that needs the commission rate, service radius or
maintenance flag reads it here, so an admin change applies everywhere and
survives a restart.
"""

from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.platform import PlatformSetting, NotificationTemplate

DEFAULT_PLATFORM_SETTINGS: Dict[str, Any] = {
    "platformCommissionPercent": 5.0,
    "defaultGstPercent": 18.0,
    "serviceRadiusKm": 15.0,
    "autoDispatchEnabled": True,
    "maintenanceMode": False,
}

DEFAULT_TEMPLATES: List[Dict[str, Any]] = [
    {
        "template_id": "tmpl_order_confirmation",
        "name": "Order Confirmation SMS",
        "channel": "SMS",
        "subject": None,
        "body_text": "MaterialHub: Your order #{orderId} of INR {grandTotal} has been confirmed. Direct merchant delivery assigned.",
    },
    {
        "template_id": "tmpl_driver_dispatch",
        "name": "Driver Dispatch Notification",
        "channel": "SMS / Push",
        "subject": None,
        "body_text": "MaterialHub: Commercial vehicle {vehicleReg} dispatched for order #{orderId}. ETA {etaMinutes} mins.",
    },
    {
        "template_id": "tmpl_delivery_otp",
        "name": "Site Unloading OTP",
        "channel": "SMS",
        "subject": None,
        "body_text": "Your MaterialHub unloading verification OTP is {otpCode}. Provide this to the driver upon physical cargo verification.",
    },
    {
        "template_id": "tmpl_merchant_alert",
        "name": "Merchant Order Alert",
        "channel": "Email / WhatsApp",
        "subject": "New MaterialHub Wholesale Order",
        "body_text": "New contractor order #{orderId} received. Please pack materials and signal driver pickup readiness.",
    },
]


async def get_platform_settings(db: AsyncSession) -> Dict[str, Any]:
    """Stored settings layered over the defaults."""
    res = await db.execute(select(PlatformSetting))
    stored = {row.key: row.value for row in res.scalars().all()}
    return {key: stored.get(key, default) for key, default in DEFAULT_PLATFORM_SETTINGS.items()}


async def save_platform_settings(db: AsyncSession, changes: Dict[str, Any]) -> Dict[str, Any]:
    """Saves the known settings that were provided. The caller commits."""
    for key, value in changes.items():
        if value is None or key not in DEFAULT_PLATFORM_SETTINGS:
            continue
        row = await db.get(PlatformSetting, key)
        if row:
            row.value = value
        else:
            db.add(PlatformSetting(key=key, value=value))
    await db.flush()
    return await get_platform_settings(db)


async def get_commission_rate(db: AsyncSession) -> float:
    """Platform commission as a fraction (0.05 for 5%)."""
    settings_map = await get_platform_settings(db)
    return float(settings_map["platformCommissionPercent"]) / 100.0


async def get_service_radius_km(db: AsyncSession) -> float:
    settings_map = await get_platform_settings(db)
    return float(settings_map["serviceRadiusKm"])


async def is_auto_dispatch_enabled(db: AsyncSession) -> bool:
    settings_map = await get_platform_settings(db)
    return bool(settings_map["autoDispatchEnabled"])


async def is_maintenance_mode(db: AsyncSession) -> bool:
    settings_map = await get_platform_settings(db)
    return bool(settings_map["maintenanceMode"])


async def ensure_default_templates(db: AsyncSession) -> None:
    """Adds any default template that is missing. The caller commits."""
    existing = {row.template_id for row in (await db.execute(select(NotificationTemplate))).scalars().all()}
    for template in DEFAULT_TEMPLATES:
        if template["template_id"] not in existing:
            db.add(NotificationTemplate(**template, is_active=True))
    await db.flush()


def template_to_dict(template: NotificationTemplate) -> Dict[str, Any]:
    return {
        "templateId": template.template_id,
        "name": template.name,
        "channel": template.channel,
        "subject": template.subject,
        "bodyText": template.body_text,
        "isActive": template.is_active,
    }


async def list_templates(db: AsyncSession) -> List[Dict[str, Any]]:
    await ensure_default_templates(db)
    await db.commit()
    res = await db.execute(select(NotificationTemplate).order_by(NotificationTemplate.template_id))
    return [template_to_dict(t) for t in res.scalars().all()]


async def get_template(db: AsyncSession, template_id: str) -> Optional[NotificationTemplate]:
    await ensure_default_templates(db)
    return await db.get(NotificationTemplate, template_id)

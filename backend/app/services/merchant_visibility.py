"""Keep the legacy automatically fabricated depot out of live buyer flows."""
from sqlalchemy import true

from app.core.config import settings
from app.models.merchant import HardwareMerchant

LEGACY_DEMO_DEPOT_ID = 'merchant_materialhub_direct'


def public_merchant_condition():
    if settings.ENVIRONMENT.lower() in ('production', 'prod'):
        return HardwareMerchant.id != LEGACY_DEMO_DEPOT_ID
    return true()


def is_public_merchant(merchant: HardwareMerchant) -> bool:
    return not (settings.ENVIRONMENT.lower() in ('production', 'prod') and merchant.id == LEGACY_DEMO_DEPOT_ID)

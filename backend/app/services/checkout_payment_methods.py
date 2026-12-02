from app.core.config import settings
from app.services.cash_reconciliation import COD_PAYMENT_MODE
from app.services.order_maintenance import ONLINE_PAYMENT_MODE
from app.services.payment_service import payment_service


def checkout_payment_methods() -> list[str]:
    if settings.ENVIRONMENT.lower() in ("production", "prod"):
        return []
    local = settings.ENVIRONMENT.lower() in ("development", "test")
    cash_enabled = local if settings.COD_ENABLED is None else settings.COD_ENABLED
    online_enabled = local or (not payment_service.simulation_mode and bool(settings.RAZORPAY_WEBHOOK_SECRET))
    methods = []
    if cash_enabled:
        methods.append(COD_PAYMENT_MODE)
    if online_enabled:
        methods.append(ONLINE_PAYMENT_MODE)
    return methods

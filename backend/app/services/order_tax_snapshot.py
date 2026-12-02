"""Preserve checkout inputs; these records are not legal invoices."""
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.billing import BuyerBillingProfile
from app.models.order import Order, OrderItem
from app.models.order_tax_snapshot import OrderTaxSnapshot
from app.models.platform import PlatformSetting
from app.services.buyer_billing import serialize
from app.services.tax_configuration import PRODUCT_PROFILE_PREFIX, SELLER_PROFILE_KEY


def _paise(amount) -> int:
    return int((Decimal(str(amount)) * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


async def save_order_tax_snapshot(db: AsyncSession, order: Order, items: list[OrderItem], development_tax: dict | None = None) -> None:
    seller = await db.get(PlatformSetting, SELLER_PROFILE_KEY)
    billing = await db.get(BuyerBillingProfile, order.user_id)
    keys = [PRODUCT_PROFILE_PREFIX + item.product_id for item in items]
    settings = {row.key: deepcopy(row.value) for row in
                (await db.scalars(select(PlatformSetting).where(PlatformSetting.key.in_(keys)))).all()}
    payload = {
        'kind': 'development_scenario_not_invoice' if development_tax else 'checkout_estimate_not_invoice',
        'taxCalculation': 'configured_development_scenario' if development_tax else 'legacy_fixed_18_percent_estimate',
        'seller': deepcopy(development_tax['seller']) if development_tax else (deepcopy(seller.value) if seller else None),
        'buyerBilling': serialize(billing)['profile'],
        'delivery': {'address': order.delivery_address, 'pincode': order.pincode},
        'items': [{'productId': item.product_id, 'title': item.product_title, 'quantity': item.quantity,
                   'unit': item.unit, 'unitPrice': str(item.unit_price), 'subtotalPaise': _paise(item.subtotal),
                   'taxProfile': settings.get(PRODUCT_PROFILE_PREFIX + item.product_id)} for item in items],
        'totals': {'itemsPaise': _paise(order.items_total), 'deliveryPaise': _paise(order.delivery_fee),
                   'estimatedTaxPaise': _paise(order.gst_amount), 'grandTotalPaise': _paise(order.grand_total)},
    }
    if development_tax:
        payload['developmentTax'] = deepcopy(development_tax['details'])
        calculated = {line['productId']: line for line in development_tax['details']['lines']}
        for line in payload['items']:
            used = calculated[line['productId']]
            line['taxProfile'] = {'hsn': used['hsn'], 'unitCode': used['unitCode'], 'taxRateBps': used['rateBps']}
    db.add(OrderTaxSnapshot(order_id=order.id, payload=payload, created_at=datetime.now(timezone.utc)))

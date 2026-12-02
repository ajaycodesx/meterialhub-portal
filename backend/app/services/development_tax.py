"""Configured checkout arithmetic for explicit development-only scenarios."""
import hashlib
import json
from decimal import Decimal, ROUND_HALF_UP

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.platform import PlatformSetting
from app.schemas.buyer import DevelopmentTaxScenario, OrderCalculationResponse
from app.schemas.tax import ProductTaxProfile, SellerTaxProfile
from app.services.tax_configuration import PRODUCT_PROFILE_PREFIX, SELLER_PROFILE_KEY
from app.services.tax_preview import _line


def _paise(value) -> int:
    return int((Decimal(str(value)) * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


async def calculate_development_tax(db: AsyncSession, priced_lines, scenario: DevelopmentTaxScenario,
                                    quote: OrderCalculationResponse):
    if settings.ENVIRONMENT.lower() not in ('development', 'test'):
        raise HTTPException(status_code=403, detail='Configured tax scenarios are only available in development and test')
    seller_row = await db.get(PlatformSetting, SELLER_PROFILE_KEY, with_for_update=True)
    if not seller_row:
        raise HTTPException(status_code=409, detail='Configure test seller tax details before using a development tax scenario')
    try:
        seller = SellerTaxProfile.model_validate(seller_row.value)
    except ValidationError:
        raise HTTPException(status_code=409, detail='Seller tax details need correction') from None
    keys = [PRODUCT_PROFILE_PREFIX + product.id for _, product, _ in priced_lines]
    rows = (await db.scalars(select(PlatformSetting).where(PlatformSetting.key.in_(keys))
                             .order_by(PlatformSetting.key).with_for_update())).all()
    profiles = {row.key: row.value for row in rows}
    if len(profiles) != len(set(keys)):
        raise HTTPException(status_code=409, detail='Configure tax classification for every material in the test order')
    lines = []
    for quantity, product, applied_rate in sorted(priced_lines, key=lambda item: item[1].id):
        try:
            profile = ProductTaxProfile.model_validate(profiles[PRODUCT_PROFILE_PREFIX + product.id])
        except ValidationError:
            raise HTTPException(status_code=409, detail='A material tax classification needs correction') from None
        value = _paise(Decimal(str(applied_rate)) * quantity)
        lines.append({'productId': product.id, 'quantity': quantity, 'unitPrice': str(applied_rate),
                      'hsn': profile.hsn, 'unitCode': profile.unitCode,
                      **_line(value, profile.taxRateBps, scenario.taxTreatment)})
    freight = _line(_paise(Decimal(str(quote.deliveryFee)) + Decimal(str(quote.craneFee))),
                    scenario.freightTaxRateBps, scenario.taxTreatment)
    all_lines = [*lines, freight]
    totals = {key: sum(line[key] for line in all_lines)
              for key in ('taxablePaise', 'cgstPaise', 'sgstPaise', 'utgstPaise', 'igstPaise', 'taxPaise', 'totalPaise')}
    if totals['totalPaise'] > 100_000_000_000_000:
        raise HTTPException(status_code=422, detail='Test order total exceeds the supported limit')
    details = {'kind': 'development_scenario_not_invoice', 'scenario': scenario.model_dump(),
               'sellerStateCode': seller.stateCode, 'lines': lines, 'freight': freight, 'totals': totals,
               'rounding': 'line_tax_half_up_then_split'}
    fingerprint_input = {'details': details, 'seller': seller.model_dump()}
    fingerprint = hashlib.sha256(json.dumps(fingerprint_input, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    breakdown = {'CGST': totals['cgstPaise'] / 100, 'SGST': totals['sgstPaise'] / 100,
                 'UTGST': totals['utgstPaise'] / 100, 'IGST': totals['igstPaise'] / 100}
    adjusted = quote.model_copy(update={'gstBreakdown': breakdown, 'gstTotal': totals['taxPaise'] / 100,
                                        'grandTotal': totals['totalPaise'] / 100,
                                        'taxCalculation': 'development_scenario',
                                        'taxFingerprint': fingerprint, 'taxDetails': details})
    return adjusted, {'details': details, 'seller': seller.model_dump()}

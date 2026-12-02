"""Tax arithmetic for a deliberately limited, non-issuing admin simulation."""
from decimal import Decimal, ROUND_HALF_UP

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.platform import PlatformSetting
from app.models.product import Product
from app.schemas.tax import ProductTaxProfile, SellerTaxProfile, TaxPreviewRequest
from app.services.tax_configuration import PRODUCT_PROFILE_PREFIX, SELLER_PROFILE_KEY


def _half_up(numerator: int, denominator: int) -> int:
    return (numerator * 2 + denominator) // (denominator * 2)


def _line(taxable_paise: int, rate_bps: int, treatment: str) -> dict:
    tax = _half_up(taxable_paise * rate_bps, 10000)
    cgst = 0 if treatment == 'igst' else _half_up(tax, 2)
    return {'taxablePaise': taxable_paise, 'rateBps': rate_bps,
            'cgstPaise': cgst, 'sgstPaise': tax - cgst if treatment == 'cgst_sgst' else 0,
            'utgstPaise': tax - cgst if treatment == 'cgst_utgst' else 0,
            'igstPaise': tax if treatment == 'igst' else 0, 'taxPaise': tax,
            'totalPaise': taxable_paise + tax}


async def preview_tax(db: AsyncSession, req: TaxPreviewRequest) -> dict:
    seller = await db.get(PlatformSetting, SELLER_PROFILE_KEY)
    if not seller:
        raise HTTPException(status_code=409, detail='Configure seller tax details before running a preview')
    try:
        seller_profile = SellerTaxProfile.model_validate(seller.value)
    except ValidationError:
        raise HTTPException(status_code=409, detail='Seller tax details need correction') from None

    quantities: dict[str, int] = {}
    for item in req.items:
        quantities[item.productId] = quantities.get(item.productId, 0) + item.quantity
        if quantities[item.productId] > 10000:
            raise HTTPException(status_code=422, detail='Combined quantity per SKU exceeds the preview limit')
    products = {p.id: p for p in (await db.scalars(select(Product).where(Product.id.in_(quantities)))).all()}
    if set(products) != set(quantities):
        raise HTTPException(status_code=404, detail='One or more material SKUs were not found')
    keys = [f'{PRODUCT_PROFILE_PREFIX}{product_id}' for product_id in quantities]
    profiles = {row.key: row.value for row in (await db.scalars(select(PlatformSetting).where(PlatformSetting.key.in_(keys)))).all()}
    if len(profiles) != len(keys):
        raise HTTPException(status_code=409, detail='Configure tax classification for every material in the preview')

    lines = []
    for product_id in sorted(quantities):
        product = products[product_id]
        try:
            profile = ProductTaxProfile.model_validate(profiles[f'{PRODUCT_PROFILE_PREFIX}{product_id}'])
            unit_price = Decimal(str(product.price))
            if not unit_price.is_finite() or not Decimal('0.01') <= unit_price <= Decimal('1000000000'):
                raise ValueError('Invalid price')
        except (ValidationError, ValueError):
            raise HTTPException(status_code=409, detail='A material tax classification or price needs correction') from None
        # Match the existing checkout's line-value rounding, then calculate tax in paise.
        taxable_paise = int((unit_price * quantities[product_id] * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
        lines.append({'productId': product_id, 'quantity': quantities[product_id], 'hsn': profile.hsn,
                      'unitCode': profile.unitCode, **_line(taxable_paise, profile.taxRateBps, req.taxTreatment)})
    freight = _line(req.freightTaxablePaise, req.freightTaxRateBps or 0, req.taxTreatment)
    all_lines = [*lines, freight]
    totals = {key: sum(line[key] for line in all_lines)
              for key in ('taxablePaise', 'cgstPaise', 'sgstPaise', 'utgstPaise', 'igstPaise', 'taxPaise', 'totalPaise')}
    if totals['totalPaise'] > 100_000_000_000_000:
        raise HTTPException(status_code=422, detail='Preview total exceeds the supported order limit')
    return {'kind': 'simulation_only', 'sellerStateCode': seller_profile.stateCode,
            'placeOfSupplyStateCode': req.placeOfSupplyStateCode, 'taxTreatment': req.taxTreatment,
            'rounding': 'line_tax_half_up_then_split', 'lines': lines, 'freight': freight, 'totals': totals,
            'limitations': ['Place of supply, tax treatment and freight treatment are assumed inputs.',
                            'Catalog base prices are used; promotions and discounts are not included.',
                            'Not an order quote, invoice, or determination of tax compliance.']}

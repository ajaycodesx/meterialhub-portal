import uuid

import pytest
from sqlalchemy import delete

from app.core.database import AsyncSessionLocal
from app.models.platform import PlatformSetting
from app.models.product import Product
from app.services.tax_configuration import PRODUCT_PROFILE_PREFIX, SELLER_PROFILE_KEY
from tests.helpers import API, auth

pytestmark = pytest.mark.asyncio


async def test_tax_preview_requires_configuration_and_uses_explicit_assumptions(async_client):
    suffix = uuid.uuid4().hex[:8]
    first, second = f'tax-preview-{suffix}-1', f'tax-preview-{suffix}-2'
    seller = {'legalName': 'Test Entity', 'gstin': '32AAAAA0000A1Z5', 'address': 'Test address',
              'stateName': 'Kerala', 'stateCode': '32', 'pincode': '682030', 'eInvoiceStatus': 'unknown'}
    async with AsyncSessionLocal() as db:
        source = await db.get(Product, 'p1')
        old_seller = await db.get(PlatformSetting, SELLER_PROFILE_KEY)
        previous = old_seller.value if old_seller else None
        if old_seller:
            old_seller.value = seller
        else:
            db.add(PlatformSetting(key=SELLER_PROFILE_KEY, value=seller))
        for sku, price in ((first, 199.99), (second, 120.0)):
            db.add(Product(id=sku, title='Test material', category=source.category, brand='Test', price=price,
                           unit='bag', image='/test.png', merchant_id='m1', stock_qty=20))
        await db.commit()
    path = f'{API}/admin/tax/preview'
    admin = auth('u_admin_1')
    body = {'items': [{'productId': first, 'quantity': 3}, {'productId': second, 'quantity': 1}],
            'placeOfSupplyStateCode': '32', 'taxTreatment': 'cgst_sgst', 'freightTaxablePaise': 5001, 'freightTaxRateBps': 1200}
    try:
        assert (await async_client.post(path, json=body)).status_code == 401
        assert (await async_client.post(path, json=body, headers=auth('u_buyer_1'))).status_code == 403
        assert (await async_client.post(path, json=body, headers=admin)).status_code == 409
        assert (await async_client.post(path, json={**body, 'freightTaxRateBps': None}, headers=admin)).status_code == 422
        assert (await async_client.post(path, json={**body, 'items': [{'productId': first, 'quantity': True}]}, headers=admin)).status_code == 422
        async with AsyncSessionLocal() as db:
            db.add_all([PlatformSetting(key=PRODUCT_PROFILE_PREFIX + first, value={'hsn': '252329', 'unitCode': 'BAG', 'taxRateBps': 500}),
                        PlatformSetting(key=PRODUCT_PROFILE_PREFIX + second, value={'hsn': '3917', 'unitCode': 'PCS', 'taxRateBps': 1800})])
            await db.commit()
        same = await async_client.post(path, json=body, headers=admin)
        assert same.status_code == 200, same.text
        data = same.json()['data']
        assert data['kind'] == 'simulation_only' and data['taxTreatment'] == 'cgst_sgst'
        assert data['totals'] == {'taxablePaise': 76998, 'cgstPaise': 2880, 'sgstPaise': 2880,
                                  'utgstPaise': 0, 'igstPaise': 0, 'taxPaise': 5760, 'totalPaise': 82758}
        different = await async_client.post(path, json={**body, 'placeOfSupplyStateCode': '33', 'taxTreatment': 'igst'}, headers=admin)
        assert different.status_code == 200, different.text
        totals = different.json()['data']['totals']
        assert totals['igstPaise'] == 5760 and totals['cgstPaise'] == totals['sgstPaise'] == 0
        assert totals['totalPaise'] == 82758
        union = await async_client.post(path, json={**body, 'taxTreatment': 'cgst_utgst'}, headers=admin)
        assert union.json()['data']['totals']['utgstPaise'] == 2880
        missing = await async_client.post(path, json={**body, 'items': [{'productId': 'not-real', 'quantity': 1}]}, headers=admin)
        assert missing.status_code == 404
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(delete(PlatformSetting).where(PlatformSetting.key.in_([PRODUCT_PROFILE_PREFIX + first, PRODUCT_PROFILE_PREFIX + second])))
            await db.execute(delete(Product).where(Product.id.in_([first, second])))
            row = await db.get(PlatformSetting, SELLER_PROFILE_KEY)
            if previous is None:
                await db.delete(row)
            else:
                row.value = previous
            await db.commit()


async def test_line_rounding_is_deterministic():
    from app.services.tax_preview import _line
    assert _line(100, 50, 'cgst_sgst') == {'taxablePaise': 100, 'rateBps': 50, 'cgstPaise': 1, 'sgstPaise': 0,
                                    'utgstPaise': 0, 'igstPaise': 0, 'taxPaise': 1, 'totalPaise': 101}
    assert _line(100, 50, 'igst')['igstPaise'] == 1
    assert _line(999, 0, 'cgst_sgst')['taxPaise'] == 0

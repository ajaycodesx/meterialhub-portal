import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.platform import PlatformSetting
from app.models.deal import Deal
from app.models.product import Product
from app.services.tax_configuration import PRODUCT_PROFILE_PREFIX, SELLER_PROFILE_KEY
from tests.helpers import API, auth, cash_order_body

pytestmark = pytest.mark.asyncio


async def test_configured_test_checkout_requotes_and_preserves_applied_tax(async_client, monkeypatch):
    suffix = uuid.uuid4().hex[:8]
    sku = f'tax-checkout-{suffix}'
    seller = {'legalName': 'Test Entity', 'gstin': '32AAAAA0000A1Z5', 'address': 'Test address',
              'stateName': 'Kerala', 'stateCode': '32', 'pincode': '682030', 'eInvoiceStatus': 'unknown'}
    key = PRODUCT_PROFILE_PREFIX + sku
    async with AsyncSessionLocal() as db:
        source = await db.get(Product, 'p1')
        existing = await db.get(PlatformSetting, SELLER_PROFILE_KEY)
        previous = existing.value if existing else None
        if existing:
            existing.value = seller
        else:
            db.add(PlatformSetting(key=SELLER_PROFILE_KEY, value=seller))
        db.add(Product(id=sku, title='Tax <script>alert(1)</script> material', category=source.category, brand='Test', price=100,
                       unit='bag', image='/test.png', merchant_id='m1', weight_kg=10, moq=1, stock_qty=20))
        await db.flush()
        db.add(Deal(id=f'tax-deal-{suffix}', product_id=sku, material='Tax checkout material', brand='Test',
                    image='/test.png', unit='bag', original_rate=100, deal_rate=80, min_quantity=2,
                    expires_at=datetime.now(timezone.utc) + timedelta(hours=1), status='approved'))
        db.add(PlatformSetting(key=key, value={'hsn': '252329', 'unitCode': 'BAG', 'taxRateBps': 500}))
        await db.commit()
    scenario = {'placeOfSupplyStateCode': '32', 'taxTreatment': 'cgst_sgst', 'freightTaxRateBps': 1200}
    order = {**cash_order_body(), 'items': [{'productId': sku, 'quantity': 2}], 'developmentTaxScenario': scenario}
    quote_body = {'merchantId': 'm1', 'items': order['items'], 'pincode': order['pincode'],
                  'deliveryAddress': order['deliveryAddress'], 'developmentTaxScenario': scenario}
    admin = auth('u_admin_1')
    try:
        quote_response = await async_client.post(f'{API}/buyer/calculate-order', json=quote_body)
        assert quote_response.status_code == 200, quote_response.text
        quote = quote_response.json()['data']
        assert quote['taxCalculation'] == 'development_scenario'
        assert quote['itemsTotal'] == 160
        assert quote['taxDetails']['lines'][0]['taxPaise'] == 800
        assert float(quote['taxDetails']['lines'][0]['unitPrice']) == 80
        assert quote['taxDetails']['freight']['rateBps'] == 1200
        assert quote['grandTotal'] == quote['taxDetails']['totals']['totalPaise'] / 100
        assert (await async_client.post(f'{API}/buyer/orders', json=order, headers=auth('u_buyer_1'))).status_code == 422
        original = {**order, 'expectedGrandTotal': quote['grandTotal'], 'expectedTaxFingerprint': quote['taxFingerprint']}
        changed = await async_client.put(f'{API}/admin/tax/products/{sku}', headers=admin,
                                         json={'hsn': '252329', 'unitCode': 'BAG', 'taxRateBps': 1800})
        assert changed.status_code == 200, changed.text
        stale = await async_client.post(f'{API}/buyer/orders', json=original, headers=auth('u_buyer_1'))
        assert stale.status_code == 409 and 'configuration changed' in stale.text
        fresh_response = await async_client.post(f'{API}/buyer/calculate-order', json=quote_body)
        assert fresh_response.status_code == 200, fresh_response.text
        fresh = fresh_response.json()['data']
        # A classification change must invalidate the quote even if the amount stays the same.
        same_rate = await async_client.put(f'{API}/admin/tax/products/{sku}', headers=admin,
                                           json={'hsn': '3917', 'unitCode': 'BAG', 'taxRateBps': 1800})
        assert same_rate.status_code == 200
        stale_classification = await async_client.post(f'{API}/buyer/orders', json={
            **order, 'expectedGrandTotal': fresh['grandTotal'], 'expectedTaxFingerprint': fresh['taxFingerprint'],
        }, headers=auth('u_buyer_1'))
        assert stale_classification.status_code == 409
        fresh = (await async_client.post(f'{API}/buyer/calculate-order', json=quote_body)).json()['data']
        payload = {**order, 'expectedGrandTotal': fresh['grandTotal'], 'expectedTaxFingerprint': fresh['taxFingerprint']}
        headers = {**auth('u_buyer_1'), 'Idempotency-Key': uuid.uuid4().hex}
        placed = await async_client.post(f'{API}/buyer/orders', json=payload, headers=headers)
        assert placed.status_code == 200, placed.text
        assert placed.json()['data']['grandTotal'] == fresh['grandTotal']
        order_id = placed.json()['data']['orderId']
        snapshot = await async_client.get(f'{API}/buyer/orders/{order_id}/tax-snapshot', headers=auth('u_buyer_1'))
        assert snapshot.status_code == 200
        data = snapshot.json()['data']
        assert data['kind'] == 'development_scenario_not_invoice'
        assert data['developmentTax'] == fresh['taxDetails']
        assert data['items'][0]['taxProfile']['taxRateBps'] == 1800
        assert data['items'][0]['taxProfile']['hsn'] == '3917'
        assert data['totals']['grandTotalPaise'] == fresh['taxDetails']['totals']['totalPaise']
        preview_path = f'{API}/buyer/orders/{order_id}/test-invoice-preview'
        preview = await async_client.get(preview_path, headers=auth('u_buyer_1'))
        assert preview.status_code == 200 and 'NOT A TAX INVOICE' in preview.text
        assert '<script>alert(1)</script>' not in preview.text and '&lt;script&gt;' in preview.text
        assert preview.headers['cache-control'] == 'private, no-store'
        assert (await async_client.get(preview_path, headers=auth('u_vendor_1'))).status_code == 403
        assert (await async_client.post(f'{API}/buyer/orders', json=payload, headers=headers)).json()['data']['orderId'] == order_id
        monkeypatch.setattr(settings, 'ENVIRONMENT', 'staging')
        assert (await async_client.get(preview_path, headers=auth('u_buyer_1'))).status_code == 404
        quote_body.pop('merchantId')  # No routing provider is needed for this scope check.
        denied = await async_client.post(f'{API}/buyer/calculate-order', json=quote_body)
        assert denied.status_code == 403
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(delete(PlatformSetting).where(PlatformSetting.key == key))
            row = await db.get(PlatformSetting, SELLER_PROFILE_KEY)
            if previous is None:
                await db.delete(row)
            else:
                row.value = previous
            await db.commit()

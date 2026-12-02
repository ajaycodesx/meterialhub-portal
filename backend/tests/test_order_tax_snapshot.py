import uuid

import pytest

from app.core.database import AsyncSessionLocal
from app.models.platform import PlatformSetting
from app.models.product import Product
from app.services.tax_configuration import PRODUCT_PROFILE_PREFIX
from tests.helpers import API, auth, cash_order_body

pytestmark = pytest.mark.asyncio


async def test_order_snapshot_is_private_frozen_and_not_an_invoice(async_client):
    suffix = uuid.uuid4().hex[:8]
    registered = await async_client.post(f'{API}/auth/register', json={
        'name': 'Snapshot Buyer', 'email': f'snapshot-{suffix}@example.com',
        'phone': f'8{int(suffix, 16) % 1000000000:09}', 'password': 'InitialPass123',
    })
    assert registered.status_code == 200, registered.text
    own = {'Authorization': f'Bearer {registered.json()["data"]["access_token"]}'}
    profile = {'legalName': 'Original buyer', 'gstin': None, 'address': 'Billing address',
               'stateName': 'Kerala', 'stateCode': '32', 'pincode': '682030'}
    assert (await async_client.put(f'{API}/buyer/billing-profile', json=profile, headers=own)).status_code == 200
    sku = f'snapshot-{suffix}'
    async with AsyncSessionLocal() as db:
        source = await db.get(Product, 'p1')
        db.add(Product(id=sku, title='Snapshot material', category=source.category, brand='Test', price=100,
                       unit='bag', image='/test.png', merchant_id='m1', weight_kg=10, moq=1, stock_qty=5))
        db.add(PlatformSetting(key=PRODUCT_PROFILE_PREFIX + sku, value={'hsn': '252329', 'unitCode': 'BAG', 'taxRateBps': 500}))
        await db.commit()
    body = {**cash_order_body(), 'items': [{'productId': sku, 'quantity': 1}]}
    headers = {**own, 'Idempotency-Key': uuid.uuid4().hex}
    placed = await async_client.post(f'{API}/buyer/orders', json=body, headers=headers)
    assert placed.status_code == 200, placed.text
    order_id = placed.json()['data']['orderId']
    path = f'{API}/buyer/orders/{order_id}/tax-snapshot'
    snapshot_response = await async_client.get(path, headers=own)
    assert snapshot_response.status_code == 200, snapshot_response.text
    assert snapshot_response.headers['cache-control'] == 'private, no-store'
    snapshot = snapshot_response.json()['data']
    assert snapshot['kind'] == 'checkout_estimate_not_invoice'
    assert snapshot['taxCalculation'] == 'legacy_fixed_18_percent_estimate'
    assert snapshot['buyerBilling'] == profile
    assert snapshot['items'][0]['taxProfile']['taxRateBps'] == 500
    assert snapshot['totals']['estimatedTaxPaise'] == 1800  # actual legacy checkout estimate
    assert (await async_client.get(path, headers=auth('u_buyer_1'))).status_code == 404
    assert (await async_client.get(path, headers=auth('u_vendor_1'))).status_code == 403
    assert (await async_client.put(f'{API}/buyer/billing-profile', json={**profile, 'legalName': 'Updated buyer'}, headers=own)).status_code == 200
    assert (await async_client.put(f'{API}/admin/tax/products/{sku}', json={'hsn': '3917', 'unitCode': 'PCS', 'taxRateBps': 1800}, headers=auth('u_admin_1'))).status_code == 200
    retry = await async_client.post(f'{API}/buyer/orders', json=body, headers=headers)
    assert retry.status_code == 200 and retry.json()['data']['orderId'] == order_id
    assert (await async_client.get(path, headers=own)).json()['data'] == snapshot

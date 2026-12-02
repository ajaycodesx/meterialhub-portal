from decimal import Decimal

import pytest
from sqlalchemy import delete, select

from app.core.database import AsyncSessionLocal
from app.models.price_history import ProductPriceHistory
from app.models.product import Product
from tests.helpers import API, auth

pytestmark = pytest.mark.asyncio


async def test_base_price_history_records_admin_and_vendor_changes(async_client):
    admin = auth('u_admin_1')
    vendor = auth('u_vendor_1')
    payload = {'title': 'History test', 'category': 'cement', 'brand': 'Test', 'price': 200,
               'unit': 'bag', 'image': '/test.png', 'merchant_id': 'm1'}
    created = await async_client.post(f'{API}/admin/products', json=payload, headers=admin)
    assert created.status_code == 200, created.text
    product_id = created.json()['data']['id']
    admin_path = f'{API}/admin/products/{product_id}/price-history'
    vendor_path = f'{API}/vendor/products/{product_id}/price-history'
    assert (await async_client.get(admin_path, headers=auth('u_buyer_1'))).status_code == 403
    assert (await async_client.get(vendor_path, headers=vendor)).status_code == 200
    assert (await async_client.get(f'{API}/vendor/products/p5/price-history', headers=vendor)).status_code == 404

    assert (await async_client.put(f'{API}/admin/products/{product_id}', json={'price': 180}, headers=admin)).status_code == 200
    assert (await async_client.put(f'{API}/vendor/products/{product_id}', json={'price': 175}, headers=vendor)).status_code == 200
    assert (await async_client.post(f'{API}/vendor/update-stock', json={'productId': product_id, 'newStockQty': 20, 'newPrice': 160}, headers=vendor)).status_code == 200
    # An unchanged price does not create a misleading change entry.
    assert (await async_client.put(f'{API}/admin/products/{product_id}', json={'price': 160}, headers=admin)).status_code == 200
    history = (await async_client.get(admin_path, headers=admin)).json()['data']
    assert history['scope'] == 'base_price_only'
    assert all(row['observedAt'].endswith('+00:00') for row in history['records'])
    assert [(Decimal(row['price']), row['observation']) for row in history['records']] == [
        (Decimal(160), 'change'), (Decimal(175), 'change'), (Decimal(180), 'change'), (Decimal(200), 'initial')]


async def test_legacy_price_is_observed_only_when_changed(async_client):
    async with AsyncSessionLocal() as db:
        seed = await db.get(Product, 'p1')
        db.add(Product(id='legacy_history_test', title='Legacy SKU', category=seed.category, brand='Test',
                       price=100, unit='bag', image='/test.png', merchant_id='m1', stock_qty=1))
        await db.commit()
    try:
        result = await async_client.put(f'{API}/vendor/products/legacy_history_test', json={'price': 101}, headers=auth('u_vendor_1'))
        assert result.status_code == 200, result.text
        history = (await async_client.get(f'{API}/vendor/products/legacy_history_test/price-history', headers=auth('u_vendor_1'))).json()['data']
        assert [(Decimal(row['price']), row['observation']) for row in history['records']] == [
            (Decimal(101), 'change'), (Decimal(100), 'observed')]
        assert history['records'][0]['observedAt'] == history['records'][1]['observedAt']
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(delete(ProductPriceHistory).where(ProductPriceHistory.product_id == 'legacy_history_test'))
            await db.execute(delete(Product).where(Product.id == 'legacy_history_test'))
            await db.commit()

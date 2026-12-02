from datetime import datetime, timezone

import pytest
from sqlalchemy import delete, select

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.merchant import HardwareMerchant
from app.models.platform import PlatformSetting
from app.models.product import Product
from app.services.promotion_service import promotions_suspended
from tests.helpers import API, auth, cash_order_body

pytestmark = pytest.mark.asyncio


async def test_public_business_details_require_admin_and_are_explicitly_published(async_client):
    path = f'{API}/admin/public-business'
    public = f'{API}/buyer/business-information'
    assert (await async_client.get(public)).json()['data'] is None
    payload = {
        'legalName': 'Example Test Entity', 'address': 'Test address, Kerala',
        'customerCareEmail': 'support@example.test', 'customerCarePhone': '1234567890',
        'grievanceOfficerName': 'Test Officer', 'grievanceOfficerDesignation': 'Officer',
        'grievanceEmail': 'grievance@example.test', 'grievancePhone': '1234567890',
        'terms': 'Test terms supplied by an administrator.',
        'privacy': 'Test privacy notice supplied by an administrator.',
        'returns': 'Test returns policy supplied by an administrator.',
    }
    assert (await async_client.put(path, headers=auth('u_buyer_1'), json=payload)).status_code == 403
    assert (await async_client.put(path, headers=auth('u_admin_1'), json={**payload, 'privacy': ''})).status_code == 422
    try:
        saved = await async_client.put(path, headers=auth('u_admin_1'), json=payload)
        assert saved.status_code == 200, saved.text
        assert (await async_client.get(public)).json()['data'] == payload
        assert (await async_client.get(path, headers=auth('u_admin_1'))).json()['data'] == payload
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(delete(PlatformSetting).where(PlatformSetting.key == 'public_business_information'))
            await db.commit()


async def test_production_ordering_fails_closed_without_invoice_implementation(async_client, monkeypatch):
    monkeypatch.setattr(settings, 'ENVIRONMENT', 'production')
    methods = await async_client.get(f'{API}/buyer/payment-methods')
    assert methods.json()['data'] == []
    result = await async_client.post(f'{API}/buyer/orders', json=cash_order_body(), headers=auth('u_buyer_1'))
    assert result.status_code == 503
    assert 'tax invoicing' in result.text


async def test_new_sku_requires_real_existing_merchant(async_client):
    payload = {'title': 'Test material', 'category': 'cement', 'brand': 'Test', 'price': 100,
               'unit': 'bag', 'image': '/test.png', 'merchant_id': 'missing-merchant'}
    result = await async_client.post(f'{API}/admin/products', json=payload, headers=auth('u_admin_1'))
    assert result.status_code == 422, result.text
    async with AsyncSessionLocal() as db:
        assert await db.get(HardwareMerchant, 'merchant_materialhub_direct') is None


async def test_legacy_demo_depot_hidden_from_live_catalog_and_product(async_client, monkeypatch):
    async with AsyncSessionLocal() as db:
        seed = await db.get(Product, 'p1')
        db.add(HardwareMerchant(id='merchant_materialhub_direct', name='Example depot', owner_name='Test',
                                phone='1234567890', address='Test', pincode='682030', verified=True, is_online=True))
        db.add(Product(id='test_demo_sku', title='Demo SKU', category=seed.category, brand='Test', price=100,
                       unit='bag', image='/test.png', merchant_id='merchant_materialhub_direct', stock_qty=5))
        await db.commit()
    try:
        monkeypatch.setattr(settings, 'ENVIRONMENT', 'production')
        catalog = await async_client.get(f'{API}/buyer/catalog')
        assert catalog.status_code == 200, catalog.text
        assert all(item['id'] != 'test_demo_sku' for item in catalog.json()['data']['products'])
        assert all(item['id'] != 'merchant_materialhub_direct' for item in catalog.json()['data']['merchants'])
        assert (await async_client.get(f'{API}/buyer/products/test_demo_sku')).status_code == 404
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(delete(Product).where(Product.id == 'test_demo_sku'))
            await db.execute(delete(HardwareMerchant).where(HardwareMerchant.id == 'merchant_materialhub_direct'))
            await db.commit()


async def test_promotion_safety_cutoff_uses_india_local_midnight(monkeypatch):
    monkeypatch.setattr(settings, 'ENVIRONMENT', 'production')
    assert not promotions_suspended(datetime(2026, 12, 31, 18, 29, tzinfo=timezone.utc))
    assert promotions_suspended(datetime(2026, 12, 31, 18, 30, tzinfo=timezone.utc))
    monkeypatch.setattr(settings, 'ENVIRONMENT', 'development')
    assert not promotions_suspended(datetime(2027, 1, 1, tzinfo=timezone.utc))

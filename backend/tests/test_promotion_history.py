import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.core.database import AsyncSessionLocal
from app.models.deal import Deal
from tests.helpers import API, auth

pytestmark = pytest.mark.asyncio


async def test_promotion_history_tracks_changes_and_preserves_deleted_offers(async_client):
    suffix = uuid.uuid4().hex[:8]
    admin, vendor = auth('u_admin_1'), auth('u_vendor_1')
    sku_result = await async_client.post(f'{API}/admin/products', headers=admin, json={
        'title': f'History material {suffix}', 'category': 'cement', 'brand': 'Test',
        'price': 200, 'unit': 'bag', 'moq': 1, 'image': '/test.png', 'stock_qty': 20, 'merchant_id': 'm1',
    })
    assert sku_result.status_code == 200, sku_result.text
    sku = sku_result.json()['data']['id']
    path = f'{API}/admin/products/{sku}/promotion-history'
    vendor_path = f'{API}/vendor/products/{sku}/promotion-history'
    assert (await async_client.get(path, headers=auth('u_buyer_1'))).status_code == 403
    assert (await async_client.get(f'{API}/vendor/products/p5/promotion-history', headers=vendor)).status_code == 404
    assert (await async_client.get(vendor_path, headers=vendor)).json()['data']['records'] == []
    expires = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    created = await async_client.post(f'{API}/admin/deals', headers=admin, json={
        'productId': sku, 'dealRate': 180, 'minQuantity': 1, 'expiresAt': expires,
    })
    assert created.status_code == 200, created.text
    deals = (await async_client.get(f'{API}/admin/deals', headers=admin)).json()['data']
    deal_id = next(deal['id'] for deal in deals if deal['productId'] == sku)
    changed = await async_client.post(f'{API}/admin/deals', headers=admin,
                                      json={'id': deal_id, 'dealRate': 175, 'minQuantity': 2})
    assert changed.status_code == 200, changed.text
    history = (await async_client.get(path, headers=admin)).json()['data']
    assert history['scope'] == 'observed_promotion_changes_only'
    assert [(row['observation'], float(row['dealRate']), row['minQuantity']) for row in history['records']] == [
        ('updated', 175, 2), ('created', 180, 1)]
    assert all(row['observedAt'].endswith('+00:00') for row in history['records'])
    assert (await async_client.get(vendor_path, headers=vendor)).json()['data'] == history
    changed_unit = await async_client.put(f'{API}/admin/products/{sku}', headers=admin, json={'unit': 'new bag'})
    assert changed_unit.status_code == 200, changed_unit.text
    history = (await async_client.get(path, headers=admin)).json()['data']['records']
    assert history[0]['observation'] == 'product_changed' and history[0]['status'] == 'rejected'
    deleted = await async_client.delete(f'{API}/admin/deals/{deal_id}', headers=admin)
    assert deleted.status_code == 200, deleted.text
    history = (await async_client.get(path, headers=admin)).json()['data']['records']
    assert history[0]['observation'] == 'deleted' and history[0]['dealId'] == deal_id

    # A legacy deal begins coverage when first observed, not at its old creation time.
    legacy_id = f'legacy-{suffix}'
    async with AsyncSessionLocal() as db:
        db.add(Deal(id=legacy_id, product_id=sku, material='Legacy', brand='Test', image='/test.png',
                    unit='new bag', original_rate=200, deal_rate=170, min_quantity=1,
                    expires_at=datetime.now(timezone.utc) + timedelta(days=1), status='approved',
                    created_at=datetime(2020, 1, 1, tzinfo=timezone.utc)))
        await db.commit()
    before = datetime.now(timezone.utc)
    updated = await async_client.post(f'{API}/admin/deals', headers=admin, json={'id': legacy_id, 'dealRate': 160})
    assert updated.status_code == 200, updated.text
    history = (await async_client.get(path, headers=admin)).json()['data']['records']
    observed = next(row for row in history if row['dealId'] == legacy_id and row['observation'] == 'legacy_observed')
    assert datetime.fromisoformat(observed['observedAt']) >= before
    assert float(observed['dealRate']) == 170
    archived = await async_client.delete(f'{API}/admin/products/{sku}', headers=admin)
    assert archived.status_code == 200, archived.text
    history = (await async_client.get(path, headers=admin)).json()['data']['records']
    assert any(row['dealId'] == legacy_id and row['observation'] == 'product_archived' and row['status'] == 'rejected' for row in history)

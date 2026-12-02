import pytest
from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.models.audit_log import AuditLog
from tests.helpers import API, auth

pytestmark = pytest.mark.asyncio
PATH = f'{API}/admin/tax/seller'


async def test_profile_is_admin_only_unconfigured_and_cannot_enable_invoicing(async_client):
    assert (await async_client.get(PATH)).status_code == 401
    assert (await async_client.get(PATH, headers=auth('u_buyer_1'))).status_code == 403
    empty = await async_client.get(PATH, headers=auth('u_admin_1'))
    assert empty.status_code == 200
    assert empty.json()['data'] == {'configured': False, 'profile': None, 'updatedAt': None, 'invoicingAvailable': False}

    # Syntactically valid test-only data; no actual tax registration is implied.
    profile = {'legalName': 'Test Legal Entity', 'gstin': '32aaaaa0000a1z5', 'address': 'Test address',
               'stateName': 'Kerala', 'stateCode': '32', 'pincode': '682030', 'eInvoiceStatus': 'unknown'}
    denied = await async_client.put(PATH, json=profile, headers=auth('u_buyer_1'))
    assert denied.status_code == 403
    invalid = await async_client.put(PATH, json={**profile, 'stateCode': '33'}, headers=auth('u_admin_1'))
    assert invalid.status_code == 422
    injected = await async_client.put(PATH, json={**profile, 'invoicingAvailable': True}, headers=auth('u_admin_1'))
    assert injected.status_code == 422
    saved = await async_client.put(PATH, json=profile, headers=auth('u_admin_1'))
    assert saved.status_code == 200, saved.text
    data = saved.json()['data']
    assert data['configured'] is True and data['invoicingAvailable'] is False
    assert data['profile']['gstin'] == profile['gstin'].upper()
    assert (await async_client.get(PATH, headers=auth('u_admin_1'))).json()['data'] == data
    async with AsyncSessionLocal() as db:
        audit = await db.scalar(select(AuditLog).where(AuditLog.target_type == 'tax_settings'))
        assert audit is not None and audit.actor_id == 'u_admin_1'


async def test_product_tax_metadata_is_admin_only_and_does_not_change_checkout(async_client):
    path = f'{API}/admin/tax/products/p1'
    headers = auth('u_admin_1')
    assert (await async_client.get(path, headers=auth('u_buyer_1'))).status_code == 403
    assert (await async_client.get(f'{API}/admin/tax/products/not-a-product', headers=headers)).status_code == 404
    before = await async_client.post(f'{API}/buyer/calculate-order', json={'items': [{'productId': 'p1', 'quantity': 1}]})
    assert before.status_code == 200, before.text
    profile = {'hsn': '252329', 'unitCode': 'bag', 'taxRateBps': 500}
    invalid = await async_client.put(path, headers=headers, json={**profile, 'hsn': '12345'})
    assert invalid.status_code == 422
    assert (await async_client.put(path, headers=auth('u_vendor_1'), json=profile)).status_code == 403
    saved = await async_client.put(path, headers=headers, json=profile)
    assert saved.status_code == 200, saved.text
    assert saved.json()['data'] == {'productId': 'p1', 'profile': {**profile, 'unitCode': 'BAG'}, 'appliedToCheckout': False}
    assert (await async_client.get(path, headers=headers)).json()['data'] == saved.json()['data']
    after = await async_client.post(f'{API}/buyer/calculate-order', json={'items': [{'productId': 'p1', 'quantity': 1}]})
    assert after.json()['data']['grandTotal'] == before.json()['data']['grandTotal']
    async with AsyncSessionLocal() as db:
        audit = await db.scalar(select(AuditLog).where(AuditLog.target_type == 'tax_product', AuditLog.target_id == 'p1'))
        assert audit is not None and audit.actor_id == 'u_admin_1'

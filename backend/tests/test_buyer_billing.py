import uuid

import pytest
from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.models.audit_log import AuditLog
from tests.helpers import API, auth

pytestmark = pytest.mark.asyncio
PATH = f'{API}/buyer/billing-profile'


async def test_billing_profile_is_private_and_does_not_issue_an_invoice(async_client):
    suffix = uuid.uuid4().hex[:8]
    registered = await async_client.post(f'{API}/auth/register', json={
        'name': 'Billing Buyer', 'email': f'billing-{suffix}@example.com',
        'phone': f'7{int(suffix, 16) % 1000000000:09}', 'password': 'InitialPass123',
    })
    assert registered.status_code == 200, registered.text
    own = {'Authorization': f'Bearer {registered.json()["data"]["access_token"]}'}
    user_id = registered.json()['data']['user_id']
    assert (await async_client.get(PATH, headers=own)).json()['data']['profile'] is None
    assert (await async_client.get(PATH, headers=auth('u_vendor_1'))).status_code == 403
    assert (await async_client.get(PATH, headers=auth('u_admin_1'))).status_code == 403
    profile = {'legalName': 'Buyer Test', 'gstin': '32aaaaa0000a1z5', 'address': 'Billing address',
               'stateName': 'Kerala', 'stateCode': '32', 'pincode': '682030'}
    mismatch = await async_client.put(PATH, json={**profile, 'stateCode': '33'}, headers=own)
    assert mismatch.status_code == 422
    extra = await async_client.put(PATH, json={**profile, 'userId': 'u_buyer_1'}, headers=own)
    assert extra.status_code == 422
    saved = await async_client.put(PATH, json=profile, headers=own)
    assert saved.status_code == 200, saved.text
    assert saved.json()['data']['profile'] == {**profile, 'gstin': profile['gstin'].upper()}
    assert (await async_client.get(PATH, headers=own)).json()['data'] == saved.json()['data']
    assert (await async_client.get(PATH, headers=auth('u_buyer_1'))).json()['data']['profile'] is None
    async with AsyncSessionLocal() as db:
        audit = await db.scalar(select(AuditLog).where(AuditLog.target_type == 'buyer_billing', AuditLog.target_id == user_id))
        assert audit and audit.changes == {'billingProfileUpdated': True}

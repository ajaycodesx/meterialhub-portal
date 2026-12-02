import asyncio
import uuid
import pytest
from sqlalchemy import select
from app.core.database import AsyncSessionLocal
from app.models.dispute_message import DisputeMessage
from app.models.user import User, UserRole
from tests.helpers import API, auth, place_cash_order

pytestmark = pytest.mark.asyncio


async def setup_case(client):
    order = await place_cash_order(client)
    result = await client.post(f'{API}/buyer/orders/{order}/dispute', headers=auth('u_buyer_1'),
                               json={'issueType': 'late_delivery', 'description': 'The delivery is taking longer than expected.'})
    assert result.status_code == 200, result.text
    return order, result.json()['data']['disputeId']


async def test_support_messages_private_idempotent_and_delay_can_be_resolved(async_client):
    order, case = await setup_case(async_client)
    buyer_url = f'{API}/buyer/disputes/{case}/messages'
    admin_url = f'{API}/admin/disputes/{case}/messages'
    key = str(uuid.uuid4())
    buyer_headers = {**auth('u_buyer_1'), 'Idempotency-Key': key}
    message = {'body': 'Please check the current delivery time.'}
    first = await async_client.post(buyer_url, headers=buyer_headers, json=message)
    assert first.status_code == 200, first.text
    retry = await async_client.post(buyer_url, headers=buyer_headers, json=message)
    assert retry.json()['data']['id'] == first.json()['data']['id']
    assert (await async_client.post(buyer_url, headers=buyer_headers, json={'body': 'Different'})).status_code == 409
    assert (await async_client.post(buyer_url, headers={**auth('u_buyer_1'), 'Idempotency-Key': str(uuid.uuid4())}, json={'body': '  '})).status_code == 422
    admin = await async_client.post(admin_url, headers={**auth('u_admin_1'), 'Idempotency-Key': str(uuid.uuid4())}, json={'body': 'We are checking with the delivery team.'})
    assert admin.status_code == 200, admin.text
    other_id = f'other-{uuid.uuid4().hex}'
    async with AsyncSessionLocal() as db:
        db.add(User(id=other_id, email=f'{other_id}@example.test', phone=f'+{uuid.uuid4().int % 10**15:015d}',
                    name='Other', hashed_password='unused', role=UserRole.BUYER, is_active=True))
        await db.commit()
    assert (await async_client.get(buyer_url, headers=auth(other_id))).status_code == 404
    assert (await async_client.get(admin_url, headers=auth('u_vendor_1'))).status_code == 403
    page = (await async_client.get(f'{buyer_url}?limit=1', headers=auth('u_buyer_1'))).json()['data']
    assert page['hasMore'] and page['canReply'] and page['messages'][0]['sender'] == 'Support'
    older = (await async_client.get(f'{buyer_url}?limit=1&offset=1', headers=auth('u_buyer_1'))).json()['data']
    assert older['messages'][0]['body'] == message['body'] and not older['hasMore']
    resolve_url = f'{API}/admin/disputes/{case}'
    resolved = await async_client.post(resolve_url, headers=auth('u_admin_1'), json={'status': 'resolved', 'resolutionNotes': 'Driver arrived and delay was resolved.'})
    assert resolved.status_code == 200, resolved.text
    assert (await async_client.post(buyer_url, headers={**auth('u_buyer_1'), 'Idempotency-Key': str(uuid.uuid4())}, json=message)).status_code == 409
    assert (await async_client.post(buyer_url, headers=buyer_headers, json=message)).status_code == 200
    assert not (await async_client.get(buyer_url, headers=auth('u_buyer_1'))).json()['data']['canReply']
    tracking = (await async_client.get(f'{API}/buyer/orders/{order}/tracking', headers=auth('u_buyer_1'))).json()['data']
    assert tracking['dispute']['status'] == 'resolved'
    assert 'resolutionNotes' not in tracking['dispute']


async def test_concurrent_same_message_is_written_once(async_client):
    _, case = await setup_case(async_client)
    url = f'{API}/buyer/disputes/{case}/messages'
    headers = {**auth('u_buyer_1'), 'Idempotency-Key': str(uuid.uuid4())}
    async def post():
        return await async_client.post(url, headers=headers, json={'body': 'Please check the delay.'})
    responses = await asyncio.gather(post(), post())
    assert [response.status_code for response in responses] == [200, 200]
    assert responses[0].json()['data']['id'] == responses[1].json()['data']['id']
    async with AsyncSessionLocal() as db:
        assert len((await db.scalars(select(DisputeMessage).where(DisputeMessage.dispute_id == case))).all()) == 1

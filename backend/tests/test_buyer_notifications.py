import uuid

import pytest
from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.models.buyer_notification import BuyerNotification
from app.models.order import Order
from app.models.user import User, UserRole
from app.services.buyer_notifications import record_order_update
from tests.helpers import API, auth, place_cash_order

pytestmark = pytest.mark.asyncio


async def test_order_updates_are_private_readable_and_survive_new_sessions(async_client):
    order_id = await place_cash_order(async_client)
    packed = await async_client.post(f'{API}/vendor/orders/{order_id}/pack', headers=auth('u_vendor_1'))
    assert packed.status_code == 200, packed.text
    response = await async_client.get(f'{API}/buyer/notifications', headers=auth('u_buyer_1'))
    assert response.status_code == 200
    updates = [item for item in response.json()['data']['notifications'] if item['orderId'] == order_id]
    assert {item['type'] for item in updates} == {'confirmed', 'packing'}
    notification_id = updates[0]['id']
    assert not updates[0]['read']

    other_id = f'buyer_{uuid.uuid4().hex}'
    async with AsyncSessionLocal() as db:
        db.add(User(id=other_id, email=f'{other_id}@example.test', phone=f'+{uuid.uuid4().int % 10**15:015d}',
                    name='Other buyer', hashed_password='unused', role=UserRole.BUYER, is_active=True))
        await db.commit()
    other_list = await async_client.get(f'{API}/buyer/notifications', headers=auth(other_id))
    assert other_list.status_code == 200
    assert not any(item['id'] == notification_id for item in other_list.json()['data']['notifications'])
    assert (await async_client.post(f'{API}/buyer/notifications/{notification_id}/read', headers=auth(other_id))).status_code == 404
    assert (await async_client.get(f'{API}/buyer/notifications', headers=auth('u_vendor_1'))).status_code == 403
    assert (await async_client.get(f'{API}/buyer/notifications')).status_code == 401

    for _ in range(2):
        assert (await async_client.post(f'{API}/buyer/notifications/{notification_id}/read', headers=auth('u_buyer_1'))).status_code == 200
    again = await async_client.get(f'{API}/buyer/notifications', headers=auth('u_buyer_1'))
    assert next(item for item in again.json()['data']['notifications'] if item['id'] == notification_id)['read']


async def test_notification_is_rolled_back_with_the_order_transaction(async_client):
    order_id = await place_cash_order(async_client)
    async with AsyncSessionLocal() as db:
        order = await db.get(Order, order_id)
        record_order_update(db, order, 'delivered')
        await db.flush()
        await db.rollback()
    async with AsyncSessionLocal() as db:
        result = await db.scalar(select(BuyerNotification.id).where(
            BuyerNotification.order_id == order_id, BuyerNotification.event_type == 'delivered'))
        assert result is None


async def test_cancellation_records_one_update(async_client):
    order_id = await place_cash_order(async_client)
    cancelled = await async_client.post(f'{API}/buyer/orders/{order_id}/cancel', headers=auth('u_buyer_1'))
    assert cancelled.status_code == 200, cancelled.text
    async with AsyncSessionLocal() as db:
        records = (await db.scalars(select(BuyerNotification).where(
            BuyerNotification.order_id == order_id, BuyerNotification.event_type == 'cancelled'))).all()
        assert len(records) == 1


async def test_old_updates_remain_accessible_after_first_page(async_client):
    order_id = await place_cash_order(async_client)
    other_id = f'buyer_{uuid.uuid4().hex}'
    async with AsyncSessionLocal() as db:
        db.add(User(id=other_id, email=f'{other_id}@example.test', phone=f'+{uuid.uuid4().int % 10**15:015d}',
                    name='Other buyer', hashed_password='unused', role=UserRole.BUYER, is_active=True))
        await db.flush()
        db.add_all([BuyerNotification(user_id=other_id, order_id=order_id, event_type=f'test_{i}') for i in range(53)])
        await db.commit()
    first = (await async_client.get(f'{API}/buyer/notifications', headers=auth(other_id))).json()['data']
    second = (await async_client.get(f'{API}/buyer/notifications?offset=50', headers=auth(other_id))).json()['data']
    assert len(first['notifications']) == 50 and first['hasMore'] and first['unreadCount'] == 53
    assert len(second['notifications']) == 3 and not second['hasMore']
    assert not ({item['id'] for item in first['notifications']} & {item['id'] for item in second['notifications']})
    badge = await async_client.get(f'{API}/buyer/notifications?limit=1', headers=auth(other_id))
    assert badge.status_code == 200
    assert badge.json()['data']['unreadCount'] == 53
    assert len(badge.json()['data']['notifications']) == 1
    assert (await async_client.get(f'{API}/buyer/notifications?limit=100', headers=auth(other_id))).status_code == 422
    marked = await async_client.post(f'{API}/buyer/notifications/read-all', headers=auth(other_id))
    assert marked.status_code == 200 and marked.json()['data']['markedRead'] == 53
    marked_again = await async_client.post(f'{API}/buyer/notifications/read-all', headers=auth(other_id))
    assert marked_again.status_code == 200 and marked_again.json()['data']['markedRead'] == 0
    owner_updates = (await async_client.get(f'{API}/buyer/notifications', headers=auth('u_buyer_1'))).json()['data']
    assert any(item['orderId'] == order_id and not item['read'] for item in owner_updates['notifications'])

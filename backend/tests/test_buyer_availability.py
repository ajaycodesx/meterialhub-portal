from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.models.delivery import DeliveryTrip, TripStatus
from app.models.dispatch import DispatchOffer
from app.models.merchant import HardwareMerchant
from app.models.user import User
from tests.helpers import API, auth, cash_order_body

pytestmark = pytest.mark.asyncio


async def test_offline_store_is_hidden_and_checkout_is_rejected(async_client):
    async with AsyncSessionLocal() as db:
        store = await db.get(HardwareMerchant, 'm1')
        store.is_online = True
        await db.commit()

    before = (await async_client.get(f'{API}/buyer/catalog')).json()['data']
    assert any(product['id'] == 'p1' for product in before['products'])
    offline = await async_client.post(f'{API}/vendor/toggle-online', headers=auth('u_vendor_1'))
    assert offline.status_code == 200 and offline.json()['data']['isOnline'] is False
    try:
        home = (await async_client.get(f'{API}/buyer/home')).json()['data']
        catalog = (await async_client.get(f'{API}/buyer/catalog')).json()['data']
        assert not any(m['id'] == 'm1' for m in home['nearbyMerchants'] + catalog['merchants'])
        assert not any(p['merchantId'] == 'm1' for p in home['featuredProducts'] + catalog['products'])
        assert not any(deal['productId'] == 'p1' for deal in home['trendingDeals'])
        assert (await async_client.get(f'{API}/buyer/products/p1')).status_code == 404
        response = await async_client.post(f'{API}/buyer/orders', json=cash_order_body(), headers=auth('u_buyer_1'))
        assert response.status_code == 409
    finally:
        online = await async_client.post(f'{API}/vendor/toggle-online', headers=auth('u_vendor_1'))
        assert online.status_code == 200 and online.json()['data']['isOnline'] is True
    assert (await async_client.get(f'{API}/buyer/products/p1')).status_code == 200


async def test_assigned_driver_cannot_go_offline_and_inactive_driver_is_hidden(async_client):
    placed = await async_client.post(f'{API}/buyer/orders', json=cash_order_body(), headers=auth('u_buyer_1'))
    assert placed.status_code == 200, placed.text
    order_id = placed.json()['data']['orderId']
    async with AsyncSessionLocal() as db:
        trip = await db.scalar(select(DeliveryTrip).where(DeliveryTrip.order_id == order_id))
        driver = await db.get(User, 'u_driver_1')
        trip.driver_id, trip.status = driver.id, TripStatus.ASSIGNED
        driver.is_online, driver.is_verified = True, True
        await db.commit()
    try:
        tracking = await async_client.get(f'{API}/buyer/orders/{order_id}/tracking', headers=auth('u_buyer_1'))
        assert tracking.json()['data']['trip']['driver']['id'] == 'u_driver_1'
        assert tracking.json()['data']['trip']['driverLocation'] is None
        for timestamp, visible in [
            ((datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(), False),
            (datetime.now(timezone.utc).isoformat(), True),
        ]:
            async with AsyncSessionLocal() as db:
                trip = await db.scalar(select(DeliveryTrip).where(DeliveryTrip.order_id == order_id))
                trip.current_gps = {'lat': 10.0, 'lng': 76.0, 'timestamp': timestamp}
                await db.commit()
            tracking = await async_client.get(f'{API}/buyer/orders/{order_id}/tracking', headers=auth('u_buyer_1'))
            assert (tracking.json()['data']['trip']['driverLocation'] is not None) is visible
        invalid_location = await async_client.post(f'{API}/driver/location', headers=auth('u_driver_1'), json={'latitude': 91, 'longitude': 76})
        assert invalid_location.status_code == 422
        offline = await async_client.post(f'{API}/driver/toggle-online', headers=auth('u_driver_1'))
        assert offline.status_code == 409
        async with AsyncSessionLocal() as db:
            driver = await db.get(User, 'u_driver_1')
            driver.is_online = False
            await db.commit()
        tracking = await async_client.get(f'{API}/buyer/orders/{order_id}/tracking', headers=auth('u_buyer_1'))
        assert tracking.json()['data']['trip']['driver'] is None
        assert tracking.json()['data']['trip']['driverLocation'] is None
    finally:
        async with AsyncSessionLocal() as db:
            trip = await db.scalar(select(DeliveryTrip).where(DeliveryTrip.order_id == order_id))
            trip.status = TripStatus.CANCELLED
            await db.commit()


async def test_going_offline_releases_pending_dispatch_offer(async_client):
    placed = await async_client.post(f'{API}/buyer/orders', json=cash_order_body(), headers=auth('u_buyer_1'))
    assert placed.status_code == 200, placed.text
    async with AsyncSessionLocal() as db:
        trip = await db.scalar(select(DeliveryTrip).where(DeliveryTrip.order_id == placed.json()['data']['orderId']))
        driver = await db.get(User, 'u_driver_1')
        driver.is_online, driver.is_verified = True, True
        db.add(DispatchOffer(id='availability_test_offer', trip_id=trip.id, driver_id=driver.id,
                             status='offered', expires_at=datetime.now(timezone.utc) + timedelta(minutes=2)))
        await db.commit()
    response = await async_client.post(f'{API}/driver/toggle-online', headers=auth('u_driver_1'))
    assert response.status_code == 200 and response.json()['data']['isOnline'] is False
    async with AsyncSessionLocal() as db:
        offer = await db.get(DispatchOffer, 'availability_test_offer')
        assert offer.status == 'expired'

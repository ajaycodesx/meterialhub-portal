import asyncio
import uuid

import pytest
from sqlalchemy import select, update

from app.core.database import AsyncSessionLocal
from app.models.product import Product
from app.models.stock_movement import StockMovement
from app.models.order import Order, OrderStatus
from app.models.user import User, UserRole
from app.services.inventory_integrity import MAX_STOCK
from tests.helpers import API, auth, cash_order_body

pytestmark = pytest.mark.asyncio


async def create_product(stock=8):
    sku = f'stock-history-{uuid.uuid4().hex}'
    async with AsyncSessionLocal() as db:
        source = await db.get(Product, 'p1')
        db.add(Product(id=sku, title='Stock history test', category=source.category, brand='Test', price=10,
                       unit='bag', image='/test.png', merchant_id='m1', weight_kg=1, moq=1, stock_qty=stock))
        await db.commit()
    return sku


async def test_stock_history_tracks_reservations_releases_and_corrections(async_client):
    sku = await create_product()
    buyer, vendor, admin = auth('u_buyer_1'), auth('u_vendor_1'), auth('u_admin_1')
    body = {**cash_order_body(), 'items': [{'productId': sku, 'quantity': 2}]}
    headers = {**buyer, 'Idempotency-Key': f'history-{uuid.uuid4().hex}'}
    first = await async_client.post(f'{API}/buyer/orders', json=body, headers=headers)
    assert first.status_code == 200, first.text
    retry = await async_client.post(f'{API}/buyer/orders', json=body, headers=headers)
    assert retry.status_code == 200 and retry.json()['data']['orderId'] == first.json()['data']['orderId']
    order_id = first.json()['data']['orderId']
    cancelled = await async_client.post(f'{API}/buyer/orders/{order_id}/cancel', headers=buyer)
    assert cancelled.status_code == 200, cancelled.text
    adjusted = await async_client.post(f'{API}/vendor/products/{sku}/adjust-stock', headers=vendor,
                                       json={'productId': sku, 'adjustmentQty': 3, 'reason': 'Stock received'})
    assert adjusted.status_code == 200, adjusted.text

    response = await async_client.get(f'{API}/vendor/products/{sku}/stock-history', headers=vendor)
    assert response.status_code == 200, response.text
    by_kind = {item['kind']: item for item in response.json()['data']['records']}
    assert set(by_kind) == {'reserved', 'released', 'adjustment'}
    assert (by_kind['reserved']['beforeQty'], by_kind['reserved']['afterQty'], by_kind['reserved']['deltaQty']) == (8, 6, -2)
    assert (by_kind['released']['beforeQty'], by_kind['released']['afterQty'], by_kind['released']['deltaQty']) == (6, 8, 2)
    assert (by_kind['adjustment']['beforeQty'], by_kind['adjustment']['afterQty'], by_kind['adjustment']['reason']) == (8, 11, 'Stock received')
    assert all(item['unit'] == 'bag' for item in by_kind.values())
    assert (await async_client.get(f'{API}/admin/products/{sku}/stock-history', headers=admin)).status_code == 200
    assert (await async_client.get(f'{API}/vendor/products/{sku}/stock-history', headers=buyer)).status_code == 403
    async with AsyncSessionLocal() as db:
        movements = (await db.scalars(select(StockMovement).where(StockMovement.order_id == order_id))).all()
        assert len(movements) == 2


async def test_other_vendor_cannot_view_history_and_failed_change_leaves_no_record(async_client):
    sku = await create_product()
    vendor_id = f'vendor-{uuid.uuid4().hex}'
    async with AsyncSessionLocal() as db:
        db.add(User(id=vendor_id, email=f'{vendor_id}@example.test', phone=f'+{uuid.uuid4().int % 10**15:015d}',
                    name='Other vendor', hashed_password='unused', role=UserRole.VENDOR, merchant_id='m2',
                    is_active=True, is_verified=True))
        await db.commit()
    assert (await async_client.get(f'{API}/vendor/products/{sku}/stock-history', headers=auth(vendor_id))).status_code == 404
    failed = await async_client.post(f'{API}/vendor/products/{sku}/adjust-stock', headers=auth('u_vendor_1'),
                                     json={'productId': sku, 'adjustmentQty': -100, 'reason': 'Invalid count'})
    assert failed.status_code in (400, 409, 422)
    async with AsyncSessionLocal() as db:
        assert (await db.get(Product, sku)).stock_qty == 8
        assert not (await db.scalars(select(StockMovement).where(StockMovement.product_id == sku))).all()


async def test_failed_multi_item_cancellation_does_not_record_partial_release(async_client):
    first, second = sorted([await create_product(), await create_product()])
    body = {**cash_order_body(), 'items': [{'productId': first, 'quantity': 1}, {'productId': second, 'quantity': 1}]}
    placed = await async_client.post(f'{API}/buyer/orders', headers=auth('u_buyer_1'), json=body)
    assert placed.status_code == 200, placed.text
    order_id = placed.json()['data']['orderId']
    async with AsyncSessionLocal() as db:
        await db.execute(update(Product).where(Product.id == second).values(stock_qty=MAX_STOCK))
        await db.commit()
    failed = await async_client.post(f'{API}/buyer/orders/{order_id}/cancel', headers=auth('u_buyer_1'))
    assert failed.status_code == 409
    async with AsyncSessionLocal() as db:
        assert (await db.get(Order, order_id)).status == OrderStatus.CONFIRMED
        assert (await db.get(Product, first)).stock_qty == 7
        events = (await db.scalars(select(StockMovement).where(StockMovement.order_id == order_id))).all()
        assert len(events) == 2 and all(event.kind == 'reserved' for event in events)


async def test_store_reassignment_does_not_expose_previous_store_history(async_client):
    sku = await create_product()
    vendor_id = f'vendor-{uuid.uuid4().hex}'
    async with AsyncSessionLocal() as db:
        db.add(User(id=vendor_id, email=f'{vendor_id}@example.test', phone=f'+{uuid.uuid4().int % 10**15:015d}',
                    name='Other vendor', hashed_password='unused', role=UserRole.VENDOR, merchant_id='m2',
                    is_active=True, is_verified=True))
        await db.commit()
    changed = await async_client.post(f'{API}/vendor/products/{sku}/adjust-stock', headers=auth('u_vendor_1'),
                                      json={'productId': sku, 'adjustmentQty': 2, 'reason': 'Private store note'})
    assert changed.status_code == 200
    moved = await async_client.put(f'{API}/admin/products/{sku}', headers=auth('u_admin_1'), json={'merchant_id': 'm2'})
    assert moved.status_code == 200, moved.text
    new_history = await async_client.get(f'{API}/vendor/products/{sku}/stock-history', headers=auth(vendor_id))
    assert new_history.status_code == 200
    records = new_history.json()['data']['records']
    assert len(records) == 1 and records[0]['kind'] == 'identity_changed'
    assert records[0]['beforeQty'] is None and records[0]['afterQty'] == 10
    assert (await async_client.get(f'{API}/vendor/products/{sku}/stock-history', headers=auth('u_vendor_1'))).status_code == 404
    admin = await async_client.get(f'{API}/admin/products/{sku}/stock-history', headers=auth('u_admin_1'))
    admin_records = admin.json()['data']['records']
    assert len(admin_records) == 2
    assert all(record['merchantName'] for record in admin_records)
    assert len({record['merchantId'] for record in admin_records}) == 2


async def test_concurrent_reservations_record_actual_stock_before_and_after(async_client):
    sku = await create_product()
    async def place(quantity):
        body = {**cash_order_body(), 'items': [{'productId': sku, 'quantity': quantity}]}
        return await async_client.post(f'{API}/buyer/orders', headers=auth('u_buyer_1'), json=body)
    responses = await asyncio.gather(place(2), place(3))
    assert all(response.status_code == 200 for response in responses), [response.text for response in responses]
    async with AsyncSessionLocal() as db:
        movements = (await db.scalars(select(StockMovement).where(
            StockMovement.product_id == sku, StockMovement.kind == 'reserved'))).all()
        assert len(movements) == 2
        pairs = {(row.before_qty, row.after_qty) for row in movements}
        assert pairs in ({(8, 6), (6, 3)}, {(8, 5), (5, 3)})
        assert (await db.get(Product, sku)).stock_qty == 3


async def test_new_products_and_manual_edits_record_stock_history(async_client):
    payload = {'title': 'Stock test', 'category': 'cement', 'brand': 'Test', 'price': 200,
               'unit': 'bag', 'image': '/test.png', 'stock_qty': 12}
    for role, extra in [('admin', {'merchant_id': 'm1'}), ('vendor', {})]:
        token = auth('u_admin_1' if role == 'admin' else 'u_vendor_1')
        created = await async_client.post(f'{API}/{role}/products', headers=token, json={**payload, **extra})
        assert created.status_code == 200, created.text
        sku = created.json()['data']['id']
        edited = await async_client.put(f'{API}/{role}/products/{sku}', headers=token, json={'stock_qty': 15})
        assert edited.status_code == 200, edited.text
        history = await async_client.get(f'{API}/{role}/products/{sku}/stock-history', headers=token)
        records = {item['kind']: item for item in history.json()['data']['records']}
        assert records['initial']['beforeQty'] is None and records['initial']['afterQty'] == 12
        changed = records['admin_edit' if role == 'admin' else 'vendor_edit']
        assert (changed['beforeQty'], changed['afterQty'], changed['deltaQty']) == (12, 15, 3)

import asyncio
import uuid

import pytest
from sqlalchemy import select, text, update

from app.core.database import AsyncSessionLocal, engine
from app.models.order import Order, OrderItem, OrderStatus
from app.models.product import Product
from app.services.inventory_integrity import MAX_STOCK
from tests.helpers import API, auth, cash_order_body

pytestmark = pytest.mark.asyncio


async def _sku(stock: int = 5) -> str:
    sku = f'inventory-{uuid.uuid4().hex}'
    async with AsyncSessionLocal() as db:
        source = await db.get(Product, 'p1')
        db.add(Product(id=sku, title='Inventory test', category=source.category, brand='Test', price=10,
                       unit='bag', image='/test.png', merchant_id='m1', weight_kg=1, moq=1, stock_qty=stock))
        await db.commit()
    return sku


async def test_stock_changes_leave_room_for_reservation_release_and_preserve_sku_identity(async_client):
    sku = await _sku()
    buyer, vendor, admin = auth('u_buyer_1'), auth('u_vendor_1'), auth('u_admin_1')
    order = {**cash_order_body(), 'items': [{'productId': sku, 'quantity': 2}]}
    placed = await async_client.post(f'{API}/buyer/orders', json=order, headers=buyer)
    assert placed.status_code == 200, placed.text
    order_id = placed.json()['data']['orderId']
    direct = await async_client.post(f'{API}/vendor/update-stock', headers=vendor,
                                     json={'productId': sku, 'newStockQty': MAX_STOCK})
    assert direct.status_code == 409
    vendor_edit = await async_client.put(f'{API}/vendor/products/{sku}', headers=vendor, json={'stock_qty': MAX_STOCK})
    admin_edit = await async_client.put(f'{API}/admin/products/{sku}', headers=admin, json={'stock_qty': MAX_STOCK})
    assert vendor_edit.status_code == admin_edit.status_code == 409
    adjustment = await async_client.post(f'{API}/vendor/products/{sku}/adjust-stock', headers=vendor,
        json={'productId': sku, 'adjustmentQty': MAX_STOCK - 3, 'reason': 'test reconciliation'})
    assert adjustment.status_code == 409
    assert (await async_client.put(f'{API}/admin/products/{sku}', headers=admin, json={'unit': 'ton'})).status_code == 409
    assert (await async_client.put(f'{API}/vendor/products/{sku}', headers=vendor, json={'unit': 'ton'})).status_code == 409
    assert (await async_client.put(f'{API}/admin/products/{sku}', headers=admin, json={'merchant_id': 'm2'})).status_code == 409
    allowed = await async_client.post(f'{API}/vendor/update-stock', headers=vendor,
                                      json={'productId': sku, 'newStockQty': MAX_STOCK - 2})
    assert allowed.status_code == 200, allowed.text
    cancelled = await async_client.post(f'{API}/buyer/orders/{order_id}/cancel', headers=buyer)
    assert cancelled.status_code == 200, cancelled.text
    async with AsyncSessionLocal() as db:
        assert (await db.get(Product, sku)).stock_qty == MAX_STOCK
    # Historical orders still prevent changing the meaning of an existing SKU.
    assert (await async_client.put(f'{API}/admin/products/{sku}', headers=admin, json={'unit': 'ton'})).status_code == 409


async def test_legacy_overflow_cannot_partially_cancel_a_multi_item_order(async_client):
    first, second = sorted([await _sku(), await _sku()])
    buyer = auth('u_buyer_1')
    order = {**cash_order_body(), 'items': [{'productId': first, 'quantity': 1}, {'productId': second, 'quantity': 1}]}
    placed = await async_client.post(f'{API}/buyer/orders', json=order, headers=buyer)
    assert placed.status_code == 200, placed.text
    order_id = placed.json()['data']['orderId']
    # Simulate a legacy database inconsistency; this write is confined to the disposable test database.
    async with AsyncSessionLocal() as db:
        await db.execute(update(Product).where(Product.id == second).values(stock_qty=MAX_STOCK))
        await db.commit()
    cancelled = await async_client.post(f'{API}/buyer/orders/{order_id}/cancel', headers=buyer)
    assert cancelled.status_code == 409
    async with AsyncSessionLocal() as db:
        assert (await db.get(Order, order_id)).status == OrderStatus.CONFIRMED
        assert (await db.get(Product, first)).stock_qty == 4
        assert (await db.get(Product, second)).stock_qty == MAX_STOCK


async def test_stock_and_moq_validation_rejects_invalid_values(async_client):
    sku = await _sku()
    admin, vendor = auth('u_admin_1'), auth('u_vendor_1')
    for value in (True, -1, MAX_STOCK + 1):
        assert (await async_client.put(f'{API}/admin/products/{sku}', headers=admin, json={'stock_qty': value})).status_code == 422
        assert (await async_client.post(f'{API}/vendor/update-stock', headers=vendor,
                                       json={'productId': sku, 'newStockQty': value})).status_code == 422
    for value in (True, 0, 10001):
        assert (await async_client.put(f'{API}/vendor/products/{sku}', headers=vendor, json={'moq': value})).status_code == 422
    assert (await async_client.put(f'{API}/admin/products/{sku}', headers=admin, json={'merchant_id': 'not-a-store'})).status_code == 422


async def test_stock_reconciliation_and_cancellation_are_safe_when_concurrent(async_client):
    sku = await _sku()
    buyer, vendor = auth('u_buyer_1'), auth('u_vendor_1')
    placed = await async_client.post(f'{API}/buyer/orders', headers=buyer,
                                     json={**cash_order_body(), 'items': [{'productId': sku, 'quantity': 2}]})
    assert placed.status_code == 200, placed.text
    order_id = placed.json()['data']['orderId']
    stock, cancelled = await asyncio.gather(
        async_client.post(f'{API}/vendor/update-stock', headers=vendor,
                          json={'productId': sku, 'newStockQty': MAX_STOCK - 2}),
        async_client.post(f'{API}/buyer/orders/{order_id}/cancel', headers=buyer),
    )
    assert stock.status_code == cancelled.status_code == 200, (stock.text, cancelled.text)
    async with AsyncSessionLocal() as db:
        assert (await db.get(Order, order_id)).status == OrderStatus.CANCELLED
        assert (await db.get(Product, sku)).stock_qty in (MAX_STOCK - 2, MAX_STOCK)


async def test_invalid_legacy_reservation_does_not_change_stock_on_cancellation(async_client):
    sku = await _sku()
    buyer = auth('u_buyer_1')
    placed = await async_client.post(f'{API}/buyer/orders', headers=buyer,
                                     json={**cash_order_body(), 'items': [{'productId': sku, 'quantity': 1}]})
    assert placed.status_code == 200, placed.text
    order_id = placed.json()['data']['orderId']
    async with engine.connect() as connection:
        await connection.execute(text('PRAGMA ignore_check_constraints = ON'))
        try:
            await connection.execute(update(OrderItem).where(OrderItem.order_id == order_id).values(quantity=0))
            await connection.commit()
        finally:
            await connection.execute(text('PRAGMA ignore_check_constraints = OFF'))
            await connection.commit()
    cancelled = await async_client.post(f'{API}/buyer/orders/{order_id}/cancel', headers=buyer)
    assert cancelled.status_code == 409 and 'invalid reserved quantity' in cancelled.text
    stock_change = await async_client.post(f'{API}/vendor/update-stock', headers=auth('u_vendor_1'),
                                           json={'productId': sku, 'newStockQty': 5})
    assert stock_change.status_code == 409 and 'invalid reserved quantity' in stock_change.text
    async with AsyncSessionLocal() as db:
        assert (await db.get(Order, order_id)).status == OrderStatus.CONFIRMED
        assert (await db.get(Product, sku)).stock_qty == 4
        line = await db.scalar(select(OrderItem).where(OrderItem.order_id == order_id))
        line.quantity = 1
        await db.commit()

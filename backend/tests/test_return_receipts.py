import uuid
import asyncio
import pytest
from sqlalchemy import select, update

from app.core.database import AsyncSessionLocal
from app.models.delivery import DeliveryTrip, TripStatus
from app.models.order import Order, OrderItem, OrderStatus
from app.models.platform import Dispute
from app.models.product import Product
from app.models.return_receipt import ReturnReceipt
from app.models.damaged_stock_action import DamagedStockAction
from app.models.stock_movement import StockMovement
from app.services.inventory_integrity import MAX_STOCK
from tests.helpers import API, auth, cash_order_body
from tests.test_stock_history import create_product

pytestmark = pytest.mark.asyncio


async def setup_claim(client, delivered=True):
    sku = await create_product(stock=10)
    response = await client.post(f'{API}/buyer/orders', headers=auth('u_buyer_1'),
                                 json={**cash_order_body(), 'items': [{'productId': sku, 'quantity': 4}]})
    assert response.status_code == 200, response.text
    order_id = response.json()['data']['orderId']
    async with AsyncSessionLocal() as db:
        item = await db.scalar(select(OrderItem).where(OrderItem.order_id == order_id))
        if delivered:
            await db.execute(update(Order).where(Order.id == order_id).values(status=OrderStatus.DELIVERED))
            await db.execute(update(DeliveryTrip).where(DeliveryTrip.order_id == order_id).values(status=TripStatus.UNLOADED_COMPLETED))
        dispute_id = str(uuid.uuid4())
        db.add(Dispute(id=dispute_id, order_id=order_id, raised_by='u_buyer_1', issue_type='Damage', description='Test',
                       status='open', claimed_items=[{'orderItemId': item.id, 'title': item.product_title, 'quantity': 4, 'unit': item.unit}]))
        await db.commit()
        return sku, order_id, dispute_id, item.id


def body(item, quantity=1, disposition='restocked'):
    return {'orderItemId': item, 'quantity': quantity, 'disposition': disposition,
            'note': 'Goods received and inspected', 'confirmReceived': True}


async def test_return_receipts_are_idempotent_and_separate_damaged_stock(async_client):
    sku, order, claim, item = await setup_claim(async_client)
    url = f'{API}/admin/disputes/{claim}/returns'
    headers = {**auth('u_admin_1'), 'Idempotency-Key': str(uuid.uuid4())}
    first = await async_client.post(url, headers=headers, json=body(item, 2))
    assert first.status_code == 200, first.text
    retry = await async_client.post(url, headers=headers, json=body(item, 2))
    assert retry.status_code == 200 and retry.json()['data']['id'] == first.json()['data']['id']
    assert (await async_client.post(url, headers=headers, json=body(item, 1))).status_code == 409
    for payload in (body(item, 1), body(item, 1, 'damaged')):
        result = await async_client.post(url, headers={**auth('u_admin_1'), 'Idempotency-Key': str(uuid.uuid4())}, json=payload)
        assert result.status_code == 200, result.text
    excessive = await async_client.post(url, headers={**auth('u_admin_1'), 'Idempotency-Key': str(uuid.uuid4())}, json=body(item))
    assert excessive.status_code == 409
    listing = await async_client.get(f'{API}/admin/disputes', headers=auth('u_admin_1'))
    data = next(d for d in listing.json()['data'] if d['id'] == claim)
    assert len(data['returnReceipts']) == 3 and data['canRecordReturn']
    async with AsyncSessionLocal() as db:
        assert (await db.get(Product, sku)).stock_qty == 9
        movements = (await db.scalars(select(StockMovement).where(StockMovement.order_id == order, StockMovement.kind == 'returned'))).all()
        assert len(movements) == 2 and sum(m.delta_qty for m in movements) == 3
        assert len((await db.scalars(select(ReturnReceipt).where(ReturnReceipt.dispute_id == claim))).all()) == 3


async def test_return_requires_delivery_confirmation_and_admin(async_client):
    sku, order, claim, item = await setup_claim(async_client, delivered=False)
    url = f'{API}/admin/disputes/{claim}/returns'
    key = {'Idempotency-Key': str(uuid.uuid4())}
    assert (await async_client.post(url, headers={**auth('u_buyer_1'), **key}, json=body(item))).status_code == 403
    assert (await async_client.post(url, headers={**auth('u_admin_1'), **key}, json=body(item))).status_code == 409
    assert (await async_client.post(url, headers={**auth('u_admin_1'), **key}, json={**body(item), 'confirmReceived': False})).status_code == 422
    async with AsyncSessionLocal() as db:
        assert (await db.get(Product, sku)).stock_qty == 6
        assert not (await db.scalars(select(ReturnReceipt).where(ReturnReceipt.order_id == order))).all()


async def test_concurrent_receipts_cannot_exceed_claim(async_client):
    sku, order, claim, item = await setup_claim(async_client)
    url = f'{API}/admin/disputes/{claim}/returns'
    async def submit():
        return await async_client.post(url, headers={**auth('u_admin_1'), 'Idempotency-Key': str(uuid.uuid4())}, json=body(item, 3))
    results = await asyncio.gather(submit(), submit())
    assert sorted(result.status_code for result in results) == [200, 409]
    async with AsyncSessionLocal() as db:
        assert (await db.get(Product, sku)).stock_qty == 9
        assert len((await db.scalars(select(ReturnReceipt).where(ReturnReceipt.order_id == order))).all()) == 1


async def test_receipts_are_bounded_across_claims_and_visible_only_to_buyer(async_client):
    sku, order, claim, item = await setup_claim(async_client)
    second_claim = str(uuid.uuid4())
    async with AsyncSessionLocal() as db:
        first = await db.get(Dispute, claim)
        db.add(Dispute(id=second_claim, order_id=order, raised_by=first.raised_by, issue_type='Damage',
                       description='Additional case', status='open', claimed_items=first.claimed_items))
        await db.commit()
    headers = {**auth('u_admin_1'), 'Idempotency-Key': str(uuid.uuid4())}
    assert (await async_client.post(f'{API}/admin/disputes/{claim}/returns', headers=headers, json=body(item, 3))).status_code == 200
    headers['Idempotency-Key'] = str(uuid.uuid4())
    assert (await async_client.post(f'{API}/admin/disputes/{second_claim}/returns', headers=headers, json=body(item, 2))).status_code == 409
    tracking = await async_client.get(f'{API}/buyer/orders/{order}/tracking', headers=auth('u_buyer_1'))
    assert tracking.status_code == 200
    assert tracking.json()['data']['receivedReturns'][0]['quantity'] == 3
    assert (await async_client.get(f'{API}/buyer/orders/{order}/tracking', headers=auth('u_vendor_1'))).status_code in (403, 404)


async def test_damage_actions_are_audited_idempotent_and_never_exceed_receipt(async_client):
    sku, order, claim, item = await setup_claim(async_client)
    received = await async_client.post(f'{API}/admin/disputes/{claim}/returns',
        headers={**auth('u_admin_1'), 'Idempotency-Key': str(uuid.uuid4())}, json=body(item, 4, 'damaged'))
    assert received.status_code == 200, received.text
    receipt = received.json()['data']['id']
    vendor_items = (await async_client.get(f'{API}/vendor/products?limit=100', headers=auth('u_vendor_1'))).json()['data']['products']
    assert next(product for product in vendor_items if product['id'] == sku)['damagedReturnQty'] == 4
    url = f'{API}/admin/return-receipts/{receipt}/damaged-actions'
    data = {'quantity': 2, 'action': 'restocked', 'note': 'Inspected and safe to sell', 'confirmAction': True}
    headers = {**auth('u_admin_1'), 'Idempotency-Key': str(uuid.uuid4())}
    assert (await async_client.post(url, headers={**auth('u_buyer_1'), 'Idempotency-Key': 'bad'}, json=data)).status_code == 403
    assert (await async_client.post(url, headers=headers, json={**data, 'confirmAction': False})).status_code == 422
    first = await async_client.post(url, headers=headers, json=data)
    assert first.status_code == 200, first.text
    retry = await async_client.post(url, headers=headers, json=data)
    assert retry.json()['data']['id'] == first.json()['data']['id']
    assert (await async_client.post(url, headers=headers, json={**data, 'quantity': 1})).status_code == 409
    disposed = await async_client.post(url, headers={**auth('u_admin_1'), 'Idempotency-Key': str(uuid.uuid4())},
                                       json={**data, 'action': 'disposed', 'note': 'Disposal completed'})
    assert disposed.status_code == 200, disposed.text
    assert (await async_client.post(url, headers={**auth('u_admin_1'), 'Idempotency-Key': str(uuid.uuid4())}, json=data)).status_code == 409
    listing = (await async_client.get(f'{API}/admin/disputes', headers=auth('u_admin_1'))).json()['data']
    case = next(d for d in listing if d['id'] == claim)
    assert len(case['returnReceipts'][0]['damageActions']) == 2
    vendor_items = (await async_client.get(f'{API}/vendor/products?limit=100', headers=auth('u_vendor_1'))).json()['data']['products']
    assert next(product for product in vendor_items if product['id'] == sku)['damagedReturnQty'] == 0
    async with AsyncSessionLocal() as db:
        assert (await db.get(Product, sku)).stock_qty == 8
        actions = (await db.scalars(select(DamagedStockAction).where(DamagedStockAction.receipt_id == receipt))).all()
        assert len(actions) == 2 and sum(bool(a.stock_movement_id) for a in actions) == 1
        movement = await db.get(StockMovement, next(a.stock_movement_id for a in actions if a.stock_movement_id))
        assert movement.kind == 'damage_recovered' and movement.delta_qty == 2


async def test_concurrent_damage_actions_cannot_handle_same_units_twice(async_client):
    sku, order, claim, item = await setup_claim(async_client)
    received = await async_client.post(f'{API}/admin/disputes/{claim}/returns',
        headers={**auth('u_admin_1'), 'Idempotency-Key': str(uuid.uuid4())}, json=body(item, 4, 'damaged'))
    assert received.status_code == 200, received.text
    url = f"{API}/admin/return-receipts/{received.json()['data']['id']}/damaged-actions"
    async def submit():
        return await async_client.post(url, headers={**auth('u_admin_1'), 'Idempotency-Key': str(uuid.uuid4())},
            json={'quantity': 3, 'action': 'restocked', 'note': 'Inspected and safe to sell', 'confirmAction': True})
    results = await asyncio.gather(submit(), submit())
    assert sorted(r.status_code for r in results) == [200, 409]
    async with AsyncSessionLocal() as db:
        assert (await db.get(Product, sku)).stock_qty == 9


async def test_damage_restock_rejects_archived_or_overflow_without_losing_records(async_client):
    sku, order, claim, item = await setup_claim(async_client)
    received = await async_client.post(f'{API}/admin/disputes/{claim}/returns',
        headers={**auth('u_admin_1'), 'Idempotency-Key': str(uuid.uuid4())}, json=body(item, 1, 'damaged'))
    assert received.status_code == 200, received.text
    receipt = received.json()['data']['id']
    url = f'{API}/admin/return-receipts/{receipt}/damaged-actions'
    payload = {'quantity': 1, 'action': 'restocked', 'note': 'Inspected material', 'confirmAction': True}
    headers = {**auth('u_admin_1'), 'Idempotency-Key': str(uuid.uuid4())}
    async with AsyncSessionLocal() as db:
        await db.execute(update(Product).where(Product.id == sku).values(status='archived'))
        await db.commit()
    assert (await async_client.post(url, headers=headers, json=payload)).status_code == 409
    async with AsyncSessionLocal() as db:
        await db.execute(update(Product).where(Product.id == sku).values(status='approved', stock_qty=MAX_STOCK))
        await db.commit()
    assert (await async_client.post(url, headers=headers, json=payload)).status_code == 409
    async with AsyncSessionLocal() as db:
        assert (await db.get(Product, sku)).stock_qty == MAX_STOCK
        assert not (await db.scalars(select(DamagedStockAction).where(DamagedStockAction.receipt_id == receipt))).all()

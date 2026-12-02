import asyncio
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app.core.database import AsyncSessionLocal
from app.models.audit_log import AuditLog
from app.models.delivery import DeliveryTrip
from app.models.order import Order, OrderItem
from app.models.product import Product
from app.services import dispatch_service
from tests.helpers import API, auth, cash_order_body

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def checkout_sku():
    sku = f"test-{uuid.uuid4().hex}"
    async with AsyncSessionLocal() as db:
        source = await db.get(Product, "p1")
        db.add(Product(
            id=sku, title="Checkout test material", category=source.category, brand=source.brand,
            price=10.25, unit=source.unit, weight_kg=50, moq=1, stock_qty=5, image=source.image, merchant_id="m1",
        ))
        await db.commit()
    return sku


def checkout_body(sku, quantity):
    return {**cash_order_body(), "items": [{"productId": sku, "quantity": quantity}]}


async def test_concurrent_retry_reserves_stock_audits_and_dispatches_once(async_client, checkout_sku, monkeypatch):
    async def dispatch_failed(db, trip):
        dispatch_calls.append(trip.id)
        raise RuntimeError("Simulated dispatch outage after commit")

    dispatch_calls = []
    monkeypatch.setattr(dispatch_service, "dispatch_trip", dispatch_failed)
    sku = checkout_sku
    payload = checkout_body(sku, 5)
    headers = {**auth("u_buyer_1"), "Idempotency-Key": uuid.uuid4().hex}
    path = f"{API}/buyer/orders"
    results = await asyncio.gather(*(async_client.post(path, json=payload, headers=headers) for _ in range(3)))
    assert all(response.status_code == 200 for response in results), [response.text for response in results]
    order_id = results[0].json()["data"]["orderId"]
    assert all(response.json()["data"] == results[0].json()["data"] for response in results)
    assert len(dispatch_calls) == 1

    conflict = await async_client.post(path, json=checkout_body(sku, 4), headers=headers)
    assert conflict.status_code == 409
    async with AsyncSessionLocal() as db:
        assert (await db.get(Product, sku)).stock_qty == 0
        assert await db.scalar(select(func.count()).select_from(OrderItem).where(OrderItem.product_id == sku)) == 1
        assert await db.scalar(select(func.count()).select_from(DeliveryTrip).where(DeliveryTrip.order_id == order_id)) == 1
        assert await db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.target_id == order_id)) == 1


async def test_distinct_checkouts_cannot_oversell_and_failed_key_can_retry(async_client, checkout_sku):
    sku = checkout_sku
    path = f"{API}/buyer/orders"
    headers = [{**auth("u_buyer_1"), "Idempotency-Key": uuid.uuid4().hex} for _ in range(2)]
    payload = checkout_body(sku, 5)
    results = await asyncio.gather(*(async_client.post(path, json=payload, headers=key) for key in headers))
    assert sum(response.status_code == 200 for response in results) == 1
    failed_index = next(i for i, response in enumerate(results) if response.status_code != 200)
    assert results[failed_index].status_code in (400, 409)

    async with AsyncSessionLocal() as db:
        assert (await db.get(Product, sku)).stock_qty == 0
        await db.execute(update(Product).where(Product.id == sku).values(stock_qty=5))
        await db.commit()

    retried = await async_client.post(path, json=payload, headers=headers[failed_index])
    assert retried.status_code == 200
    async with AsyncSessionLocal() as db:
        assert (await db.get(Product, sku)).stock_qty == 0
        assert await db.scalar(select(func.count()).select_from(OrderItem).where(OrderItem.product_id == sku)) == 2


async def test_invalid_catalog_prices_quantities_and_weights_are_rejected(async_client, checkout_sku):
    sku = checkout_sku
    path = f"{API}/buyer/orders"
    headers = auth("u_buyer_1")
    product_path = f"{API}/admin/products/{sku}"
    admin = auth("u_admin_1")
    assert (await async_client.put(product_path, json={"price": -5}, headers=admin)).status_code == 422
    assert (await async_client.put(product_path, json={"weight_kg": 0}, headers=admin)).status_code == 422
    for quantity in (0, -1, 1.5, True):
        assert (await async_client.post(path, json=checkout_body(sku, quantity), headers=headers)).status_code == 422

    async with AsyncSessionLocal() as db:
        with pytest.raises(IntegrityError):
            await db.execute(update(Product).where(Product.id == sku).values(price=-5))
        await db.rollback()
    quote = await async_client.post(f"{API}/buyer/calculate-order", json=checkout_body(sku, 1))
    assert quote.status_code == 200
    async with AsyncSessionLocal() as db:
        assert (await db.get(Product, sku)).stock_qty == 5
        assert await db.scalar(select(func.count()).select_from(Order).join(OrderItem).where(OrderItem.product_id == sku)) == 0


async def test_archived_sku_keeps_existing_order_and_releases_its_reservation(async_client, checkout_sku):
    sku = checkout_sku
    buyer, vendor = auth("u_buyer_1"), auth("u_vendor_1")
    placed = await async_client.post(f"{API}/buyer/orders", headers=buyer, json=checkout_body(sku, 2))
    assert placed.status_code == 200, placed.text
    order_id = placed.json()["data"]["orderId"]
    params = {"search": "Checkout test material", "limit": 100}
    listings = (await async_client.get(f"{API}/vendor/products", headers=vendor, params=params)).json()["data"]["products"]
    sku_row = next(row for row in listings if row["id"] == sku)
    assert sku_row["stockQty"] == 3 and sku_row["reservedQty"] == 2
    archived = await async_client.delete(f"{API}/vendor/products/{sku}", headers=vendor)
    assert archived.status_code == 200 and archived.json()["data"]["archived"]
    assert (await async_client.get(f"{API}/buyer/products/{sku}")).status_code == 404
    assert (await async_client.get(f"{API}/buyer/orders/{order_id}/receipt", headers=buyer)).status_code == 200
    assert (await async_client.post(f"{API}/buyer/orders/{order_id}/cancel", headers=buyer)).status_code == 200
    async with AsyncSessionLocal() as db:
        product = await db.get(Product, sku)
        assert product.status == "archived" and product.stock_qty == 5

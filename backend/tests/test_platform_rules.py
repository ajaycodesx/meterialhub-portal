from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient
from sqlalchemy import select, update

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.order import Order, OrderStatus
from app.models.product import Product
from app.services import platform_settings
from app.services.order_maintenance import ONLINE_PAYMENT_MODE, expire_unpaid_orders
from tests.helpers import auth, cash_order_body, place_cash_order

pytestmark = pytest.mark.asyncio

API = settings.API_V1_STR


async def _set_setting(client: AsyncClient, **changes):
    res = await client.post(f"{API}/admin/settings", json=changes, headers=auth("u_admin_1"))
    assert res.status_code == 200, res.text
    return res.json()["data"]


async def test_unimplemented_tax_setting_is_not_silently_accepted(async_client: AsyncClient):
    response = await async_client.post(
        f"{API}/admin/settings", json={"defaultGstPercent": 5}, headers=auth("u_admin_1"),
    )
    assert response.status_code == 422
    assert "fixed 18% estimate" in response.text


async def _place_online_order(client: AsyncClient) -> str:
    body = cash_order_body()
    body["paymentMode"] = ONLINE_PAYMENT_MODE
    res = await client.post(f"{API}/buyer/orders", json=body, headers=auth("u_buyer_1"))
    assert res.status_code == 200, res.text
    return res.json()["data"]["orderId"]


async def _stock(product_id: str) -> int:
    async with AsyncSessionLocal() as db:
        return (await db.execute(select(Product.stock_qty).where(Product.id == product_id))).scalar_one()


async def _set_order(order_id: str, **values):
    async with AsyncSessionLocal() as db:
        await db.execute(update(Order).where(Order.id == order_id).values(**values))
        await db.commit()


async def test_admin_commission_setting_only_changes_future_order_terms(async_client: AsyncClient):
    await _set_setting(async_client, platformCommissionPercent=5.0)
    first = await place_cash_order(async_client)
    await _set_setting(async_client, platformCommissionPercent=10.0)
    try:
        second = await place_cash_order(async_client)
        for order_id, basis_points in ((first, 500), (second, 1000)):
            result = await async_client.get(f"{API}/admin/settlements/orders/{order_id}", headers=auth("u_admin_1"))
            assert result.status_code == 200, result.text
            assert result.json()["data"]["terms"]["commissionBps"] == basis_points
    finally:
        await _set_setting(async_client, platformCommissionPercent=5.0)


async def test_settings_are_stored_in_the_database(async_client: AsyncClient):
    await _set_setting(async_client, serviceRadiusKm=12.0)
    try:
        async with AsyncSessionLocal() as db:
            stored = await platform_settings.get_platform_settings(db)
        assert stored["serviceRadiusKm"] == 12.0
    finally:
        await _set_setting(async_client, serviceRadiusKm=15.0)


async def test_default_service_radius_is_15_km():
    async with AsyncSessionLocal() as db:
        assert (await platform_settings.get_platform_settings(db))["serviceRadiusKm"] == 15.0


async def test_maintenance_mode_blocks_new_orders(async_client: AsyncClient):
    await _set_setting(async_client, maintenanceMode=True)
    try:
        res = await async_client.post(f"{API}/buyer/orders", json=cash_order_body(), headers=auth("u_buyer_1"))
        assert res.status_code == 503
    finally:
        await _set_setting(async_client, maintenanceMode=False)


async def test_unpaid_online_order_is_cancelled_and_stock_returned(async_client: AsyncClient):
    # Release unpaid orders left behind by other tests so only this test's order changes stock.
    async with AsyncSessionLocal() as db:
        await expire_unpaid_orders(db, now=datetime.now(timezone.utc) + timedelta(hours=2))

    before = await _stock("p1")
    order_id = await _place_online_order(async_client)
    assert await _stock("p1") == before - 1

    async with AsyncSessionLocal() as db:
        # Inside the payment window nothing happens.
        assert order_id not in await expire_unpaid_orders(db)
    assert await _stock("p1") == before - 1

    async with AsyncSessionLocal() as db:
        later = datetime.now(timezone.utc) + timedelta(hours=2)
        assert order_id in await expire_unpaid_orders(db, now=later)

    assert await _stock("p1") == before
    async with AsyncSessionLocal() as db:
        order = (await db.execute(select(Order).where(Order.id == order_id))).scalar_one()
    assert order.status == OrderStatus.CANCELLED


async def test_unpaid_order_does_not_count_as_sales(async_client: AsyncClient):
    order_id = await _place_online_order(async_client)
    res = await async_client.get(f"{API}/vendor/settlements", headers=auth("u_vendor_1"))
    record = next(t for t in res.json()["data"]["transactions"] if t["orderId"] == order_id)
    assert record["platformFee"] == 0.0
    assert record["netSettlement"] == 0.0
    assert record["paymentId"] is None


async def test_buyer_dispute_reaches_admin_and_can_be_resolved(async_client: AsyncClient):
    order_id = await place_cash_order(async_client)
    body = {"issueType": "damaged_material", "description": "Three cement bags arrived torn and wet."}

    created = await async_client.post(f"{API}/buyer/orders/{order_id}/dispute", json=body, headers=auth("u_buyer_1"))
    assert created.status_code == 200, created.text
    dispute_id = created.json()["data"]["disputeId"]

    duplicate = await async_client.post(f"{API}/buyer/orders/{order_id}/dispute", json=body, headers=auth("u_buyer_1"))
    assert duplicate.status_code == 409

    # Another account cannot raise a dispute on this order.
    foreign = await async_client.post(f"{API}/buyer/orders/{order_id}/dispute", json=body, headers=auth("u_vendor_1"))
    assert foreign.status_code == 404

    listed = await async_client.get(f"{API}/admin/disputes", headers=auth("u_admin_1"))
    row = next(d for d in listed.json()["data"] if d["id"] == dispute_id)
    assert row["orderId"] == order_id
    assert row["buyerName"]
    assert row["issueType"] == "damaged_material"

    resolved = await async_client.post(
        f"{API}/admin/disputes/{dispute_id}",
        json={"status": "resolved_refund", "resolutionNotes": "Refund approved after photo review."},
        headers=auth("u_admin_1"),
    )
    assert resolved.status_code == 409
    resolved = await async_client.post(
        f"{API}/admin/disputes/{dispute_id}",
        json={"status": "dismissed", "resolutionNotes": "Case closed after photo review."},
        headers=auth("u_admin_1"),
    )
    assert resolved.status_code == 200
    listed_again = await async_client.get(f"{API}/admin/disputes", headers=auth("u_admin_1"))
    assert next(d for d in listed_again.json()["data"] if d["id"] == dispute_id)["status"] == "dismissed"


async def test_order_can_be_rated_only_once(async_client: AsyncClient):
    order_id = await place_cash_order(async_client)
    await _set_order(order_id, status=OrderStatus.DELIVERED)

    first = await async_client.post(f"{API}/buyer/orders/{order_id}/rate", json={"rating": 5}, headers=auth("u_buyer_1"))
    assert first.status_code == 200, first.text
    second = await async_client.post(f"{API}/buyer/orders/{order_id}/rate", json={"rating": 1}, headers=auth("u_buyer_1"))
    assert second.status_code == 409


async def test_paid_online_order_cannot_be_cancelled_without_refund(async_client: AsyncClient):
    order_id = await place_cash_order(async_client)
    await _set_order(order_id, payment_id="pay_test_123")

    res = await async_client.post(f"{API}/buyer/orders/{order_id}/cancel", json={}, headers=auth("u_buyer_1"))
    assert res.status_code == 400
    assert "refund" in res.json()["detail"].lower()


async def test_admin_overview_has_real_category_breakdown(async_client: AsyncClient):
    await place_cash_order(async_client)
    res = await async_client.get(f"{API}/admin/overview", headers=auth("u_admin_1"))
    assert res.status_code == 200
    breakdown = res.json()["data"]["categoryBreakdown"]
    assert breakdown, "a confirmed order must produce at least one category row"
    assert all(row["gmv"] > 0 and row["name"] for row in breakdown)
    assert sum(row["share"] for row in breakdown) == pytest.approx(100.0, abs=0.5)
    assert breakdown == sorted(breakdown, key=lambda row: row["gmv"], reverse=True)

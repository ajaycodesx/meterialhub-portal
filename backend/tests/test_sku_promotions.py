from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.models.deal import Deal
from app.models.order import OrderItem
from tests.helpers import API, auth, cash_order_body

pytestmark = pytest.mark.asyncio


def promotion_terms(product_id: str, rate: float, quantity: int) -> dict:
    return {
        "productId": product_id,
        "dealRate": rate,
        "minQuantity": quantity,
        "expiresAt": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
    }


async def test_new_admin_sku_uses_same_promotion_in_catalog_and_checkout(async_client: AsyncClient):
    admin = auth("u_admin_1")
    buyer = auth("u_buyer_1")
    sku = {
        "title": "Promotion Test Cement",
        "category": "cement",
        "brand": "Promotion Test",
        "merchant_id": "m1",
        "price": 200,
        "unit": "Bag",
        "moq": 2,
        "image": "/images/cement_aggregates.png",
        "stock_qty": 20,
    }
    created = await async_client.post(f"{API}/admin/products", json=sku, headers=admin)
    assert created.status_code == 200, created.text
    sku_id = created.json()["data"]["id"]
    published = await async_client.post(f"{API}/admin/deals", json=promotion_terms(sku_id, 175, 4), headers=admin)
    assert published.status_code == 200, published.text

    home = (await async_client.get(f"{API}/buyer/home")).json()["data"]
    deal = next(deal for deal in home["trendingDeals"] if deal["productId"] == sku_id)
    assert (deal["material"], deal["originalRate"], deal["dealRate"]) == (sku["title"], 200, 175)
    catalog = (await async_client.get(f"{API}/buyer/catalog?category=cement")).json()["data"]
    product = next(product for product in catalog["products"] if product["id"] == sku_id)
    detail = (await async_client.get(f"{API}/buyer/products/{sku_id}")).json()["data"]["product"]
    assert product["price"] == detail["price"] == 200
    assert product["promotions"] == detail["promotions"]
    assert detail["promotions"][0]["id"] == deal["id"]

    order = cash_order_body()
    order["merchantId"] = detail["merchantId"]
    invalid_items = [{"productId": sku_id, "quantity": 1}]
    invalid_quote = await async_client.post(f"{API}/buyer/calculate-order", json={
        "merchantId": order["merchantId"], "items": invalid_items,
    })
    invalid_order = await async_client.post(f"{API}/buyer/orders", json={
        **order, "items": invalid_items,
    }, headers=buyer)
    assert invalid_quote.status_code == invalid_order.status_code == 400

    items = [{"productId": sku_id, "quantity": 2}, {"productId": sku_id, "quantity": 2}]
    order["items"] = items
    quote = (await async_client.post(f"{API}/buyer/calculate-order", json={
        "merchantId": order["merchantId"], "items": items,
    })).json()["data"]
    below_minimum = (await async_client.post(f"{API}/buyer/calculate-order", json={
        "items": [items[0]],
    })).json()["data"]
    assert below_minimum["itemsTotal"] == 400
    assert quote["itemsTotal"] == 700
    placed = await async_client.post(f"{API}/buyer/orders", json={
        **order, "expectedGrandTotal": quote["grandTotal"],
    }, headers=buyer)
    assert placed.status_code == 200, placed.text
    order_data = placed.json()["data"]
    assert order_data["grandTotal"] == quote["grandTotal"]
    assert order_data["items"][0]["price"] == 175
    async with AsyncSessionLocal() as db:
        line = await db.scalar(select(OrderItem).where(OrderItem.order_id == order_data["orderId"]))
        assert (line.unit_price, line.quantity, line.subtotal) == (175, 4, 700)
        saved = await db.get(Deal, deal["id"])
        saved.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        await db.commit()

    rejected = await async_client.post(f"{API}/buyer/orders", json={
        **order, "expectedGrandTotal": quote["grandTotal"],
    }, headers=buyer)
    assert rejected.status_code == 409
    home = (await async_client.get(f"{API}/buyer/home")).json()["data"]
    assert all(deal["productId"] != sku_id for deal in home["trendingDeals"])


async def test_vendor_proposal_is_store_scoped_and_needs_approval(async_client: AsyncClient):
    admin = auth("u_admin_1")
    vendor = auth("u_vendor_1")
    endpoint = f"{API}/vendor/deals/propose"
    other_store = await async_client.post(endpoint, json=promotion_terms("p8", 10, 6), headers=vendor)
    assert other_store.status_code == 404
    vendor_deals = (await async_client.get(f"{API}/vendor/deals", headers=vendor)).json()["data"]
    assert all(deal["productId"] != "p8" for deal in vendor_deals)

    proposed = await async_client.post(endpoint, json=promotion_terms("p12", 800, 8), headers=vendor)
    assert proposed.status_code == 200, proposed.text
    vendor_deals = (await async_client.get(f"{API}/vendor/deals", headers=vendor)).json()["data"]
    deal = next(deal for deal in vendor_deals if deal["productId"] == "p12")
    assert deal["status"] == "pending" and not deal["active"]
    history = (await async_client.get(f"{API}/vendor/products/p12/promotion-history", headers=vendor)).json()["data"]["records"]
    assert any(event['dealId'] == deal['id'] and event['observation'] == 'proposed' and event['status'] == 'pending' for event in history)
    detail = (await async_client.get(f"{API}/buyer/products/p12")).json()["data"]["product"]
    assert detail["promotions"] == []

    reviewed = await async_client.post(f"{API}/admin/deals", json={
        "id": deal["id"], "status": "approved",
    }, headers=admin)
    assert reviewed.status_code == 200, reviewed.text
    history = (await async_client.get(f"{API}/vendor/products/p12/promotion-history", headers=vendor)).json()["data"]["records"]
    assert any(event['dealId'] == deal['id'] and event['observation'] == 'updated' and event['status'] == 'approved' for event in history)
    detail = (await async_client.get(f"{API}/buyer/products/p12")).json()["data"]["product"]
    assert detail["promotions"][0]["dealRate"] == 800

    withdrawn = await async_client.post(f"{API}/admin/deals", json={
        "id": deal["id"], "status": "rejected",
    }, headers=admin)
    assert withdrawn.status_code == 200, withdrawn.text
    detail = (await async_client.get(f"{API}/buyer/products/p12")).json()["data"]["product"]
    assert detail["promotions"] == []


async def test_checkout_rejects_invalid_cart_and_delivery_site(async_client: AsyncClient):
    buyer = auth("u_buyer_1")
    order = cash_order_body()
    quote_url = f"{API}/buyer/calculate-order"
    order_url = f"{API}/buyer/orders"

    for items, expected_status in (
        ([{"productId": "unknown-sku", "quantity": 1}], 404),
        ([{"productId": "p8", "quantity": 5}], 400),
        ([{"productId": "p1", "quantity": 9999}], 400),
        ([{"productId": "p1", "quantity": 6000}] * 2, 422),
    ):
        quote = await async_client.post(quote_url, json={"merchantId": "m1", "items": items})
        placed = await async_client.post(order_url, json={**order, "items": items}, headers=buyer)
        assert quote.status_code == placed.status_code == expected_status

    for changes in ({"items": []}, {"deliveryAddress": " "}, {"pincode": "68203"}):
        placed = await async_client.post(order_url, json={**order, **changes}, headers=buyer)
        assert placed.status_code == 422

    delivery = {"deliveryLatitude": 10.8, "deliveryLongitude": 76.3}
    quote = await async_client.post(quote_url, json={"merchantId": "m1", "items": order["items"], **delivery})
    assert quote.status_code == 200
    assert not quote.json()["data"]["isDeliverable"]
    placed = await async_client.post(order_url, json={**order, **delivery}, headers=buyer)
    assert placed.status_code == 400

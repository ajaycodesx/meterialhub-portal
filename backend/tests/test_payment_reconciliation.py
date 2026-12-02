import asyncio
import hashlib
import hmac
import json
import uuid

import pytest

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.delivery import DeliveryTrip
from app.models.dispatch import DispatchOffer
from app.models.product import Product
from app.services.payment_service import payment_service
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from tests.helpers import API, auth, cash_order_body

pytestmark = pytest.mark.asyncio
BUYER = auth("u_buyer_1")
ADMIN = auth("u_admin_1")
SECRET = "test-webhook-secret"


async def online_order(client):
    created = await client.post(f"{API}/buyer/orders", headers=BUYER, json={
        **cash_order_body(), "paymentMode": "Online Payment (Razorpay)",
    })
    assert created.status_code == 200, created.text
    order_id = created.json()["data"]["orderId"]
    url = f"{API}/payment/create-order"
    started = await asyncio.gather(*(client.post(url, headers=BUYER, json={"order_id": order_id}) for _ in range(2)))
    assert all(reply.status_code == 200 for reply in started), [reply.text for reply in started]
    gateway = started[0].json()["data"]
    assert gateway["id"] == started[1].json()["data"]["id"]
    return order_id, gateway


async def capture(client, gateway, *, payment_id, event_id, signed=True):
    return await webhook(client, "payment.captured", "payment", {
        "id": payment_id, "order_id": gateway["id"], "amount": gateway["amount"], "currency": "INR", "status": "captured",
    }, event_id=event_id, signed=signed)


async def webhook(client, event, kind, entity, *, event_id, signed=True):
    body = json.dumps({"event": event, "payload": {kind: {"entity": entity}}}).encode()
    signature = hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest() if signed else "invalid"
    return await client.post(f"{API}/payment/webhook", content=body, headers={
        "X-Razorpay-Signature": signature, "X-Razorpay-Event-Id": event_id,
    })


async def test_webhook_replay_and_refund_balance_across_routes(async_client, monkeypatch):
    monkeypatch.setattr(settings, "RAZORPAY_WEBHOOK_SECRET", SECRET)
    order_id, gateway = await online_order(async_client)
    payment_id = f"pay_{uuid.uuid4().hex}"
    event_id = uuid.uuid4().hex
    forged = await capture(async_client, gateway, payment_id=payment_id, event_id=event_id, signed=False)
    assert forged.status_code == 400
    for _ in range(2):
        reply = await capture(async_client, gateway, payment_id=payment_id, event_id=event_id)
        assert reply.status_code == 200, reply.text

    tracking = await async_client.get(f"{API}/buyer/orders/{order_id}/tracking", headers=BUYER)
    assert tracking.json()["data"]["status"] == "confirmed"
    assert tracking.json()["data"]["paidAt"]
    receipt_url = f"{API}/buyer/orders/{order_id}/receipt"
    receipt = await async_client.get(receipt_url, headers=BUYER)
    assert receipt.status_code == 200 and order_id in receipt.text
    assert receipt.headers["cache-control"] == "private, no-store"
    assert (await async_client.get(receipt_url, headers=auth("u_vendor_1"))).status_code == 404

    partial = gateway["amount"] * 7 // 10
    refund_url = f"{API}/payment/refund"
    key = {**ADMIN, "Idempotency-Key": uuid.uuid4().hex}
    results = await asyncio.gather(*(async_client.post(refund_url, headers=key, json={
        "payment_id": payment_id, "amount": partial,
    }) for _ in range(2)))
    assert all(result.status_code == 200 for result in results), [result.text for result in results]
    assert results[0].json()["data"]["refund_id"] == results[1].json()["data"]["refund_id"]
    excessive = await async_client.post(f"{API}/admin/payments/refund", headers=ADMIN, json={
        "orderId": order_id, "amount": partial / 100, "reason": "Test cap across endpoints",
    })
    assert excessive.status_code == 400
    rest = await async_client.post(refund_url, headers=ADMIN, json={"payment_id": payment_id})
    assert rest.json()["data"]["amount"] == gateway["amount"] - partial


async def test_late_capture_does_not_reopen_cancelled_order(async_client, monkeypatch):
    monkeypatch.setattr(settings, "RAZORPAY_WEBHOOK_SECRET", SECRET)
    order_id, gateway = await online_order(async_client)
    path = f"{API}/buyer/orders/{order_id}"
    assert (await async_client.post(f"{path}/cancel", headers=BUYER)).status_code == 200
    payment_id = f"pay_late_{uuid.uuid4().hex}"
    reply = await capture(async_client, gateway, payment_id=payment_id, event_id=uuid.uuid4().hex)
    assert reply.status_code == 200, reply.text
    order = (await async_client.get(f"{path}/tracking", headers=BUYER)).json()["data"]
    assert order["status"] == "cancelled" and order["paidAt"]
    assert order["trip"]["status"] == "cancelled"
    assert (await async_client.post(f"{API}/payment/refund", headers=ADMIN, json={"payment_id": payment_id})).status_code == 200


async def test_admin_cancellation_restores_stock_once_and_retires_offers(async_client):
    async with AsyncSessionLocal() as db:
        initial_stock = (await db.get(Product, "p1")).stock_qty
    key = uuid.uuid4().hex
    result = await async_client.post(f"{API}/buyer/orders", headers={**BUYER, "Idempotency-Key": key}, json=cash_order_body())
    assert result.status_code == 200, result.text
    order_id = result.json()["data"]["orderId"]
    recovery = f"{API}/buyer/checkout-attempts/{key}"
    assert (await async_client.get(recovery, headers=BUYER)).json()["data"]["orderId"] == order_id
    assert (await async_client.get(recovery, headers=auth("u_vendor_1"))).status_code == 404

    offer_id = f"test-{uuid.uuid4().hex}"
    async with AsyncSessionLocal() as db:
        trip = await db.scalar(select(DeliveryTrip).where(DeliveryTrip.order_id == order_id))
        db.add(DispatchOffer(id=offer_id, trip_id=trip.id, driver_id="u_driver_1", status="offered", distance_km=1.0,
                             expires_at=datetime.now(timezone.utc) + timedelta(minutes=1)))
        await db.commit()
    path = f"{API}/admin/orders/{order_id}/status"
    first = await async_client.post(path, headers=ADMIN, json={"status": "cancelled"})
    assert first.status_code == 200, first.text
    assert (await async_client.post(path, headers=ADMIN, json={"status": "cancelled"})).status_code == 409
    assert (await async_client.post(f"{API}/driver/offers/{offer_id}/accept", headers=auth("u_driver_1"))).status_code == 409
    async with AsyncSessionLocal() as db:
        assert (await db.get(Product, "p1")).stock_qty == initial_stock
        assert (await db.get(DispatchOffer, offer_id)).status == "cancelled"


async def test_gateway_timeout_recovers_without_a_second_create(async_client, monkeypatch):
    placed = await async_client.post(f"{API}/buyer/orders", headers=BUYER, json={
        **cash_order_body(), "paymentMode": "Online Payment (Razorpay)",
    })
    assert placed.status_code == 200, placed.text
    order_id = placed.json()["data"]["orderId"]
    calls = []

    async def create_once(*args, **kwargs):
        calls.append("create")
        raise TimeoutError("Gateway order creation response was lost")

    async def recover(receipt, amount, started_at):
        assert receipt == order_id and amount > 0 and started_at.tzinfo
        calls.append("recover")
        return {"id": f"order_{order_id}"}

    monkeypatch.setattr(payment_service, "simulation_mode", False)
    monkeypatch.setattr(payment_service, "create_payment_order", create_once)
    monkeypatch.setattr(payment_service, "recover_gateway_order", recover)
    url = f"{API}/payment/create-order"
    assert (await async_client.post(url, headers=BUYER, json={"order_id": order_id})).status_code == 502
    for _ in range(2):
        result = await async_client.post(url, headers=BUYER, json={"order_id": order_id})
        assert result.status_code == 200, result.text
        assert result.json()["data"]["id"] == f"order_{order_id}"
    assert calls == ["create", "recover"]


async def test_unmatched_capture_survives_retry_and_recovers_by_gateway_receipt(async_client, monkeypatch):
    from types import SimpleNamespace

    from app.models.order import Order

    monkeypatch.setattr(settings, "RAZORPAY_WEBHOOK_SECRET", SECRET)
    order_id, gateway = await online_order(async_client)
    async with AsyncSessionLocal() as db:
        order = await db.get(Order, order_id)
        order.payment_order_id = None
        order.gateway_create_started_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        await db.commit()

    payment_id = f"pay_unmatched_{uuid.uuid4().hex}"
    event_id = uuid.uuid4().hex
    for _ in range(2):
        assert (await capture(async_client, gateway, payment_id=payment_id, event_id=event_id)).status_code == 200
    path = f"{API}/admin/payments/exceptions"
    assert (await async_client.get(path, headers=BUYER)).status_code == 403
    events = (await async_client.get(path, headers=ADMIN)).json()["data"]["items"]
    assert len([item for item in events if item["id"] == event_id]) == 1
    setups = (await async_client.get(path, headers=ADMIN, params={"kind": "setup"})).json()["data"]["items"]
    assert order_id in {item["id"] for item in setups}

    async def fetch_payment(identifier):
        assert identifier == payment_id
        return {"id": payment_id, "order_id": gateway["id"], "amount": gateway["amount"], "currency": "INR", "status": "captured"}

    def fetch_order(identifier, **kwargs):
        assert identifier == gateway["id"]
        return {**gateway, "receipt": order_id}

    monkeypatch.setattr(payment_service, "simulation_mode", False)
    monkeypatch.setattr(payment_service, "client", SimpleNamespace(order=SimpleNamespace(fetch=fetch_order)))
    monkeypatch.setattr(payment_service, "get_payment_details", fetch_payment)
    for _ in range(2):
        reply = await async_client.post(f"{path}/event/{event_id}/check", headers=ADMIN)
        assert reply.json()["data"]["result"] == "resolved", reply.text
    events = (await async_client.get(path, headers=ADMIN)).json()["data"]["items"]
    assert event_id not in {item["id"] for item in events}
    tracking = (await async_client.get(f"{API}/buyer/orders/{order_id}/tracking", headers=BUYER)).json()["data"]
    assert tracking["status"] == "confirmed"


async def test_provider_refunds_reduce_balance_and_chargeback_holds_new_refunds(async_client, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(settings, "RAZORPAY_WEBHOOK_SECRET", SECRET)
    order_id, gateway = await online_order(async_client)
    payment_id = f"pay_disputed_{uuid.uuid4().hex}"
    reply = await capture(async_client, gateway, payment_id=payment_id, event_id=uuid.uuid4().hex)
    assert reply.status_code == 200, reply.text
    amount = gateway["amount"] * 7 // 10
    provider_refund = {
        "id": f"rfnd_external_{uuid.uuid4().hex}", "payment_id": payment_id,
        "amount": amount, "currency": "INR", "status": "processed",
    }
    monkeypatch.setattr(payment_service, "simulation_mode", False)
    monkeypatch.setattr(payment_service, "client", SimpleNamespace(payment=SimpleNamespace(
        fetch_multiple_refund=lambda *args, **kwargs: {"items": [provider_refund]},
    )))
    refund_url = f"{API}/payment/refund"
    response = await async_client.post(refund_url, headers=ADMIN, json={"payment_id": payment_id, "amount": amount})
    assert response.status_code == 400, response.text
    assert f"{gateway['amount'] - amount} paise" in response.json()["detail"]

    event_id = uuid.uuid4().hex
    dispute = {"id": f"disp_{event_id}", "payment_id": payment_id, "amount": 100, "currency": "INR"}
    reply = await webhook(async_client, "payment.dispute.created", "dispute", dispute, event_id=event_id)
    assert reply.status_code == 200, reply.text
    response = await async_client.post(refund_url, headers=ADMIN, json={"payment_id": payment_id, "amount": 100})
    assert response.status_code == 409, response.text
    path = f"{API}/admin/payments/exceptions"
    events = (await async_client.get(path, headers=ADMIN)).json()["data"]["items"]
    assert any(item["id"] == event_id and item["status"] == "chargeback" and item["orderId"] == order_id for item in events)
    payment_service.client.dispute = SimpleNamespace(fetch=lambda *args, **kwargs: {**dispute, "status": "won", "amount_deducted": 0})
    response = await async_client.post(f"{path}/event/{event_id}/check", headers=ADMIN)
    assert response.json()["data"]["result"] == "resolved", response.text


async def test_checkout_uses_configured_payment_methods(async_client, monkeypatch):
    method_url = f"{API}/buyer/payment-methods"
    order_url = f"{API}/buyer/orders"
    monkeypatch.setattr(settings, "ENVIRONMENT", "staging")
    monkeypatch.setattr(settings, "COD_ENABLED", None)
    monkeypatch.setattr(payment_service, "simulation_mode", True)
    assert (await async_client.get(method_url)).json()["data"] == []
    assert (await async_client.post(order_url, headers=BUYER, json=cash_order_body())).status_code == 422
    assert (await async_client.post(order_url, headers=BUYER, json={
        **cash_order_body(), "paymentMode": "Online Payment (Razorpay)",
    })).status_code == 422
    monkeypatch.setattr(settings, "COD_ENABLED", True)
    assert (await async_client.get(method_url)).json()["data"] == ["Cash on Unloading"]
    monkeypatch.setattr(payment_service, "simulation_mode", False)
    monkeypatch.setattr(settings, "RAZORPAY_WEBHOOK_SECRET", SECRET)
    assert set((await async_client.get(method_url)).json()["data"]) == {"Cash on Unloading", "Online Payment (Razorpay)"}


async def test_dispute_resolution_requires_its_own_processed_refund(async_client, monkeypatch):
    monkeypatch.setattr(settings, "RAZORPAY_WEBHOOK_SECRET", SECRET)
    order_id, gateway = await online_order(async_client)
    payment_id = f"pay_claim_{uuid.uuid4().hex}"
    assert (await capture(async_client, gateway, payment_id=payment_id, event_id=uuid.uuid4().hex)).status_code == 200
    order_path = f"{API}/buyer/orders/{order_id}"
    assert (await async_client.get(f"{order_path}/dispute-items", headers=auth("u_vendor_1"))).status_code == 404
    lines = (await async_client.get(f"{order_path}/dispute-items", headers=BUYER)).json()["data"]
    line_id = lines[0]["orderItemId"]
    claim_data = {
        "issueType": "damaged_material", "description": "A bag was damaged on delivery.",
    }
    excessive = await async_client.post(f"{order_path}/dispute", headers=BUYER, json={
        **claim_data, "items": [{"orderItemId": line_id, "quantity": lines[0]["quantity"] + 1}],
    })
    assert excessive.status_code == 422, excessive.text
    claim_data["items"] = [{"orderItemId": line_id, "quantity": lines[0]["quantity"]}]
    claim = await async_client.post(f"{order_path}/dispute", headers=BUYER, json=claim_data)
    assert claim.status_code == 200, claim.text
    case_id = claim.json()["data"]["disputeId"]
    path = f"{API}/admin/disputes/{case_id}"
    unrelated = await async_client.post(f"{API}/payment/refund", headers=ADMIN, json={"payment_id": payment_id, "amount": 100})
    assert unrelated.status_code == 200, unrelated.text
    resolve = {"status": "resolved_refund", "resolutionNotes": "The linked refund was processed."}
    assert (await async_client.post(path, headers=ADMIN, json=resolve)).status_code == 409
    key = {**ADMIN, "Idempotency-Key": uuid.uuid4().hex}
    details = {"amountPaise": 100, "reason": "Approved claim for damaged material"}
    first = await async_client.post(f"{path}/refund", headers=key, json=details)
    replay = await async_client.post(f"{path}/refund", headers=key, json=details)
    assert first.status_code == 200 and first.json()["data"] == replay.json()["data"], [first.text, replay.text]
    assert (await async_client.post(f"{path}/refund", headers={**ADMIN, "Idempotency-Key": uuid.uuid4().hex}, json=details)).status_code == 409
    assert (await async_client.post(path, headers=ADMIN, json=resolve)).status_code == 200
    assert (await async_client.post(f"{order_path}/dispute", headers=BUYER, json=claim_data)).status_code == 422
    tracking = (await async_client.get(f"{API}/buyer/orders/{order_id}/tracking", headers=BUYER)).json()["data"]
    assert tracking["dispute"] == {"id": case_id, "status": "resolved_refund"}

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from tests.helpers import API, auth, dispatch_to_driver

pytestmark = pytest.mark.asyncio


def cash_headers(user_id: str) -> dict:
    return {**auth(user_id), "Idempotency-Key": uuid.uuid4().hex}


async def test_cash_collection_handover_and_remittance(async_client):
    order_id, trip_id = await dispatch_to_driver(async_client)
    collection_url = f"{API}/driver/trips/{trip_id}/cash"
    driver = auth("u_driver_1")
    buyer = auth("u_buyer_1")
    admin = auth("u_admin_1")
    order_url = f"{API}/buyer/orders/{order_id}/tracking"
    order = await async_client.get(order_url, headers=buyer)
    due = order.json()["data"]["cash"]["duePaise"]
    assert due > 0
    early = await async_client.post(collection_url, json={"amountPaise": due}, headers=cash_headers("u_driver_1"))
    assert early.status_code == 409
    arrived = await async_client.post(f"{API}/driver/update-trip", headers=driver, json={"tripId": trip_id, "status": "arrived_at_store"})
    assert arrived.status_code == 200, arrived.text
    skipped = await async_client.post(f"{API}/driver/update-trip", headers=driver, json={"tripId": trip_id, "status": "arrived_at_site"})
    assert skipped.status_code == 400, skipped.text
    before_packing = await async_client.post(f"{API}/driver/update-trip", headers=driver, json={"tripId": trip_id, "status": "loaded"})
    assert before_packing.status_code == 409, before_packing.text
    packed = await async_client.post(f"{API}/vendor/orders/{order_id}/pack", headers=auth("u_vendor_1"))
    assert packed.status_code == 200, packed.text
    for status in ("loaded", "in_transit", "arrived_at_site"):
        updated = await async_client.post(f"{API}/driver/update-trip", headers=driver, json={"tripId": trip_id, "status": status})
        assert updated.status_code == 200, updated.text

    wrong_driver = await async_client.post(collection_url, json={"amountPaise": due}, headers=cash_headers("u_driver_2"))
    assert wrong_driver.status_code == 404

    partial_amount = due // 2
    key = cash_headers("u_driver_1")
    replays = await asyncio.gather(*(async_client.post(collection_url, json={"amountPaise": partial_amount}, headers=key) for _ in range(2)))
    assert all(response.status_code == 200 for response in replays), [response.text for response in replays]
    assert replays[0].json()["data"] == replays[1].json()["data"]
    assert replays[0].json()["data"]["status"] == "partially_collected"
    conflict = await async_client.post(collection_url, json={"amountPaise": partial_amount + 1}, headers=key)
    assert conflict.status_code == 409

    otp_request = await async_client.post(f"{API}/driver/request-delivery-otp", headers=driver, json={"tripId": trip_id})
    assert otp_request.status_code == 200, otp_request.text
    tracking = await async_client.get(order_url, headers=buyer)
    otp = {"tripId": trip_id, "otp": tracking.json()["data"]["verificationOtp"]}
    assert (await async_client.post(f"{API}/driver/verify-delivery-otp", headers=driver, json=otp)).status_code == 409

    excessive = await async_client.post(collection_url, json={"amountPaise": due}, headers=cash_headers("u_driver_1"))
    assert excessive.status_code == 409
    remaining = await async_client.post(collection_url, json={"amountPaise": due - partial_amount}, headers=cash_headers("u_driver_1"))
    assert remaining.json()["data"]["status"] == "awaiting_remittance"
    completed = await async_client.post(f"{API}/driver/verify-delivery-otp", headers=driver, json=otp)
    assert completed.status_code == 200, completed.text
    settlement_url = f"{API}/admin/settlements/orders/{order_id}"
    before_deposit = (await async_client.get(settlement_url, headers=admin)).json()["data"]
    assert [entry["kind"] for entry in before_deposit["entries"]] == ["cash_collection", "cash_collection"]

    deposit_url = f"{API}/admin/payments/{order_id}/cash-remittance"
    deposit = {"amountPaise": due, "reference": "TEST-DEPOSIT-1"}
    assert (await async_client.post(deposit_url, json=deposit, headers=cash_headers("u_driver_1"))).status_code == 403
    deposit_key = cash_headers("u_admin_1")
    remitted = await async_client.post(deposit_url, json=deposit, headers=deposit_key)
    assert remitted.status_code == 200, remitted.text
    replay = await async_client.post(deposit_url, json=deposit, headers=deposit_key)
    assert replay.json()["data"] == remitted.json()["data"]
    assert remitted.json()["data"]["status"] == "reconciled"
    assert remitted.json()["data"]["heldByDriverPaise"] == 0
    settlement = (await async_client.get(settlement_url, headers=admin)).json()["data"]
    assert sum(entry["amountPaise"] for entry in settlement["entries"] if entry["kind"] == "cash_remittance") == due
    accrued = [entry for entry in settlement["entries"] if entry["kind"] == "accrual"]
    assert len(accrued) == 1 and accrued[0]["driverPaise"] == settlement["terms"]["driverFarePaise"]
    assert (await async_client.post(deposit_url, json=deposit, headers=cash_headers("u_admin_1"))).status_code == 409
    india_time = timezone(timedelta(hours=5, minutes=30))
    day = datetime.now(india_time).date().isoformat()
    daily_url = f"{API}/admin/payments/cash-reconciliation"
    assert (await async_client.get(daily_url, headers=driver, params={"day": day})).status_code == 403
    daily = await async_client.get(daily_url, headers=admin, params={"day": day})
    assert daily.status_code == 200, daily.text
    ledger = next(row for row in daily.json()["data"]["drivers"] if row["driverId"] == "u_driver_1")
    assert ledger["collectedPaise"] == due and ledger["remittedPaise"] == due
    assert ledger["openingPaise"] == ledger["closingPaise"] == 0

    payments = await async_client.get(f"{API}/admin/payments", params={"search": order_id}, headers=admin)
    assert payments.json()["data"]["payments"][0]["paymentStatus"] == "Cash reconciled"
    receipt = await async_client.get(f"{API}/buyer/orders/{order_id}/receipt", headers=buyer)
    assert "Cash collected" in receipt.text

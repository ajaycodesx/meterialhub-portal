import asyncio
from uuid import uuid4

import pytest
from sqlalchemy import select, update

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.delivery import DeliveryTrip, TripStatus
from app.models.order import Order, OrderStatus
from app.models.platform import PlatformSetting
from app.models.user import User, UserRole
from tests.helpers import API, auth
from tests.test_payment_reconciliation import SECRET, capture, online_order

pytestmark = pytest.mark.asyncio
ADMIN = auth("u_admin_1")
VENDOR = auth("u_vendor_1")
DRIVER = auth("u_driver_1")
SETTLEMENTS = f"{API}/admin/settlements"


async def test_online_settlement_freezes_terms_and_applies_refund_adjustments(async_client, monkeypatch):
    monkeypatch.setattr(settings, "RAZORPAY_WEBHOOK_SECRET", SECRET)
    order_id, gateway = await online_order(async_client)
    ledger_path = f"{SETTLEMENTS}/orders/{order_id}"
    terms = (await async_client.get(ledger_path, headers=ADMIN)).json()["data"]["terms"]
    payment_id, event_id = f"pay_{uuid4().hex}", uuid4().hex
    for _ in range(2):
        assert (await capture(async_client, gateway, payment_id=payment_id, event_id=event_id)).status_code == 200

    async with AsyncSessionLocal() as db:
        old_rate = await db.get(PlatformSetting, "platformCommissionPercent")
        previous_rate = old_rate.value if old_rate else None
        if old_rate:
            old_rate.value = 24
        else:
            db.add(PlatformSetting(key="platformCommissionPercent", value=24))
        await db.execute(update(Order).where(Order.id == order_id).values(status=OrderStatus.OUT_FOR_DELIVERY))
        trip = await db.scalar(select(DeliveryTrip).where(DeliveryTrip.order_id == order_id))
        trip.driver_id = "u_driver_1"
        trip.status = TripStatus.ARRIVED_AT_SITE
        trip_id = trip.id
        await db.commit()

    try:
        assert (await async_client.post(f"{API}/driver/request-delivery-otp", json={"tripId": trip_id}, headers=DRIVER)).status_code == 200
        tracking = await async_client.get(f"{API}/buyer/orders/{order_id}/tracking", headers=auth("u_buyer_1"))
        handover = await async_client.post(f"{API}/driver/verify-delivery-otp", headers=DRIVER, json={
            "tripId": trip_id, "otp": tracking.json()["data"]["verificationOtp"],
        })
        assert handover.status_code == 200, handover.text
        before = (await async_client.get(ledger_path, headers=ADMIN)).json()["data"]
        assert before["terms"] == terms
        assert [entry["kind"] for entry in before["entries"]] == ["capture"]
        assert (await async_client.get(ledger_path, headers=VENDOR)).status_code == 403

        credit = {"amountPaise": gateway["amount"] - 123, "feePaise": 123, "reference": f"BANK-{uuid4().hex}"}
        assert (await async_client.post(f"{ledger_path}/bank-credit", headers=ADMIN, json={**credit, "feePaise": 0})).status_code == 409
        for _ in range(2):
            result = await async_client.post(f"{ledger_path}/bank-credit", headers=ADMIN, json=credit)
            assert result.status_code == 200, result.text
        posted = (await async_client.get(ledger_path, headers=ADMIN)).json()["data"]
        assert len(posted["entries"]) == 4
        allocation = next(entry for entry in posted["entries"] if entry["kind"] == "accrual")
        assert allocation["driverPaise"] == terms["driverFarePaise"]
        assert allocation["vendorPaise"] + allocation["commissionPaise"] == terms["materialsPaise"]
        assert allocation["commissionPaise"] == (terms["materialsPaise"] * terms["commissionBps"] + 5000) // 10000

        amount = 1000
        result = await async_client.post(f"{API}/payment/refund", headers=ADMIN, json={"payment_id": payment_id, "amount": amount})
        assert result.status_code == 200, result.text
        entries = (await async_client.get(ledger_path, headers=ADMIN)).json()["data"]["entries"]
        adjustment = next(entry for entry in entries if entry["kind"] == "refund")
        assert adjustment["amountPaise"] == -amount
        assert adjustment["vendorPaise"] < 0 and adjustment["driverPaise"] == 0

        vendor = (await async_client.get(f"{API}/vendor/settlements", headers=VENDOR)).json()["data"]
        driver = (await async_client.get(f"{API}/driver/settlements", headers=DRIVER)).json()["data"]
        assert any(entry["orderId"] == order_id and entry["kind"] == "refund" for entry in vendor["entries"])
        assert any(entry["orderId"] == order_id and entry["amountPaise"] == terms["driverFarePaise"] for entry in driver["entries"])
        assert vendor["paymentHold"] and driver["paymentHold"]
        assert (await async_client.get(f"{API}/driver/settlements", headers=VENDOR)).status_code == 403
        debit_url = f"{ledger_path}/refunds/{adjustment['refundId']}/bank-debit"
        debit = {"amountPaise": amount, "reference": f"UTR-{uuid4().hex.upper()}"}
        assert (await async_client.post(debit_url, headers=VENDOR, json=debit)).status_code == 403
        assert (await async_client.post(debit_url, headers=ADMIN, json={**debit, "amountPaise": amount + 1})).status_code == 409
        posted_debits = await asyncio.gather(*(
            async_client.post(debit_url, headers=ADMIN, json=debit) for _ in range(2)
        ))
        assert all(response.status_code == 200 for response in posted_debits), [res.text for res in posted_debits]
        assert posted_debits[0].json() == posted_debits[1].json()
        reconciled = (await async_client.get(ledger_path, headers=ADMIN)).json()["data"]
        assert reconciled["unmatchedRefundPaise"] == 0
        assert reconciled["refunds"][0]["bankDebitedPaise"] == amount
        assert sum(entry["amountPaise"] for entry in reconciled["entries"] if entry["kind"] == "refund_bank_debit") == -amount
        assert len([entry for entry in reconciled["entries"] if entry["kind"] == "refund"]) == 1
        # Matching the debit proves where the cash moved. The previously recorded refund is still the sole revenue adjustment.
        matched_vendor = (await async_client.get(f"{API}/vendor/settlements", headers=VENDOR)).json()["data"]
        assert matched_vendor["earnedPaise"] == vendor["earnedPaise"]
        assert not matched_vendor["paymentHold"]

        remaining = await async_client.post(f"{API}/payment/refund", headers=ADMIN, json={"payment_id": payment_id})
        assert remaining.status_code == 200, remaining.text
        vendor = (await async_client.get(f"{API}/vendor/settlements", headers=VENDOR)).json()["data"]
        driver = (await async_client.get(f"{API}/driver/settlements", headers=DRIVER)).json()["data"]
        assert vendor["paymentHold"] and driver["paymentHold"]
    finally:
        async with AsyncSessionLocal() as db:
            rate = await db.get(PlatformSetting, "platformCommissionPercent")
            if previous_rate is None:
                await db.delete(rate)
            else:
                rate.value = previous_rate
            await db.commit()


async def test_payout_approval_idempotency_and_reversal(async_client):
    order_id, gateway = await online_order(async_client)
    from app.models.merchant import HardwareMerchant
    from app.models.settlement import SettlementTerms
    from app.services.settlement_ledger import accrue_payables, record_online_capture, reconcile_bank_receipt

    approver_id = uuid4().hex
    merchant_id = f"test-{uuid4().hex}"
    payment_id = f"pay_{uuid4().hex}"
    async with AsyncSessionLocal() as db:
        db.add(User(id=approver_id, email=f"{approver_id}@example.test", phone=f"+91{int(approver_id[:8], 16):010d}",
                    name="Second Finance Admin", hashed_password="unused", role=UserRole.ADMIN))
        db.add(HardwareMerchant(
            id=merchant_id, name="Settlement test depot", owner_name="Test Vendor", phone="+910000000000",
            address="Test Depot", pincode="682030", verified=True,
        ))
        await db.flush()
        order = await db.get(Order, order_id)
        order.status, order.payment_id = OrderStatus.DELIVERED, payment_id
        order.merchant_id = merchant_id
        (await db.get(SettlementTerms, order_id)).merchant_id = merchant_id
        trip = await db.scalar(select(DeliveryTrip).where(DeliveryTrip.order_id == order_id))
        trip.driver_id, trip.status = "u_driver_1", TripStatus.UNLOADED_COMPLETED
        await db.flush()
        await record_online_capture(db, order, payment_id, gateway["amount"])
        await reconcile_bank_receipt(db, order_id, "u_admin_1", gateway["amount"], 0, 0, f"BANK-{uuid4().hex}")
        await accrue_payables(db, order)
        await db.commit()

    path = f"{SETTLEMENTS}/payees/vendor/{merchant_id}"
    approver = auth(approver_id)
    assert (await async_client.get(path, headers=VENDOR)).status_code == 403
    statement = (await async_client.get(path, headers=ADMIN)).json()["data"]
    balance = statement["balancePaise"]
    assert balance > 1
    body = {"amountPaise": balance}
    key = {**ADMIN, "Idempotency-Key": uuid4().hex}
    verified = await async_client.put(f"{path}/verification", headers=ADMIN, json={"accountLastFour": "4321", "reference": "BANK-CHECK-01"})
    assert verified.status_code == 200, verified.text
    results = await asyncio.gather(*(async_client.post(f"{path}/payouts", headers=key, json=body) for _ in range(2)))
    assert all(result.status_code == 200 for result in results), [result.text for result in results]
    payout_id = results[0].json()["data"]["id"]
    assert payout_id == results[1].json()["data"]["id"]
    assert (await async_client.post(f"{path}/payouts", headers={**ADMIN, "Idempotency-Key": uuid4().hex}, json=body)).status_code == 409
    status_path = f"{SETTLEMENTS}/payouts/{payout_id}/status"
    assert (await async_client.post(status_path, headers=ADMIN, json={"state": "approved"})).status_code == 403
    assert (await async_client.post(status_path, headers=approver, json={"state": "approved"})).status_code == 200
    assert (await async_client.post(status_path, headers=ADMIN, json={"state": "paid"})).status_code == 422
    paid = await async_client.post(status_path, headers=ADMIN, json={"state": "paid", "evidence": "PAYOUT-UTR-123"})
    assert paid.status_code == 200, paid.text
    summary = (await async_client.get(path, headers=ADMIN)).json()["data"]
    assert summary["paidPaise"] == balance and summary["reservedPaise"] == 0 and summary["balancePaise"] == 0
    reversed_payout = await async_client.post(status_path, headers=ADMIN, json={"state": "reversed", "evidence": "PAYOUT-REVERSED-123"})
    assert reversed_payout.status_code == 200, reversed_payout.text
    summary = (await async_client.get(path, headers=ADMIN)).json()["data"]
    assert summary["paidPaise"] == 0 and summary["balancePaise"] == balance


async def test_credit_offset_and_separate_debits_share_one_refund_balance(async_client, monkeypatch):
    monkeypatch.setattr(settings, "RAZORPAY_WEBHOOK_SECRET", SECRET)
    order_id, gateway = await online_order(async_client)
    payment_id = f"pay_{uuid4().hex}"
    captured = await capture(async_client, gateway, payment_id=payment_id, event_id=uuid4().hex)
    assert captured.status_code == 200, captured.text
    response = await async_client.post(f"{API}/payment/refund", headers=ADMIN, json={"payment_id": payment_id, "amount": 600})
    assert response.status_code == 200, response.text
    ledger_url = f"{SETTLEMENTS}/orders/{order_id}"
    refund_id = (await async_client.get(ledger_url, headers=ADMIN)).json()["data"]["refunds"][0]["id"]
    debit_url = f"{ledger_url}/refunds/{refund_id}/bank-debit"
    credit = {"amountPaise": gateway["amount"] - 200, "feePaise": 0, "deductedRefundsPaise": 200, "reference": "ORIGINAL-CREDIT"}
    assert (await async_client.post(f"{ledger_url}/bank-credit", headers=ADMIN, json=credit)).status_code == 200
    first = {"amountPaise": 150, "reference": f"DEBIT-{uuid4().hex}"}
    assert (await async_client.post(debit_url, headers=ADMIN, json=first)).status_code == 200
    assert (await async_client.post(debit_url, headers=ADMIN, json={**first, "amountPaise": 140})).status_code == 409
    second = {"amountPaise": 251, "reference": f"DEBIT-{uuid4().hex}"}
    assert (await async_client.post(debit_url, headers=ADMIN, json=second)).status_code == 409
    assert (await async_client.post(debit_url, headers=ADMIN, json={**second, "amountPaise": 250})).status_code == 200
    ledger = (await async_client.get(ledger_url, headers=ADMIN)).json()["data"]
    assert ledger["unmatchedRefundPaise"] == 0
    assert ledger["creditOffsetPaise"] == 200
    assert ledger["refunds"][0]["bankDebitedPaise"] == 400

    another_order, another_gateway = await online_order(async_client)
    another_payment = f"pay_{uuid4().hex}"
    assert (await capture(async_client, another_gateway, payment_id=another_payment, event_id=uuid4().hex)).status_code == 200
    assert (await async_client.post(f"{API}/payment/refund", headers=ADMIN, json={"payment_id": another_payment, "amount": 600})).status_code == 200
    another_ledger = f"{SETTLEMENTS}/orders/{another_order}"
    another_refund = (await async_client.get(another_ledger, headers=ADMIN)).json()["data"]["refunds"][0]["id"]
    assert (await async_client.post(f"{another_ledger}/refunds/{refund_id}/bank-debit", headers=ADMIN, json=first)).status_code == 404
    assert (await async_client.post(f"{another_ledger}/refunds/{another_refund}/bank-debit", headers=ADMIN, json=first)).status_code == 409
    debit = {"amountPaise": 450, "reference": f"DEBIT-{uuid4().hex}"}
    assert (await async_client.post(f"{another_ledger}/refunds/{another_refund}/bank-debit", headers=ADMIN, json=debit)).status_code == 200
    late_credit = {**credit, "amountPaise": another_gateway["amount"] - 200}
    assert (await async_client.post(f"{another_ledger}/bank-credit", headers=ADMIN, json=late_credit)).status_code == 409

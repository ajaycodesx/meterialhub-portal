import asyncio
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.order import Order, OrderStatus
from app.models.order_tax_snapshot import OrderTaxSnapshot
from app.models.payment import PaymentRefund
from app.models.test_credit_allocation import TestCreditAllocation as CreditAllocation
from app.services.test_credit_allocation import _portion
from tests.helpers import API, auth

pytestmark = pytest.mark.asyncio


async def test_test_refunds_allocate_once_and_do_not_overcredit(async_client, monkeypatch):
    suffix = uuid.uuid4().hex[:8]
    order_id = f'test-credit-{suffix}'
    refunds = [str(uuid.uuid4()) for _ in range(5)]
    line = {'productId': 'test-product', 'quantity': 2, 'hsn': '252329', 'unitCode': 'BAG', 'rateBps': 1800,
            'taxablePaise': 16000, 'cgstPaise': 1440, 'sgstPaise': 1440, 'utgstPaise': 0,
            'igstPaise': 0, 'taxPaise': 2880, 'totalPaise': 18880}
    freight = {'taxablePaise': 10000, 'cgstPaise': 600, 'sgstPaise': 600, 'utgstPaise': 0,
               'igstPaise': 0, 'taxPaise': 1200, 'totalPaise': 11200}
    async with AsyncSessionLocal() as db:
        db.add(Order(id=order_id, user_id='u_buyer_1', merchant_id='m1', items_total=160, delivery_fee=100,
                     gst_amount=40.8, grand_total=300.8, delivery_address='Site', pincode='682030',
                     status=OrderStatus.DELIVERED, payment_mode='Online Payment (Razorpay)'))
        await db.flush()
        db.add(OrderTaxSnapshot(order_id=order_id, payload={'kind': 'development_scenario_not_invoice',
            'items': [{'productId': 'test-product', 'title': 'Test <script>alert(1)</script> product'}],
            'developmentTax': {'lines': [line], 'freight': freight}}))
        for index, amount in enumerate((9440, 9440, 11200, 100, 9440)):
            db.add(PaymentRefund(id=refunds[index], order_id=order_id, request_key=f'test-{index}',
                                 payment_id=f'pay-{suffix}', amount=amount,
                                 status='pending' if index == 4 else 'processed', created_at=datetime.now(timezone.utc)))
        await db.commit()
    admin = auth('u_admin_1')
    base = f'{API}/admin/test-credit-allocations'
    request = {'refundId': refunds[0], 'items': [{'productId': 'test-product', 'quantity': 1}]}
    assert (await async_client.post(base, json=request, headers=auth('u_buyer_1'))).status_code == 403
    assert (await async_client.get(f'{base}/{refunds[4]}', headers=admin)).status_code == 409
    first, duplicate = await asyncio.gather(*(async_client.post(base, json=request, headers=admin) for _ in range(2)))
    assert first.status_code == duplicate.status_code == 200, (first.text, duplicate.text)
    assert first.json()['data'] == duplicate.json()['data']
    assert first.json()['data']['kind'] == 'test_only_not_credit_note'
    assert first.json()['data']['totals']['totalPaise'] == 9440
    preview_path = f'{base}/{refunds[0]}/preview'
    preview = await async_client.get(preview_path, headers=admin)
    assert preview.status_code == 200 and 'NOT A CREDIT NOTE' in preview.text
    assert '<script>alert(1)</script>' not in preview.text and '&lt;script&gt;' in preview.text
    assert preview.headers['cache-control'] == 'private, no-store'
    assert (await async_client.get(preview_path, headers=auth('u_buyer_1'))).status_code == 403
    different = await async_client.post(base, json={**request, 'items': [{'productId': 'test-product', 'quantity': 2}]}, headers=admin)
    assert different.status_code == 409
    second = await async_client.post(base, json={**request, 'refundId': refunds[1]}, headers=admin)
    assert second.status_code == 200, second.text
    excess = await async_client.post(base, json={**request, 'refundId': refunds[3]}, headers=admin)
    assert excess.status_code == 409
    incorrect = await async_client.post(base, json={'refundId': refunds[3], 'freightTaxablePaise': 100}, headers=admin)
    assert incorrect.status_code == 409 and 'equal the processed refund' in incorrect.text
    freight_result = await async_client.post(base, json={'refundId': refunds[2], 'freightTaxablePaise': 10000}, headers=admin)
    assert freight_result.status_code == 200, freight_result.text
    assert freight_result.json()['data']['totals']['totalPaise'] == 11200
    status = (await async_client.get(f'{base}/{refunds[0]}', headers=admin)).json()['data']
    assert status['items'][0]['availableQuantity'] == 0 and status['freightTaxableAvailablePaise'] == 0
    async with AsyncSessionLocal() as db:
        assert await db.scalar(select(func.count()).select_from(CreditAllocation).where(CreditAllocation.order_id == order_id)) == 3
    monkeypatch.setattr(settings, 'ENVIRONMENT', 'staging')
    assert (await async_client.get(f'{base}/{refunds[0]}', headers=admin)).status_code == 404
    assert (await async_client.get(preview_path, headers=admin)).status_code == 404
    assert (await async_client.post(base, json=request, headers=admin)).status_code == 404


async def test_incremental_rounding_preserves_original_components():
    original = {'taxablePaise': 101, 'cgstPaise': 5, 'sgstPaise': 4, 'utgstPaise': 0, 'igstPaise': 0}
    portions = [_portion(original, before, 1, 3) for before in range(3)]
    for component, value in original.items():
        assert sum(part[component] for part in portions) == value
    assert sum(part['totalPaise'] for part in portions) == 110

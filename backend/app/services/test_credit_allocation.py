"""Development-only allocation of processed refunds against frozen test tax lines."""
from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.audit_log import AuditAction
from app.models.order import Order
from app.models.order_tax_snapshot import OrderTaxSnapshot
from app.models.payment import PaymentRefund
from app.models.test_credit_allocation import TestCreditAllocation
from app.schemas.test_credit import TestCreditAllocationRequest
from app.services.audit_service import audit_service
from app.services.tax_preview import _half_up

COMPONENTS = ('taxablePaise', 'cgstPaise', 'sgstPaise', 'utgstPaise', 'igstPaise')


def require_test_mode():
    if settings.ENVIRONMENT.lower() not in ('development', 'test'):
        raise HTTPException(status_code=404, detail='Test credit allocation is unavailable')


async def _context(db: AsyncSession, refund_id: str, *, lock: bool = False):
    require_test_mode()
    refund = await db.get(PaymentRefund, refund_id)
    if not refund:
        raise HTTPException(status_code=404, detail='Refund not found')
    if lock:
        await db.execute(update(Order).where(Order.id == refund.order_id).values(id=Order.id))
        await db.refresh(refund)
    if refund.status != 'processed':
        raise HTTPException(status_code=409, detail='Only a processed refund can be allocated')
    snapshot = await db.get(OrderTaxSnapshot, refund.order_id)
    if not snapshot or snapshot.payload.get('kind') != 'development_scenario_not_invoice':
        raise HTTPException(status_code=409, detail='This refund has no development tax scenario')
    previous = list(await db.scalars(select(TestCreditAllocation).where(TestCreditAllocation.order_id == refund.order_id)))
    return refund, snapshot.payload, previous


def _usage(previous):
    quantities = {}
    freight = 0
    for note in previous:
        for item in note.payload['request']['items']:
            quantities[item['productId']] = quantities.get(item['productId'], 0) + item['quantity']
        freight += note.payload['request']['freightTaxablePaise']
    return quantities, freight


def _portion(original: dict, before: int, increment: int, denominator: int) -> dict:
    result = {key: _half_up(original[key] * (before + increment), denominator)
              - _half_up(original[key] * before, denominator) for key in COMPONENTS}
    result['taxPaise'] = sum(result[key] for key in COMPONENTS[1:])
    result['totalPaise'] = result['taxablePaise'] + result['taxPaise']
    return result


async def eligible_test_credit(db: AsyncSession, refund_id: str) -> dict:
    refund, snapshot, previous = await _context(db, refund_id)
    existing = next((entry for entry in previous if entry.refund_id == refund_id), None)
    used, freight_used = _usage(previous)
    titles = {item['productId']: item['title'] for item in snapshot['items']}
    lines = snapshot['developmentTax']['lines']
    freight = snapshot['developmentTax']['freight']
    return {'refundId': refund.id, 'orderId': refund.order_id, 'refundPaise': refund.amount,
            'existing': existing.payload if existing else None,
            'items': [{'productId': line['productId'], 'title': titles.get(line['productId'], ''),
                       'orderedQuantity': line['quantity'], 'availableQuantity': line['quantity'] - used.get(line['productId'], 0)}
                      for line in lines],
            'freightTaxableAvailablePaise': freight['taxablePaise'] - freight_used,
            'kind': 'test_only_not_credit_note'}


async def save_test_credit(db: AsyncSession, req: TestCreditAllocationRequest, actor_id: str) -> dict:
    refund, snapshot, previous = await _context(db, req.refundId, lock=True)
    canonical = {'items': sorted((item.model_dump() for item in req.items), key=lambda item: item['productId']),
                 'freightTaxablePaise': req.freightTaxablePaise}
    existing = next((entry for entry in previous if entry.refund_id == refund.id), None)
    if existing:
        if existing.payload['request'] != canonical:
            raise HTTPException(status_code=409, detail='This refund already has a different test allocation')
        return existing.payload
    used, freight_used = _usage(previous)
    original = {line['productId']: line for line in snapshot['developmentTax']['lines']}
    titles = {line['productId']: line['title'] for line in snapshot['items']}
    allocations = []
    for item in canonical['items']:
        line = original.get(item['productId'])
        before = used.get(item['productId'], 0)
        if not line or before + item['quantity'] > line['quantity']:
            raise HTTPException(status_code=409, detail='A material quantity exceeds the original test order')
        allocated = _portion(line, before, item['quantity'], line['quantity'])
        allocations.append({'productId': item['productId'], 'title': titles.get(item['productId'], ''),
                            'quantity': item['quantity'], 'hsn': line['hsn'], 'unitCode': line['unitCode'],
                            'rateBps': line['rateBps'], **allocated})
    freight = snapshot['developmentTax']['freight']
    if freight_used + canonical['freightTaxablePaise'] > freight['taxablePaise']:
        raise HTTPException(status_code=409, detail='Freight allocation exceeds the original test order')
    freight_allocation = (_portion(freight, freight_used, canonical['freightTaxablePaise'], freight['taxablePaise'])
                          if canonical['freightTaxablePaise'] else {**{key: 0 for key in COMPONENTS}, 'taxPaise': 0, 'totalPaise': 0})
    totals = {key: sum(line[key] for line in [*allocations, freight_allocation])
              for key in (*COMPONENTS, 'taxPaise', 'totalPaise')}
    if totals['totalPaise'] != refund.amount:
        raise HTTPException(status_code=409, detail='The allocated test amount must equal the processed refund')
    payload = {'kind': 'test_only_not_credit_note', 'refundId': refund.id, 'orderId': refund.order_id,
               'request': canonical, 'items': allocations, 'freight': freight_allocation, 'totals': totals,
               'notice': 'Development allocation only. This is not an issued credit note.'}
    db.add(TestCreditAllocation(refund_id=refund.id, order_id=refund.order_id, payload=payload, actor_id=actor_id))
    await audit_service.log_action(db, AuditAction.ADMIN_ACTION, actor_id, actor_role='admin',
                                   target_type='test_credit_allocation', target_id=refund.id,
                                   changes={'testTotalPaise': totals['totalPaise']}, commit=False)
    await db.commit()
    return payload

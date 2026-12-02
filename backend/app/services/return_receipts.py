"""Record physically received claimed goods, independently of refunds."""
import uuid

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.delivery import DeliveryTrip, TripStatus
from app.models.order import Order, OrderItem, OrderStatus
from app.models.platform import Dispute
from app.models.product import Product
from app.models.return_receipt import ReturnReceipt
from app.models.damaged_stock_action import DamagedStockAction
from app.services.inventory_integrity import ensure_available_stock_fits
from app.services import stock_history


async def record_return(db: AsyncSession, dispute_id: str, request, request_key: str, actor_id: str) -> dict:
    dispute = await db.get(Dispute, dispute_id)
    if not dispute:
        raise HTTPException(404, 'Claim not found')
    # Lock the order first so receipts across different claims cannot exceed the order line.
    await db.execute(update(Order).where(Order.id == dispute.order_id).values(id=Order.id))
    await db.refresh(dispute)
    existing = await db.scalar(select(ReturnReceipt).where(ReturnReceipt.dispute_id == dispute_id,
                                                            ReturnReceipt.request_key == request_key))
    if existing:
        if (existing.order_item_id, existing.quantity, existing.disposition, existing.note) != (
                request.orderItemId, request.quantity, request.disposition, request.note):
            raise HTTPException(409, 'This request key was already used for a different receipt')
        return {'id': existing.id, 'quantity': existing.quantity, 'disposition': existing.disposition}
    if dispute.status not in ('open', 'under_investigation', 'resolved_refund'):
        raise HTTPException(409, 'A return cannot be recorded for this claim')
    order = await db.get(Order, dispute.order_id)
    completed = await db.scalar(select(DeliveryTrip.id).where(DeliveryTrip.order_id == dispute.order_id,
                                                               DeliveryTrip.status == TripStatus.UNLOADED_COMPLETED))
    if not order or order.status not in (OrderStatus.DELIVERED, OrderStatus.REFUNDED) or not completed:
        raise HTTPException(409, 'The original delivery must be completed before recording a return')
    item = await db.get(OrderItem, request.orderItemId)
    if not item or item.order_id != order.id:
        raise HTTPException(404, 'Order item not found')
    claims = dispute.claimed_items if isinstance(dispute.claimed_items, list) else []
    matched = [claim for claim in claims if isinstance(claim, dict) and claim.get('orderItemId') == item.id]
    if len(matched) != 1 or type(matched[0].get('quantity')) is not int or matched[0]['quantity'] < 1:
        raise HTTPException(409, 'This item does not have a valid claimed quantity')
    claimed_received = await db.scalar(select(func.coalesce(func.sum(ReturnReceipt.quantity), 0)).where(
        ReturnReceipt.dispute_id == dispute.id, ReturnReceipt.order_item_id == item.id))
    order_received = await db.scalar(select(func.coalesce(func.sum(ReturnReceipt.quantity), 0)).where(
        ReturnReceipt.order_item_id == item.id))
    if request.quantity > matched[0]['quantity'] - claimed_received or request.quantity > item.quantity - order_received:
        raise HTTPException(409, 'Received quantity exceeds the remaining claimed or ordered quantity')
    await db.execute(update(Product).where(Product.id == item.product_id).values(id=Product.id))
    product = await db.scalar(select(Product).where(Product.id == item.product_id).with_for_update())
    if not product or product.merchant_id != order.merchant_id or product.unit != item.unit:
        raise HTTPException(409, 'Material ownership or unit no longer matches the order; reconcile stock first')
    receipt = ReturnReceipt(id=str(uuid.uuid4()), dispute_id=dispute.id, order_id=order.id,
                            order_item_id=item.id, product_id=item.product_id, merchant_id=order.merchant_id,
                            quantity=request.quantity, unit=item.unit, disposition=request.disposition,
                            note=request.note, request_key=request_key, actor_id=actor_id)
    if request.disposition == 'restocked':
        if product.status == 'archived' or product.stock_qty is None:
            raise HTTPException(409, 'This material cannot be added to available stock; reconcile it first')
        before = product.stock_qty
        await ensure_available_stock_fits(db, product.id, before + request.quantity)
        product.stock_qty = before + request.quantity
        db.add(receipt)
        await db.flush()
        stock_history.record(db, product_id=product.id, merchant_id=product.merchant_id, unit=product.unit,
                             kind='returned', before=before, after=product.stock_qty, order_id=order.id,
                             reason=request.note, actor_id=actor_id, actor_role='admin', return_receipt_id=receipt.id)
    else:
        db.add(receipt)
    db.add(AuditLog(id=str(uuid.uuid4()), action='return_received', actor_id=actor_id, actor_role='admin',
                    target_type='return_receipt', target_id=receipt.id,
                    changes={'orderId': order.id, 'disputeId': dispute.id, 'orderItemId': item.id,
                             'quantity': request.quantity, 'disposition': request.disposition, 'note': request.note}))
    await db.commit()
    return {'id': receipt.id, 'quantity': receipt.quantity, 'disposition': receipt.disposition}


async def record_damage_action(db: AsyncSession, receipt_id: str, request, request_key: str, actor_id: str) -> dict:
    receipt = await db.get(ReturnReceipt, receipt_id)
    if not receipt:
        raise HTTPException(404, 'Return receipt not found')
    # All receipt and disposition operations lock the order before stock.
    await db.execute(update(Order).where(Order.id == receipt.order_id).values(id=Order.id))
    existing = await db.scalar(select(DamagedStockAction).where(DamagedStockAction.receipt_id == receipt_id,
                                                                 DamagedStockAction.request_key == request_key))
    if existing:
        if (existing.quantity, existing.action, existing.note) != (request.quantity, request.action, request.note):
            raise HTTPException(409, 'This request key was already used for a different action')
        return {'id': existing.id, 'quantity': existing.quantity, 'action': existing.action}
    if receipt.disposition != 'damaged':
        raise HTTPException(409, 'Only damaged returns can be handled here')
    handled = await db.scalar(select(func.coalesce(func.sum(DamagedStockAction.quantity), 0)).where(
        DamagedStockAction.receipt_id == receipt.id))
    if request.quantity > receipt.quantity - handled:
        raise HTTPException(409, 'Quantity exceeds the remaining damaged material')
    action = DamagedStockAction(id=str(uuid.uuid4()), receipt_id=receipt.id, quantity=request.quantity,
                                action=request.action, note=request.note, request_key=request_key, actor_id=actor_id)
    if request.action == 'restocked':
        await db.execute(update(Product).where(Product.id == receipt.product_id).values(id=Product.id))
        product = await db.scalar(select(Product).where(Product.id == receipt.product_id).with_for_update())
        if not product or product.merchant_id != receipt.merchant_id or product.unit != receipt.unit:
            raise HTTPException(409, 'Material ownership or unit no longer matches the receipt; reconcile stock first')
        if product.status == 'archived' or product.stock_qty is None:
            raise HTTPException(409, 'This material cannot be added to available stock; reconcile it first')
        before = product.stock_qty
        await ensure_available_stock_fits(db, product.id, before + request.quantity)
        product.stock_qty = before + request.quantity
        movement = stock_history.record(db, product_id=product.id, merchant_id=product.merchant_id, unit=product.unit,
                                        kind='damage_recovered', before=before, after=product.stock_qty,
                                        order_id=receipt.order_id, reason=request.note, actor_id=actor_id, actor_role='admin')
        await db.flush()
        action.stock_movement_id = movement.id
    db.add(action)
    db.add(AuditLog(id=str(uuid.uuid4()), action='damaged_stock_action', actor_id=actor_id, actor_role='admin',
                    target_type='damaged_stock_action', target_id=action.id,
                    changes={'receiptId': receipt.id, 'orderId': receipt.order_id, 'quantity': request.quantity,
                             'action': request.action, 'note': request.note}))
    await db.commit()
    return {'id': action.id, 'quantity': action.quantity, 'action': action.action}

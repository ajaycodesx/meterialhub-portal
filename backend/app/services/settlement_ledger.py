from decimal import Decimal, ROUND_HALF_UP

from fastapi import HTTPException
from sqlalchemy import case, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditAction
from app.models.cash import CashMovement
from app.models.delivery import DeliveryTrip
from app.models.order import Order, OrderStatus
from app.models.payment import PaymentException, PaymentRefund
from app.models.settlement import SettlementEntry, SettlementPayee, SettlementTerms
from app.services import platform_settings
from app.services.audit_service import audit_service
from app.services.money import paise
from app.services.order_maintenance import ONLINE_PAYMENT_MODE


def rounded(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


async def save_terms(db: AsyncSession, order: Order, trip: DeliveryTrip) -> None:
    rate = (await platform_settings.get_platform_settings(db))["platformCommissionPercent"]
    commission_bps = rounded(Decimal(str(rate)) * 100)
    if not 0 <= commission_bps <= 10_000:
        raise HTTPException(status_code=503, detail="The platform commission needs a valid configuration")
    db.add(SettlementTerms(
        order_id=order.id, merchant_id=order.merchant_id, gross_paise=paise(order.grand_total),
        materials_paise=paise(order.items_total), freight_paise=paise(order.delivery_fee),
        estimated_tax_paise=paise(order.gst_amount), driver_fare_paise=paise(trip.trip_fare),
        commission_bps=commission_bps,
    ))


async def lock_payee(db: AsyncSession, kind: str, party_id: str) -> None:
    await db.execute(update(SettlementPayee).where(
        SettlementPayee.kind == kind, SettlementPayee.party_id == party_id,
    ).values(party_id=SettlementPayee.party_id))


async def lock_order_payees(db: AsyncSession, order: Order) -> None:
    terms = await db.get(SettlementTerms, order.id)
    await lock_payee(db, "vendor", terms.merchant_id if terms else order.merchant_id)
    driver_id = await db.scalar(select(DeliveryTrip.driver_id).where(DeliveryTrip.order_id == order.id))
    if driver_id:
        await lock_payee(db, "driver", driver_id)


async def append_entry(
    db: AsyncSession, order_id: str, kind: str, key: str, amount: int = 0, *,
    reference: str | None = None, actor_id: str | None = None, driver_id: str | None = None,
    refund_id: str | None = None,
    vendor_paise: int = 0, driver_paise: int = 0, commission_paise: int = 0,
) -> SettlementEntry:
    entry = SettlementEntry(
        source_key=f"{kind}:{key}", order_id=order_id, kind=kind, amount_paise=amount,
        reference=reference, actor_id=actor_id, driver_id=driver_id, refund_id=refund_id,
        vendor_paise=vendor_paise, driver_paise=driver_paise, commission_paise=commission_paise,
    )
    db.add(entry)
    await db.flush()
    return entry


async def record_online_capture(db: AsyncSession, order: Order, payment_id: str, amount: int) -> None:
    await append_entry(db, order.id, "capture", order.id, amount, reference=payment_id)


async def record_cash(db: AsyncSession, order: Order, movement: CashMovement) -> None:
    await append_entry(
        db, order.id, f"cash_{movement.kind}", movement.id, movement.amount_paise,
        reference=movement.reference, actor_id=movement.actor_id, driver_id=movement.driver_id,
    )
    if movement.kind == "remittance":
        await accrue_payables(db, order)


def vendor_allocation(terms: SettlementTerms, refunded: int) -> tuple[int, int]:
    remaining = max(0, terms.gross_paise - refunded)
    materials = rounded(Decimal(terms.materials_paise) * remaining / terms.gross_paise)
    commission = rounded(Decimal(materials) * terms.commission_bps / 10_000)
    return materials - commission, commission


async def processed_refunds(db: AsyncSession, order_id: str) -> int:
    return await db.scalar(select(func.coalesce(func.sum(PaymentRefund.amount), 0)).where(
        PaymentRefund.order_id == order_id, PaymentRefund.status == "processed",
    ))


async def accrue_payables(db: AsyncSession, order: Order) -> None:
    if order.status != OrderStatus.DELIVERED:
        return
    terms = await db.get(SettlementTerms, order.id)
    if not terms or await db.get(SettlementEntry, f"accrual:{order.id}"):
        return
    trip = await db.scalar(select(DeliveryTrip).where(DeliveryTrip.order_id == order.id))
    if not trip or not trip.driver_id:
        return
    refunded = await processed_refunds(db, order.id)
    vendor, commission = vendor_allocation(terms, refunded)
    if order.payment_mode == ONLINE_PAYMENT_MODE:
        receipt = await db.get(SettlementEntry, f"bank_receipt:{order.id}")
        if not receipt:
            return
        offset = await db.get(SettlementEntry, f"bank_refund_offset:{order.id}")
        covered = receipt.amount_paise - refunded - (offset.amount_paise if offset else 0)
        if covered < vendor + terms.driver_fare_paise:
            return
    else:
        remitted = await db.scalar(select(func.coalesce(func.sum(SettlementEntry.amount_paise), 0)).where(
            SettlementEntry.order_id == order.id, SettlementEntry.kind == "cash_remittance",
        ))
        if remitted != terms.gross_paise:
            return
    await lock_payee(db, "vendor", terms.merchant_id)
    await lock_payee(db, "driver", trip.driver_id)
    await append_entry(
        db, order.id, "accrual", order.id, driver_id=trip.driver_id,
        vendor_paise=vendor, driver_paise=terms.driver_fare_paise, commission_paise=commission,
    )


async def record_processed_refund(db: AsyncSession, order: Order, refund: PaymentRefund) -> None:
    terms = await db.get(SettlementTerms, order.id)
    vendor_adjustment = commission_adjustment = 0
    if terms and await db.get(SettlementEntry, f"accrual:{order.id}"):
        await lock_payee(db, "vendor", terms.merchant_id)
        cumulative = await processed_refunds(db, order.id)
        vendor_before, commission_before = vendor_allocation(terms, cumulative - refund.amount)
        vendor_after, commission_after = vendor_allocation(terms, cumulative)
        vendor_adjustment = vendor_after - vendor_before
        commission_adjustment = commission_after - commission_before
    await append_entry(
        db, order.id, "refund", refund.id, -refund.amount, reference=refund.provider_id, refund_id=refund.id,
        vendor_paise=vendor_adjustment, commission_paise=commission_adjustment,
    )


async def reconcile_bank_receipt(
    db: AsyncSession, order_id: str, actor_id: str, bank_amount: int, gateway_fee: int, deducted_refunds: int, reference: str,
) -> SettlementEntry:
    await db.execute(update(Order).where(Order.id == order_id).values(id=Order.id))
    order = await db.get(Order, order_id, populate_existing=True)
    if not order or not order.payment_id or order.payment_mode != ONLINE_PAYMENT_MODE:
        raise HTTPException(status_code=404, detail="Captured online order not found")
    capture = await db.get(SettlementEntry, f"capture:{order_id}")
    if not capture or bank_amount + gateway_fee + deducted_refunds != capture.amount_paise:
        raise HTTPException(status_code=409, detail="Bank credit, gateway fees, and deducted refunds must reconcile to the captured amount")
    recorded_debits = await db.scalar(select(func.coalesce(func.sum(-SettlementEntry.amount_paise), 0)).where(
        SettlementEntry.order_id == order_id, SettlementEntry.kind == "refund_bank_debit",
    ))
    if deducted_refunds + recorded_debits > await processed_refunds(db, order_id):
        raise HTTPException(status_code=409, detail="Refunds in the credit and separate bank debits exceed processed refunds")
    receipt = await db.get(SettlementEntry, f"bank_receipt:{order_id}")
    if receipt:
        fee = await db.get(SettlementEntry, f"gateway_fee:{order_id}")
        deduction = await db.get(SettlementEntry, f"bank_refund_offset:{order_id}")
        if (
            receipt.amount_paise != bank_amount or receipt.reference != reference
            or (-fee.amount_paise if fee else 0) != gateway_fee
            or (-deduction.amount_paise if deduction else 0) != deducted_refunds
        ):
            raise HTTPException(status_code=409, detail="A different bank credit is already reconciled for this order")
        return receipt
    receipt = await append_entry(db, order_id, "bank_receipt", order_id, bank_amount, reference=reference, actor_id=actor_id)
    if gateway_fee:
        await append_entry(db, order_id, "gateway_fee", order_id, -gateway_fee, reference=reference, actor_id=actor_id)
    if deducted_refunds:
        await append_entry(db, order_id, "bank_refund_offset", order_id, -deducted_refunds, reference=reference, actor_id=actor_id)
    await audit_service.log_action(
        db, AuditAction.ADMIN_ACTION, actor_id, actor_role="admin", target_type="order", target_id=order_id,
        changes={"bankCreditPaise": bank_amount, "gatewayFeePaise": gateway_fee,
                 "deductedRefundsPaise": deducted_refunds, "reference": reference}, commit=False,
    )
    await accrue_payables(db, order)
    return receipt


async def reconcile_refund_bank_debit(
    db: AsyncSession, order_id: str, refund_id: str, actor_id: str, amount: int, reference: str,
) -> SettlementEntry:
    await db.execute(update(Order).where(Order.id == order_id).values(id=Order.id))
    order = await db.get(Order, order_id, populate_existing=True)
    refund = await db.get(PaymentRefund, refund_id)
    if not order or not refund or refund.order_id != order.id or order.payment_mode != ONLINE_PAYMENT_MODE:
        raise HTTPException(status_code=404, detail="Online refund not found on this order")
    if refund.status != "processed" or refund.payment_id != order.payment_id:
        raise HTTPException(status_code=409, detail="Only processed refunds matching the captured payment can be reconciled")

    existing = await db.scalar(select(SettlementEntry).where(
        SettlementEntry.kind == "refund_bank_debit", SettlementEntry.reference == reference,
    ))
    if existing:
        if (existing.refund_id, existing.order_id, existing.amount_paise) == (refund_id, order_id, -amount):
            return existing
        raise HTTPException(status_code=409, detail="This bank debit reference has already been matched")

    offset = await db.get(SettlementEntry, f"bank_refund_offset:{order_id}")
    debited_total, refund_debited = (await db.execute(select(
        func.coalesce(func.sum(-SettlementEntry.amount_paise), 0),
        func.coalesce(func.sum(-SettlementEntry.amount_paise).filter(SettlementEntry.refund_id == refund_id), 0),
    ).where(SettlementEntry.order_id == order_id, SettlementEntry.kind == "refund_bank_debit"))).one()
    unallocated = await processed_refunds(db, order_id) - debited_total + (offset.amount_paise if offset else 0)
    remaining = min(refund.amount - refund_debited, unallocated)
    if amount > remaining:
        raise HTTPException(status_code=409, detail=f"At most {max(0, remaining)} paise of this refund can be matched to a separate debit")
    await lock_order_payees(db, order)
    try:
        # The reference is unique across orders, including when two admins match it concurrently.
        async with db.begin_nested():
            entry = await append_entry(
                db, order_id, "refund_bank_debit", reference, -amount,
                reference=reference, actor_id=actor_id, refund_id=refund_id,
            )
    except IntegrityError:
        raise HTTPException(status_code=409, detail="This bank debit reference has already been matched") from None
    await audit_service.log_action(
        db, AuditAction.ADMIN_ACTION, actor_id, actor_role="admin", target_type="order", target_id=order_id,
        changes={"refundId": refund_id, "bankDebitPaise": amount, "bankReference": reference}, commit=False,
    )
    return entry


def payment_hold(order_id):
    return (
        select(PaymentRefund.id).where(
            PaymentRefund.order_id == order_id, PaymentRefund.status.in_(("submitting", "pending")),
        ).correlate_except(PaymentRefund).exists()
        | select(PaymentException.event_id).join(Order, Order.payment_id == PaymentException.payment_id).where(
            Order.id == order_id, PaymentException.resolved_at.is_(None),
        ).correlate_except(PaymentException, Order).exists()
    )


def funding_shortfall(order_id):
    def total(kind: str, column):
        return select(func.coalesce(func.sum(column), 0)).where(
            SettlementEntry.order_id == order_id, SettlementEntry.kind == kind,
        ).correlate_except(SettlementEntry).scalar_subquery()

    credit = total("bank_receipt", SettlementEntry.amount_paise)
    coverage = credit + total("refund", SettlementEntry.amount_paise) - total("bank_refund_offset", SettlementEntry.amount_paise)
    vendor = total("accrual", SettlementEntry.vendor_paise) + total("refund", SettlementEntry.vendor_paise)
    driver = total("accrual", SettlementEntry.driver_paise)
    return (credit > 0) & (coverage < vendor + driver)


def unmatched_refund_debits(order_id):
    net_unmatched = select(func.coalesce(func.sum(
        case((SettlementEntry.kind == "refund", -SettlementEntry.amount_paise), else_=SettlementEntry.amount_paise)
    ), 0)).where(
        SettlementEntry.order_id == order_id,
        SettlementEntry.kind.in_(("refund", "bank_refund_offset", "refund_bank_debit")),
    ).correlate_except(SettlementEntry).scalar_subquery()
    return net_unmatched > 0

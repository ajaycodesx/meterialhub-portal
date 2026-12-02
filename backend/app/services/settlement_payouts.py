from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import case, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.audit_log import AuditAction
from app.models.merchant import HardwareMerchant
from app.models.settlement import SettlementEntry, SettlementPayee, SettlementPayout, SettlementTerms
from app.models.user import User, UserRole
from app.services.audit_service import audit_service
from app.services.settlement_ledger import funding_shortfall, lock_payee, payment_hold, unmatched_refund_debits

ACTIVE = ("requested", "approved")


def releases_enabled() -> bool:
    if settings.SETTLEMENT_RELEASE_ENABLED is not None:
        return settings.SETTLEMENT_RELEASE_ENABLED
    return settings.ENVIRONMENT.lower() in ("test", "development")


async def party_name(db: AsyncSession, kind: str, party_id: str) -> str:
    if kind == "vendor":
        party = await db.get(HardwareMerchant, party_id, populate_existing=True)
        if party and party.verified:
            return party.name
    else:
        party = await db.get(User, party_id, populate_existing=True)
        if party and party.role == UserRole.DRIVER and party.is_active and party.is_verified:
            return party.name
    raise HTTPException(status_code=404, detail="Verified settlement payee not found")


def payout_dict(payout: SettlementPayout) -> dict:
    return {
        "id": payout.id, "kind": payout.kind, "partyId": payout.party_id, "amountPaise": payout.amount_paise,
        "accountLastFour": payout.account_last_four, "state": payout.state, "bankReference": payout.paid_reference,
        "createdAt": payout.created_at, "updatedAt": payout.updated_at,
    }


def scoped_entries(kind: str, party_id: str):
    if kind == "vendor":
        return select(SettlementEntry).join(
            SettlementTerms, SettlementEntry.order_id == SettlementTerms.order_id,
        ).where(SettlementTerms.merchant_id == party_id, SettlementEntry.kind.in_(("accrual", "refund")))
    return select(SettlementEntry).where(SettlementEntry.driver_id == party_id, SettlementEntry.kind == "accrual")


async def balance(db: AsyncSession, kind: str, party_id: str) -> dict:
    scoped = scoped_entries(kind, party_id).subquery()
    amount = scoped.c.vendor_paise if kind == "vendor" else scoped.c.driver_paise
    earned = await db.scalar(select(func.coalesce(func.sum(amount), 0)))
    reserved, paid = (await db.execute(select(
        func.coalesce(func.sum(case((SettlementPayout.state.in_(ACTIVE), SettlementPayout.amount_paise), else_=0)), 0),
        func.coalesce(func.sum(case((SettlementPayout.state == "paid", SettlementPayout.amount_paise), else_=0)), 0),
    ).where(SettlementPayout.kind == kind, SettlementPayout.party_id == party_id))).one()
    held = bool(await db.scalar(select(scoped.c.order_id).where(
        scoped.c.kind == "accrual",
        payment_hold(scoped.c.order_id) | funding_shortfall(scoped.c.order_id) | unmatched_refund_debits(scoped.c.order_id),
    ).limit(1)))
    entries_total = await db.scalar(select(func.count()).select_from(scoped))
    if kind == "vendor":
        booked_commission = await db.scalar(select(func.coalesce(func.sum(scoped.c.commission_paise), 0)))
    else:
        booked_commission = 0
    return {
        "earnedPaise": int(earned), "reservedPaise": int(reserved), "paidPaise": int(paid),
        "balancePaise": int(earned - reserved - paid), "paymentHold": held,
        "totalCount": entries_total, "commissionPaise": int(booked_commission),
    }


async def statement(db: AsyncSession, kind: str, party_id: str, page: int) -> dict:
    name = await party_name(db, kind, party_id)
    payee = await db.get(SettlementPayee, (kind, party_id))
    balances = await balance(db, kind, party_id)
    query = scoped_entries(kind, party_id)
    rows = await db.scalars(query.order_by(
        SettlementEntry.created_at.desc(), SettlementEntry.source_key,
    ).offset((page - 1) * 20).limit(20))
    payouts = await db.scalars(select(SettlementPayout).where(
        SettlementPayout.kind == kind, SettlementPayout.party_id == party_id,
    ).order_by(SettlementPayout.created_at.desc()).limit(20))
    return {
        "name": name, "kind": kind, "partyId": party_id, **balances, "releaseEnabled": releases_enabled(),
        "accountLastFour": payee.account_last_four if payee else None, "verifiedAt": payee.verified_at if payee else None,
        "entries": [{
            "id": row.source_key, "orderId": row.order_id, "kind": row.kind,
            "amountPaise": row.vendor_paise if kind == "vendor" else row.driver_paise,
            "commissionPaise": row.commission_paise if kind == "vendor" else 0,
            "createdAt": row.created_at,
        } for row in rows], "payouts": [payout_dict(row) for row in payouts],
    }


async def verify_payee(
    db: AsyncSession, kind: str, party_id: str, last_four: str, reference: str, actor_id: str,
) -> SettlementPayee:
    target = HardwareMerchant if kind == "vendor" else User
    await db.execute(update(target).where(target.id == party_id).values(id=target.id))
    await party_name(db, kind, party_id)
    await lock_payee(db, kind, party_id)
    payee = await db.get(SettlementPayee, (kind, party_id), populate_existing=True)
    if payee and (payee.account_last_four, payee.verification_reference) == (last_four, reference):
        return payee
    pending = await db.scalar(select(SettlementPayout.id).where(
        SettlementPayout.kind == kind, SettlementPayout.party_id == party_id, SettlementPayout.state.in_(ACTIVE),
    ).limit(1))
    if pending:
        raise HTTPException(status_code=409, detail="Close active payouts before changing the verified account")
    if not payee:
        payee = SettlementPayee(kind=kind, party_id=party_id)
        db.add(payee)
    payee.account_last_four = last_four
    payee.verification_reference = reference
    payee.verified_by = actor_id
    payee.verified_at = datetime.now(timezone.utc)
    await audit_service.log_action(
        db, AuditAction.ADMIN_ACTION, actor_id, actor_role="admin", target_type="settlement_payee",
        target_id=party_id, changes={"kind": kind, "lastFour": last_four, "verificationReference": reference},
        commit=False,
    )
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="This account was verified by another request. Reload the payee.") from None
    return payee


async def request_payout(
    db: AsyncSession, kind: str, party_id: str, amount: int, key: str, actor_id: str,
) -> SettlementPayout:
    await party_name(db, kind, party_id)
    await lock_payee(db, kind, party_id)
    existing = await db.scalar(select(SettlementPayout).where(
        SettlementPayout.kind == kind, SettlementPayout.party_id == party_id, SettlementPayout.request_key == key,
    ))
    if existing:
        if existing.amount_paise != amount:
            raise HTTPException(status_code=409, detail="This payout key has already been used for another amount")
        return existing
    if not releases_enabled():
        raise HTTPException(status_code=409, detail="Payout release is disabled in this environment")
    payee = await db.get(SettlementPayee, (kind, party_id), populate_existing=True)
    if not payee:
        raise HTTPException(status_code=409, detail="Record bank account verification before requesting a payout")
    current = await balance(db, kind, party_id)
    if current["paymentHold"]:
        raise HTTPException(status_code=409, detail="Resolve the payee’s funding or payment hold before requesting a payout")
    if amount > current["balancePaise"]:
        raise HTTPException(status_code=409, detail="Payout exceeds the available balance")
    payout = SettlementPayout(
        id=uuid4().hex, kind=kind, party_id=party_id, request_key=key, amount_paise=amount,
        state="requested", requested_by=actor_id, account_last_four=payee.account_last_four,
        verification_reference=payee.verification_reference,
    )
    db.add(payout)
    await audit_payout(db, payout, actor_id, "requested", None)
    await db.commit()
    return payout


async def audit_payout(
    db: AsyncSession, payout: SettlementPayout, actor_id: str, action: str, evidence: str | None,
) -> None:
    await audit_service.log_action(
        db, AuditAction.ADMIN_ACTION, actor_id, actor_role="admin", target_type="settlement_payout", target_id=payout.id,
        changes={"state": action, "kind": payout.kind, "partyId": payout.party_id,
                 "amountPaise": payout.amount_paise, "evidence": evidence}, commit=False,
    )


async def update_payout(
    db: AsyncSession, payout_id: str, state: str, evidence: str | None, actor_id: str,
) -> SettlementPayout:
    payout = await db.get(SettlementPayout, payout_id)
    if not payout:
        raise HTTPException(status_code=404, detail="Payout not found")
    await lock_payee(db, payout.kind, payout.party_id)
    await db.refresh(payout)
    if payout.state == state:
        if state == "paid" and evidence != payout.paid_reference:
            raise HTTPException(status_code=409, detail="A different bank reference was already recorded")
        return payout
    transitions = {"requested": ("approved", "failed"), "approved": ("paid", "failed"), "paid": ("reversed",)}
    if state not in transitions.get(payout.state, ()):
        raise HTTPException(status_code=409, detail="This payout transition is unavailable")
    if state == "approved":
        if not releases_enabled():
            raise HTTPException(status_code=409, detail="Payout release is disabled in this environment")
        if payout.requested_by == actor_id:
            raise HTTPException(status_code=403, detail="A different administrator must approve this payout")
        await party_name(db, payout.kind, payout.party_id)
        current = await balance(db, payout.kind, payout.party_id)
        if current["balancePaise"] < 0 or current["paymentHold"]:
            raise HTTPException(status_code=409, detail="Resolve the payment hold or adjust the payout to the available balance")
        payout.approved_by = actor_id
    else:
        if not evidence:
            raise HTTPException(status_code=422, detail="Record the bank reference or verification evidence")
        if state == "paid":
            payout.paid_reference = evidence
    payout.state = state
    await audit_payout(db, payout, actor_id, state, evidence)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="This bank reference is already assigned to another payout") from None
    return payout

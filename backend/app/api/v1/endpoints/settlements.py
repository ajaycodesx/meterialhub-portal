from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.payment import PaymentRefund
from app.models.settlement import SettlementEntry, SettlementTerms
from app.models.user import User, UserRole
from app.schemas.common import ApiResponse
from app.services.settlement_ledger import reconcile_bank_receipt, reconcile_refund_bank_debit
from app.services.settlement_payouts import payout_dict, request_payout, statement, update_payout, verify_payee

router = APIRouter(prefix="/admin/settlements", tags=["Settlement Ledger"])
PartyKind = Literal["vendor", "driver"]
Reference = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=128)]
Amount = Annotated[int, Field(strict=True, gt=0, le=100_000_000_000_000)]


async def admin_only(user: User = Depends(get_current_user)) -> User:
    if user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Admin role required")
    return user


class BankCreditRequest(BaseModel):
    amountPaise: Amount
    feePaise: int = Field(strict=True, ge=0, le=100_000_000_000_000)
    deductedRefundsPaise: int = Field(0, strict=True, ge=0, le=100_000_000_000_000)
    reference: Reference


class RefundBankDebitRequest(BaseModel):
    amountPaise: Amount
    reference: Reference


class PayeeVerificationRequest(BaseModel):
    accountLastFour: str = Field(pattern=r"^[0-9]{4}$")
    reference: Reference


class PayoutRequest(BaseModel):
    amountPaise: Amount


class PayoutStatusRequest(BaseModel):
    state: Literal["approved", "paid", "failed", "reversed"]
    evidence: Reference | None = None


@router.get("/orders/{order_id}", response_model=ApiResponse[dict])
async def get_order_ledger(
    order_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(admin_only),
):
    terms = await db.get(SettlementTerms, order_id)
    entries = list(await db.scalars(select(SettlementEntry).where(
        SettlementEntry.order_id == order_id,
    ).order_by(SettlementEntry.created_at, SettlementEntry.source_key)))
    if not terms and not entries:
        raise HTTPException(status_code=404, detail="No settlement records for this order")
    refunds = list(await db.scalars(select(PaymentRefund).where(
        PaymentRefund.order_id == order_id, PaymentRefund.status == "processed",
    ).order_by(PaymentRefund.created_at, PaymentRefund.id)))
    offsets = sum(-entry.amount_paise for entry in entries if entry.kind == "bank_refund_offset")
    bank_debits = {}
    for entry in entries:
        if entry.kind == "refund_bank_debit":
            bank_debits[entry.refund_id] = bank_debits.get(entry.refund_id, 0) - entry.amount_paise
    return ApiResponse(data={
        "terms": {
            "vendorId": terms.merchant_id, "grossPaise": terms.gross_paise, "materialsPaise": terms.materials_paise,
            "freightPaise": terms.freight_paise, "estimatedTaxPaise": terms.estimated_tax_paise,
            "driverFarePaise": terms.driver_fare_paise, "commissionBps": terms.commission_bps,
        } if terms else None,
        "entries": [{
            "id": entry.source_key, "kind": entry.kind, "amountPaise": entry.amount_paise, "reference": entry.reference,
            "vendorPaise": entry.vendor_paise, "driverPaise": entry.driver_paise,
            "driverId": entry.driver_id, "commissionPaise": entry.commission_paise, "createdAt": entry.created_at,
            "refundId": entry.refund_id,
        } for entry in entries],
        "refunds": [{
            "id": refund.id, "providerId": refund.provider_id, "amountPaise": refund.amount,
            "bankDebitedPaise": bank_debits.get(refund.id, 0),
        } for refund in refunds],
        "creditOffsetPaise": offsets,
        "unmatchedRefundPaise": max(0, sum(refund.amount for refund in refunds) - offsets - sum(bank_debits.values())),
    })


@router.post("/orders/{order_id}/bank-credit", response_model=ApiResponse[dict])
async def record_order_bank_credit(
    order_id: str, req: BankCreditRequest, db: AsyncSession = Depends(get_db), user: User = Depends(admin_only),
):
    receipt = await reconcile_bank_receipt(db, order_id, user.id, req.amountPaise, req.feePaise, req.deductedRefundsPaise, req.reference)
    await db.commit()
    return ApiResponse(data={"id": receipt.source_key})


@router.post("/orders/{order_id}/refunds/{refund_id}/bank-debit", response_model=ApiResponse[dict])
async def record_refund_bank_debit(
    order_id: str, refund_id: str, req: RefundBankDebitRequest,
    db: AsyncSession = Depends(get_db), user: User = Depends(admin_only),
):
    entry = await reconcile_refund_bank_debit(db, order_id, refund_id, user.id, req.amountPaise, req.reference.upper())
    await db.commit()
    return ApiResponse(data={"id": entry.source_key})


@router.get("/payees/{kind}/{party_id}", response_model=ApiResponse[dict])
async def get_payee_statement(
    kind: PartyKind, party_id: str, page: int = Query(1, ge=1, le=10_000),
    db: AsyncSession = Depends(get_db), user: User = Depends(admin_only),
):
    return ApiResponse(data=await statement(db, kind, party_id, page))


@router.put("/payees/{kind}/{party_id}/verification", response_model=ApiResponse[dict])
async def record_account_verification(
    kind: PartyKind, party_id: str, req: PayeeVerificationRequest,
    db: AsyncSession = Depends(get_db), user: User = Depends(admin_only),
):
    payee = await verify_payee(db, kind, party_id, req.accountLastFour, req.reference, user.id)
    return ApiResponse(data={"accountLastFour": payee.account_last_four, "verifiedAt": payee.verified_at})


@router.post("/payees/{kind}/{party_id}/payouts", response_model=ApiResponse[dict])
async def create_payee_payout(
    kind: PartyKind, party_id: str, req: PayoutRequest,
    idempotency_key: str = Header(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$"),
    db: AsyncSession = Depends(get_db), user: User = Depends(admin_only),
):
    payout = await request_payout(db, kind, party_id, req.amountPaise, idempotency_key, user.id)
    return ApiResponse(data=payout_dict(payout))


@router.post("/payouts/{payout_id}/status", response_model=ApiResponse[dict])
async def change_payout_status(
    payout_id: str, req: PayoutStatusRequest,
    db: AsyncSession = Depends(get_db), user: User = Depends(admin_only),
):
    payout = await update_payout(db, payout_id, req.state, req.evidence, user.id)
    return ApiResponse(data=payout_dict(payout))

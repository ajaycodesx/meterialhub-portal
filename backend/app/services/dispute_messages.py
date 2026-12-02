"""Buyer-visible case messages; internal admin resolution notes stay separate."""
from datetime import timezone
from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.dispute_message import DisputeMessage
from app.models.order import Order
from app.models.platform import Dispute
from app.models.user import User, UserRole


async def accessible_case(db: AsyncSession, dispute_id: str, user: User) -> Dispute:
    case = await db.get(Dispute, dispute_id)
    if not case:
        raise HTTPException(404, 'Case not found')
    if user.role == UserRole.ADMIN:
        return case
    if user.role != UserRole.BUYER or case.raised_by != user.id:
        raise HTTPException(404, 'Case not found')
    owner = await db.scalar(select(Order.user_id).where(Order.id == case.order_id))
    if owner != user.id:
        raise HTTPException(404, 'Case not found')
    return case


def serialize(message: DisputeMessage) -> dict:
    stamp = message.created_at
    return {'id': message.id, 'sender': 'Support' if message.sender_role == 'admin' else 'Buyer',
            'body': message.body, 'createdAt': (stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)).isoformat()}


async def list_messages(db: AsyncSession, case: Dispute, offset: int, limit: int) -> dict:
    rows = (await db.scalars(select(DisputeMessage).where(DisputeMessage.dispute_id == case.id).order_by(
        DisputeMessage.created_at.desc(), DisputeMessage.id.desc()).offset(offset).limit(limit + 1))).all()
    return {'messages': [serialize(row) for row in rows[:limit]], 'hasMore': len(rows) > limit,
            'canReply': case.status in ('open', 'under_investigation')}


async def send_message(db: AsyncSession, case: Dispute, user: User, body: str, key: str) -> dict:
    # Serialize case closure and messages, including concurrent retries.
    await db.execute(update(Order).where(Order.id == case.order_id).values(id=Order.id))
    await db.refresh(case)
    old = await db.scalar(select(DisputeMessage).where(DisputeMessage.dispute_id == case.id,
        DisputeMessage.sender_id == user.id, DisputeMessage.request_key == key))
    if old:
        if old.body != body:
            raise HTTPException(409, 'This request key was already used for a different message')
        return serialize(old)
    if case.status not in ('open', 'under_investigation'):
        raise HTTPException(409, 'This case is closed; a new report can be raised if needed')
    message = DisputeMessage(dispute_id=case.id, sender_id=user.id,
        sender_role='admin' if user.role == UserRole.ADMIN else 'buyer', body=body, request_key=key)
    db.add(message)
    await db.commit()
    return serialize(message)

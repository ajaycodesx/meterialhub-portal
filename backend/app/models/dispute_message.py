import uuid
from datetime import datetime, timezone
from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from app.core.database import Base


class DisputeMessage(Base):
    __tablename__ = 'dispute_messages'
    __table_args__ = (
        UniqueConstraint('dispute_id', 'sender_id', 'request_key', name='uq_dispute_message_request'),
        CheckConstraint("sender_role IN ('buyer', 'admin')", name='ck_dispute_message_sender_role'),
        Index('ix_dispute_messages_case_time', 'dispute_id', 'created_at', 'id'),
    )
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    dispute_id = Column(String(50), ForeignKey('disputes.id'), nullable=False)
    sender_id = Column(String(50), ForeignKey('users.id'), nullable=False)
    sender_role = Column(String(20), nullable=False)
    body = Column(Text, nullable=False)
    request_key = Column(String(128), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

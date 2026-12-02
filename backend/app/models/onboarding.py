from sqlalchemy import Column, ForeignKey, LargeBinary, String

from app.core.database import Base


class OnboardingDocument(Base):
    __tablename__ = "onboarding_documents"

    id = Column(String(32), primary_key=True)
    user_id = Column(String(50), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    extension = Column(String(5), nullable=False)
    content = Column(LargeBinary, nullable=False)

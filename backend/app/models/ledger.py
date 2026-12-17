import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    String, Enum, DateTime, Integer, ForeignKey, func, Boolean, CheckConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class LedgerAccountType(str, enum.Enum):
    ASSET = "ASSET"
    LIABILITY = "LIABILITY"
    REVENUE = "REVENUE"
    EXPENSE = "EXPENSE"
    EQUITY = "EQUITY"


class LedgerDirection(str, enum.Enum):
    DEBIT = "DEBIT"
    CREDIT = "CREDIT"


class LedgerAccount(Base):
    """Chart of accounts for the staging simulated ledger."""
    __tablename__ = "ledger_accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    account_type: Mapped[LedgerAccountType] = mapped_column(Enum(LedgerAccountType))
    currency: Mapped[str] = mapped_column(String(3), default="NPR")
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LedgerJournal(Base):
    """Immutable journal header. Corrections are made via compensating journals."""
    __tablename__ = "ledger_journals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    journal_key: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    source_type: Mapped[str] = mapped_column(String(64), index=True)
    source_id: Mapped[str] = mapped_column(String(36), index=True)
    description: Mapped[str] = mapped_column(String(500))
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    simulation_label: Mapped[str] = mapped_column(String(160), default="SIMULATED — NO REAL MONEY MOVED")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LedgerPosting(Base):
    __tablename__ = "ledger_postings"
    __table_args__ = (
        CheckConstraint("amount_cents > 0", name="ck_ledger_posting_positive_amount"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    journal_id: Mapped[str] = mapped_column(String(36), ForeignKey("ledger_journals.id"), index=True)
    account_id: Mapped[str] = mapped_column(String(36), ForeignKey("ledger_accounts.id"), index=True)
    direction: Mapped[LedgerDirection] = mapped_column(Enum(LedgerDirection))
    amount_cents: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="NPR")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

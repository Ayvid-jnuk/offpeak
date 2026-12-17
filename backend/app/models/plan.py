import enum
import uuid
from datetime import datetime

from sqlalchemy import String, Enum, DateTime, Boolean, Integer, ForeignKey, func, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class MerchantPlanType(str, enum.Enum):
    PERFORMANCE = "PERFORMANCE"
    ANNUAL = "ANNUAL"


class MerchantPlanContract(Base):
    """Version-pinned merchant plan used for staging fee calculation.

    One active contract per restaurant is enforced in the service layer.
    All rows here are staged simulations; no commercial plan is approved.
    """
    __tablename__ = "merchant_plan_contracts"
    __table_args__ = (
        UniqueConstraint("restaurant_id", "contract_version", name="uq_merchant_plan_contract_version"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    restaurant_id: Mapped[str] = mapped_column(String(36), ForeignKey("restaurants.id"), index=True)

    plan_type: Mapped[MerchantPlanType] = mapped_column(Enum(MerchantPlanType))
    contract_version: Mapped[str] = mapped_column(String(64))
    commission_rate: Mapped[str] = mapped_column(String(16), default="0.15")
    annual_fee_cents: Mapped[int] = mapped_column(Integer, default=0)
    currency: Mapped[str] = mapped_column(String(3), default="NPR")

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

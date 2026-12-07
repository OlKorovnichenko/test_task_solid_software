from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import Numeric, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import TimestampedModel


class Payment(TimestampedModel):
    __tablename__ = "payments"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID]
    cart_id: Mapped[UUID]
    payment_method_id: Mapped[UUID]
    idempotency_key: Mapped[str]
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    currency: Mapped[str]
    status: Mapped[str] = mapped_column(default="pending")
    provider_reference: Mapped[str | None] = mapped_column(Text)
    failure_code: Mapped[str | None] = mapped_column(Text)

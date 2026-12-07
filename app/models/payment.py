from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, UpdatedAtMixin


class Payment(CreatedAtMixin, UpdatedAtMixin, Base):
    __tablename__ = "payments"
    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key", name="uq_payments_user_key"),
        CheckConstraint("amount > 0 AND amount < 10000000000", name="payments_amount_check"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="payments_currency_check"),
        CheckConstraint(
            "status IN ('pending', 'succeeded', 'failed')", name="payments_status_check"
        ),
        CheckConstraint("idempotency_key ~ '^[A-Za-z0-9_-]{1,128}$'", name="ck_payments_key"),
        CheckConstraint(
            """
            (status = 'pending' AND provider_reference IS NULL AND failure_code IS NULL) OR
            (status = 'succeeded' AND length(trim(provider_reference)) > 0
                AND provider_reference IS NOT NULL AND failure_code IS NULL) OR
            (status = 'failed' AND provider_reference IS NULL AND failure_code IS NOT NULL
                AND failure_code ~ '[^[:space:]]')
            """,
            name="ck_payments_outcome",
        ),
        Index(
            "uq_payments_cart_open_or_paid",
            "cart_id",
            unique=True,
            postgresql_where=text("status IN ('pending', 'succeeded')"),
        ),
        Index("idx_payments_cart", "cart_id"),
        Index("idx_payments_method", "payment_method_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    cart_id: Mapped[UUID] = mapped_column(ForeignKey("carts.id"))
    payment_method_id: Mapped[UUID] = mapped_column(ForeignKey("user_payment_methods.id"))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[str] = mapped_column(Text, server_default="pending")
    provider_reference: Mapped[str | None] = mapped_column(Text, unique=True)
    failure_code: Mapped[str | None] = mapped_column(Text)

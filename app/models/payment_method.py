from uuid import UUID

from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import TimestampedModel


class PaymentMethod(TimestampedModel):
    __tablename__ = "user_payment_methods"

    updated_at = None

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    provider_token: Mapped[str]
    is_default: Mapped[bool]

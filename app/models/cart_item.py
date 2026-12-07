from uuid import UUID

from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import TimestampedModel


class CartItem(TimestampedModel):
    __tablename__ = "cart_items"

    updated_at = None

    id: Mapped[UUID] = mapped_column(primary_key=True)
    cart_id: Mapped[UUID]

from uuid import UUID

from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import TimestampedModel


class Cart(TimestampedModel):
    __tablename__ = "carts"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    status: Mapped[str]

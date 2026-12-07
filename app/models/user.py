from uuid import UUID

from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import TimestampedModel


class User(TimestampedModel):
    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    email: Mapped[str]
    name: Mapped[str]

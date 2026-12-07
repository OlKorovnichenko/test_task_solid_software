from uuid import UUID

from sqlalchemy import select, update

from app.models import Cart, CartItem
from app.repositories.base import BaseCartRepository, SQLAlchemyRepository


class CartRepository(SQLAlchemyRepository, BaseCartRepository):
    def find_owned(self, cart_id: UUID, user_id: UUID) -> Cart | None:
        query = select(Cart).where(Cart.id == cart_id, Cart.user_id == user_id)
        return self._session.scalar(query)

    def has_items(self, cart_id: UUID) -> bool:
        query = select(CartItem.id).where(CartItem.cart_id == cart_id)
        return bool(self._session.scalar(select(query.exists())))

    def mark_checked_out(self, cart_id: UUID) -> None:
        self._session.execute(update(Cart).where(Cart.id == cart_id).values(status="checked_out"))

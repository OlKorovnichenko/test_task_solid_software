from uuid import UUID

from sqlalchemy import select, update

from app.models import Cart, CartItem
from app.repositories.base import BaseCartRepository, SQLAlchemyRepository


class CartRepository(SQLAlchemyRepository, BaseCartRepository):
    def find_owned(self, cart_id: UUID, user_id: UUID, *, lock: bool = False) -> Cart | None:
        query = select(Cart).where(Cart.id == cart_id, Cart.user_id == user_id)
        if lock:
            query = query.with_for_update().execution_options(populate_existing=True)
        return self._session.scalar(query)

    def has_items(self, cart_id: UUID, *, lock: bool = False) -> bool:
        query = select(CartItem.id).where(CartItem.cart_id == cart_id).limit(1)
        if lock:
            query = query.with_for_update(read=True)
        return self._session.scalar(query) is not None

    def mark_checked_out(self, cart_id: UUID) -> bool:
        query = (
            update(Cart)
            .where(Cart.id == cart_id, Cart.status == "active")
            .values(status="checked_out")
            .returning(Cart.id)
        )
        return self._session.scalar(query) is not None

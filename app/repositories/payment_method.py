from uuid import UUID

from sqlalchemy import select

from app.models import PaymentMethod
from app.repositories.base import BasePaymentMethodRepository, SQLAlchemyRepository


class PaymentMethodRepository(SQLAlchemyRepository, BasePaymentMethodRepository):
    def find_default_ids(self, user_id: UUID) -> list[UUID]:
        query = select(PaymentMethod.id).where(
            PaymentMethod.user_id == user_id, PaymentMethod.is_default.is_(True)
        )
        return list(self._session.scalars(query.limit(2)))

    def get_token(self, method_id: UUID) -> str:
        method = self._session.get_one(PaymentMethod, method_id, populate_existing=True)
        return method.provider_token

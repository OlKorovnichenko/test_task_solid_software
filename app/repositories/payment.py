from decimal import Decimal
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from app.models import Payment
from app.repositories.base import BasePaymentRepository, SQLAlchemyRepository


class PaymentRepository(SQLAlchemyRepository, BasePaymentRepository):
    def find_by_key(self, user_id: UUID, key: str) -> Payment | None:
        query = select(Payment).where(Payment.user_id == user_id, Payment.idempotency_key == key)
        return self._session.scalar(query)

    def has_open_or_paid(self, cart_id: UUID) -> bool:
        query = select(Payment.id).where(
            Payment.cart_id == cart_id, Payment.status.in_(("pending", "succeeded"))
        )
        return bool(self._session.scalar(select(query.exists())))

    def create(
        self,
        *,
        user_id: UUID,
        cart_id: UUID,
        method_id: UUID,
        key: str,
        amount: Decimal,
        currency: str,
    ) -> Payment | None:
        query = (
            insert(Payment)
            .values(
                user_id=user_id,
                cart_id=cart_id,
                payment_method_id=method_id,
                idempotency_key=key,
                amount=amount,
                currency=currency,
            )
            .on_conflict_do_nothing()
            .returning(Payment)
        )
        return self._session.scalar(query)

    def record_outcome(
        self,
        payment_id: UUID,
        *,
        status: str,
        provider_reference: str | None,
        failure_code: str | None,
    ) -> Payment | None:
        query = (
            update(Payment)
            .where(Payment.id == payment_id, Payment.status == "pending")
            .values(status=status, provider_reference=provider_reference, failure_code=failure_code)
            .returning(Payment)
        )
        return self._session.scalar(query)

    def get(self, payment_id: UUID) -> Payment:
        return self._session.get_one(Payment, payment_id, populate_existing=True)

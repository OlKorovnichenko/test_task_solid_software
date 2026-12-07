from abc import ABC, abstractmethod
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import Cart, Payment, User


class TransactionalRepository(ABC):
    @abstractmethod
    def transaction(self) -> AbstractContextManager[None]: ...


class SQLAlchemyRepository(TransactionalRepository):
    def __init__(self, session: Session) -> None:
        self._session = session

    @contextmanager
    def transaction(self) -> Iterator[None]:
        with self._session.begin():
            yield


class BaseCartRepository(ABC):
    @abstractmethod
    def find_owned(self, cart_id: UUID, user_id: UUID) -> Cart | None: ...

    @abstractmethod
    def has_items(self, cart_id: UUID) -> bool: ...

    @abstractmethod
    def mark_checked_out(self, cart_id: UUID) -> None: ...


class BasePaymentRepository(TransactionalRepository):
    @abstractmethod
    def find_by_key(self, user_id: UUID, key: str) -> Payment | None: ...

    @abstractmethod
    def create(
        self,
        *,
        user_id: UUID,
        cart_id: UUID,
        method_id: UUID,
        key: str,
        amount: Decimal,
        currency: str,
    ) -> Payment | None: ...

    @abstractmethod
    def record_outcome(
        self,
        payment_id: UUID,
        *,
        status: str,
        provider_reference: str | None,
        failure_code: str | None,
    ) -> Payment | None: ...

    @abstractmethod
    def get(self, payment_id: UUID) -> Payment: ...


class BasePaymentMethodRepository(ABC):
    @abstractmethod
    def find_default_ids(self, user_id: UUID) -> list[UUID]: ...

    @abstractmethod
    def get_token(self, method_id: UUID) -> str: ...


class BaseUserRepository(ABC):
    @abstractmethod
    def get(self, user_id: UUID) -> User | None: ...

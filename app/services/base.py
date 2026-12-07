from abc import ABC, abstractmethod
from uuid import UUID

from app.schemas.payment import PaymentReceipt


class BasePaymentService(ABC):
    @abstractmethod
    def pay(self, identity: object, cart_id: UUID, key: str, body: bytes) -> PaymentReceipt: ...

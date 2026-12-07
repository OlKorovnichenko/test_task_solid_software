from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from app.services.cart_total import Quote


@dataclass(frozen=True)
class ChargeSucceeded:
    reference: str


@dataclass(frozen=True)
class ChargeDeclined:
    code: str


class ProviderUnavailableError(Exception):
    pass


type ChargeOutcome = ChargeSucceeded | ChargeDeclined
type ChargeCard = Callable[[str, Quote, UUID], ChargeOutcome]


def charge_card(token: str, quote: Quote, idempotency_key: UUID) -> ChargeOutcome:
    if token == "tok_test_unavailable":
        raise ProviderUnavailableError
    if token == "tok_test_declined":
        return ChargeDeclined("card_declined")
    return ChargeSucceeded(f"mock_{idempotency_key}")

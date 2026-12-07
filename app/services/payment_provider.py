from collections.abc import Callable
from uuid import UUID

from app.services.cart_total import Quote

type ChargeCard = Callable[[str, Quote, UUID], str | None]


def charge_card(token: str, quote: Quote, idempotency_key: UUID) -> str | None:
    if token == "tok_test_unavailable":
        raise TimeoutError
    if token == "tok_test_declined":
        return None
    return f"mock_{idempotency_key}"

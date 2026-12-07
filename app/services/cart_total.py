import json
import re
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

DEMO_CART_ID = UUID("c1c1c1c1-c1c1-c1c1-c1c1-c1c1c1c1c1c1")
CENT = Decimal("0.01")
AMOUNT_LIMIT = Decimal("10000000000")


@dataclass(frozen=True)
class Quote:
    amount: Decimal
    currency: str

    def is_valid(self) -> bool:
        return (
            self.amount.is_finite()
            and 0 < self.amount < AMOUNT_LIMIT
            and self.amount == self.amount.quantize(CENT)
            and re.fullmatch(r"[A-Z]{3}", self.currency) is not None
        )


def load_quotes(configured_quotes: str | None) -> dict[UUID, Quote]:
    if not configured_quotes:
        return {DEMO_CART_ID: Quote(Decimal("70.00"), "USD")}

    quotes = json.loads(configured_quotes, parse_float=Decimal)
    return {
        UUID(cart_id): Quote(Decimal(str(quote["amount"])), quote["currency"])
        for cart_id, quote in quotes.items()
    }

import json
import re
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StrictStr, TypeAdapter, ValidationError, model_validator

DEMO_CART_ID = UUID("c1c1c1c1-c1c1-c1c1-c1c1-c1c1c1c1c1c1")
CENT = Decimal("0.01")
AMOUNT_LIMIT = Decimal("10000000000")


@dataclass(frozen=True)
class Quote:
    amount: Decimal
    currency: str

    def is_valid(self) -> bool:
        return (
            isinstance(self.amount, Decimal)
            and self.amount.is_finite()
            and 0 < self.amount < AMOUNT_LIMIT
            and self.amount == self.amount.quantize(CENT)
            and isinstance(self.currency, str)
            and re.fullmatch(r"[A-Z]{3}", self.currency) is not None
        )


class QuoteConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    amount: Decimal
    currency: StrictStr

    @model_validator(mode="after")
    def validate_quote(self) -> "QuoteConfig":
        if not Quote(self.amount, self.currency).is_valid():
            raise ValueError(
                "Expected a positive amount in cents and a three-letter uppercase currency"
            )
        return self


QUOTE_CONFIG = TypeAdapter(dict[UUID, QuoteConfig])


def load_quotes(configured_quotes: str | None) -> dict[UUID, Quote]:
    if not configured_quotes:
        return {DEMO_CART_ID: Quote(Decimal("70.00"), "USD")}

    try:
        raw = json.loads(configured_quotes, parse_float=Decimal)
        quotes = QUOTE_CONFIG.validate_python(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid MOCK_TOTALS_JSON: {exc.msg}") from None
    except ValidationError as exc:
        issues = ", ".join(issue["msg"] for issue in exc.errors(include_input=False))
        raise ValueError(f"Invalid MOCK_TOTALS_JSON: {issues}") from None
    return {cart_id: Quote(quote.amount, quote.currency) for cart_id, quote in quotes.items()}

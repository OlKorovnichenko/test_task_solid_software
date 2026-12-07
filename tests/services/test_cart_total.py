from decimal import Decimal
from typing import cast

import pytest
from pydantic import SecretStr

from app.config import Settings
from app.main import create_app
from app.services.cart_total import Quote, load_quotes
from tests.helpers import CART


@pytest.mark.parametrize(
    "amount,currency,valid",
    [
        ("0.01", "USD", True),
        ("1.2300", "EUR", True),
        ("9999999999.99", "GBP", True),
        ("0", "USD", False),
        ("-1", "USD", False),
        ("NaN", "USD", False),
        ("Infinity", "USD", False),
        ("10000000000", "USD", False),
        ("1.001", "USD", False),
        ("1", "usd", False),
        ("1", "USDD", False),
        ("1", "US1", False),
    ],
)
def test_quote_requires_positive_cents_and_currency(
    amount: str, currency: str, valid: bool
) -> None:
    assert Quote(Decimal(amount), currency).is_valid() is valid


def test_default_quote_only_covers_the_sample_cart() -> None:
    assert load_quotes(None) == {CART: Quote(Decimal("70.00"), "USD")}
    assert load_quotes("{}") == {}


@pytest.mark.parametrize("amount", ['"9999999999.99"', "9999999999.99"])
def test_configured_amount_keeps_decimal_precision(amount: str) -> None:
    config = f'{{"{CART}":{{"amount":{amount},"currency":"EUR"}}}}'

    assert load_quotes(config) == {CART: Quote(Decimal("9999999999.99"), "EUR")}


def test_quote_with_malformed_currency_is_invalid() -> None:
    assert not Quote(Decimal("70.00"), cast(str, None)).is_valid()


@pytest.mark.parametrize(
    "config",
    [
        "{",
        "[]",
        '{"not-a-uuid":{"amount":"1","currency":"USD"}}',
        f'{{"{CART}":{{"currency":"USD"}}}}',
        f'{{"{CART}":{{"amount":1,"currency":123}}}}',
        f'{{"{CART}":{{"amount":1,"currency":null}}}}',
        f'{{"{CART}":{{"amount":true,"currency":"USD"}}}}',
        f'{{"{CART}":{{"amount":"1.001","currency":"USD"}}}}',
    ],
)
def test_app_rejects_malformed_quotes_at_startup(config: str) -> None:
    settings = Settings(
        database_url="postgresql+psycopg://localhost/payments",
        secret_key=SecretStr("local-test-secret-for-signing-cookies"),
        mock_totals_json=config,
    )
    with pytest.raises(ValueError, match="Invalid MOCK_TOTALS_JSON"):
        create_app(settings)

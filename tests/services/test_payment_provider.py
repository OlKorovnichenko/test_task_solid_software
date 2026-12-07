from decimal import Decimal
from uuid import uuid4

import pytest

from app.services.cart_total import Quote
from app.services.payment_provider import charge_card

QUOTE = Quote(Decimal("42.00"), "USD")


def test_mock_reuses_reference_for_same_provider_key() -> None:
    key = uuid4()
    token = "tok_test_success"

    reference = charge_card(token, QUOTE, key)

    assert reference == f"mock_{key}"
    assert charge_card(token, QUOTE, key) == reference
    assert charge_card(token, QUOTE, uuid4()) != reference


def test_mock_declines_test_card() -> None:
    assert charge_card("tok_test_declined", QUOTE, uuid4()) is None


def test_mock_times_out_for_unavailable_token() -> None:
    with pytest.raises(TimeoutError):
        charge_card("tok_test_unavailable", QUOTE, uuid4())

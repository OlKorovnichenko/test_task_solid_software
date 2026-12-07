from contextlib import nullcontext
from dataclasses import dataclass
from decimal import Decimal
from unittest.mock import Mock, create_autospec
from uuid import UUID, uuid4

import pytest
from werkzeug.exceptions import (
    BadRequest,
    Conflict,
    HTTPException,
    NotFound,
    ServiceUnavailable,
    Unauthorized,
)

from app.models import Cart, Payment, User
from app.repositories.base import (
    BaseCartRepository,
    BasePaymentMethodRepository,
    BasePaymentRepository,
    BaseUserRepository,
)
from app.services.cart_total import Quote
from app.services.payment_service import PaymentService
from tests.helpers import ALICE, CART, METHOD

KEY = "checkout"
TOKEN = "tok_test_alice_visa"
QUOTE = Quote(Decimal("70.00"), "USD")
PAYMENT_ID = UUID("aaaaaaaa-8888-4444-8888-aaaaaaaaaaaa")


@dataclass
class Checkout:
    service: PaymentService
    payments: Mock
    carts: Mock
    methods: Mock
    users: Mock
    quote_for: Mock
    charge: Mock


def payment(status: str = "pending", *, cart_id: UUID = CART) -> Payment:
    return Payment(
        id=PAYMENT_ID,
        user_id=ALICE,
        cart_id=cart_id,
        payment_method_id=METHOD,
        idempotency_key=KEY,
        amount=QUOTE.amount,
        currency=QUOTE.currency,
        status=status,
        failure_code="card_declined" if status == "failed" else None,
    )


@pytest.fixture
def checkout() -> Checkout:
    payments = create_autospec(BasePaymentRepository, instance=True, spec_set=True)
    payments.transaction.side_effect = nullcontext
    payments.find_by_key.return_value = None
    payments.create.return_value = payment()
    payments.record_outcome.return_value = payment("succeeded")
    carts = create_autospec(BaseCartRepository, instance=True, spec_set=True)
    carts.find_owned.return_value = Cart(id=CART, user_id=ALICE, status="active")
    carts.has_items.return_value = True
    methods = create_autospec(BasePaymentMethodRepository, instance=True, spec_set=True)
    methods.find_default_ids.return_value = [METHOD]
    methods.get_token.return_value = TOKEN
    users = create_autospec(BaseUserRepository, instance=True, spec_set=True)
    users.get.return_value = User(id=ALICE, email="alice@example.com", name="Alice")
    quote_for = Mock(return_value=QUOTE)
    charge = Mock(return_value="provider-reference")
    service = PaymentService(payments, carts, methods, users, quote_for, charge)
    return Checkout(service, payments, carts, methods, users, quote_for, charge)


@pytest.mark.parametrize(
    "identity, key, body, error",
    [
        (None, KEY, b"", Unauthorized),
        (ALICE, KEY, b"", Unauthorized),
        ("bad-uuid", KEY, b"", Unauthorized),
        (str(ALICE), "", b"", BadRequest),
        (str(ALICE), "has space", b"", BadRequest),
        (str(ALICE), KEY, b"{}", BadRequest),
    ],
)
def test_invalid_request_ends_before_accessing_storage(
    checkout: Checkout, identity: object, key: str, body: bytes, error: type[HTTPException]
) -> None:
    with pytest.raises(error):
        checkout.service.pay(identity, CART, key, body)

    checkout.payments.transaction.assert_not_called()
    checkout.charge.assert_not_called()


def test_unknown_user_stops_before_looking_up_cart(checkout: Checkout) -> None:
    checkout.users.get.return_value = None

    with pytest.raises(Unauthorized, match="does not exist"):
        checkout.service.pay(str(ALICE), CART, KEY, b"")

    checkout.carts.find_owned.assert_not_called()
    checkout.payments.create.assert_not_called()


def test_missing_cart_cannot_replay_a_payment(checkout: Checkout) -> None:
    checkout.carts.find_owned.return_value = None
    checkout.payments.find_by_key.return_value = payment("succeeded")

    with pytest.raises(NotFound):
        checkout.service.pay(str(ALICE), CART, KEY, b"")

    checkout.payments.find_by_key.assert_not_called()
    checkout.charge.assert_not_called()


@pytest.mark.parametrize(
    "cart_status, has_items, method_ids, description",
    [
        ("checked_out", True, [METHOD], "cart is not active"),
        ("abandoned", True, [METHOD], "cart is not active"),
        ("active", False, [METHOD], "cart is empty"),
        ("active", True, [], "one default payment method"),
        ("active", True, [METHOD, uuid4()], "one default payment method"),
    ],
)
def test_ineligible_cart_never_creates_an_attempt(
    checkout: Checkout, cart_status: str, has_items: bool, method_ids: list[UUID], description: str
) -> None:
    checkout.carts.find_owned.return_value.status = cart_status
    checkout.carts.has_items.return_value = has_items
    checkout.methods.find_default_ids.return_value = method_ids

    with pytest.raises(Conflict, match=description):
        checkout.service.pay(str(ALICE), CART, KEY, b"")

    checkout.quote_for.assert_not_called()
    checkout.payments.create.assert_not_called()
    checkout.charge.assert_not_called()


@pytest.mark.parametrize("quote", [None, Quote(Decimal("0.001"), "USD")])
def test_unavailable_quote_leaves_payment_uncreated(
    checkout: Checkout, quote: Quote | None
) -> None:
    checkout.quote_for.return_value = quote

    with pytest.raises(ServiceUnavailable) as error:
        checkout.service.pay(str(ALICE), CART, KEY, b"")

    assert error.value.retry_after == 1
    checkout.payments.create.assert_not_called()
    checkout.charge.assert_not_called()


def test_success_reserves_quoted_amount_and_records_checkout(checkout: Checkout) -> None:
    result = checkout.service.pay(str(ALICE), CART, KEY, b"")

    assert (result.id, result.status, result.amount) == (PAYMENT_ID, "succeeded", QUOTE.amount)
    checkout.payments.create.assert_called_once_with(
        user_id=ALICE, cart_id=CART, method_id=METHOD, key=KEY, amount=QUOTE.amount, currency="USD"
    )
    checkout.charge.assert_called_once_with(TOKEN, QUOTE, PAYMENT_ID)
    checkout.payments.record_outcome.assert_called_once_with(
        PAYMENT_ID, status="succeeded", provider_reference="provider-reference", failure_code=None
    )
    checkout.carts.mark_checked_out.assert_called_once_with(CART)


@pytest.mark.parametrize("status", ["succeeded", "failed"])
def test_finalized_attempt_is_replayed_without_calling_provider(
    checkout: Checkout, status: str
) -> None:
    checkout.payments.find_by_key.return_value = payment(status)

    if status == "succeeded":
        result = checkout.service.pay(str(ALICE), CART, KEY, b"")
        assert result.id == PAYMENT_ID
    else:
        with pytest.raises(HTTPException) as error:
            checkout.service.pay(str(ALICE), CART, KEY, b"")
        assert error.value.get_response().status_code == 402

    checkout.quote_for.assert_not_called()
    checkout.payments.create.assert_not_called()
    checkout.charge.assert_not_called()


def test_decline_is_saved_without_checking_out_cart(checkout: Checkout) -> None:
    checkout.charge.return_value = None
    checkout.payments.record_outcome.return_value = payment("failed")

    with pytest.raises(HTTPException) as error:
        checkout.service.pay(str(ALICE), CART, KEY, b"")

    assert error.value.get_response().status_code == 402
    checkout.payments.record_outcome.assert_called_once_with(
        PAYMENT_ID, status="failed", provider_reference=None, failure_code="card_declined"
    )
    checkout.carts.mark_checked_out.assert_not_called()


@pytest.mark.parametrize("reference", [TimeoutError(), "", "   "])
def test_unknown_charge_result_leaves_attempt_pending(
    checkout: Checkout, reference: TimeoutError | str
) -> None:
    if isinstance(reference, TimeoutError):
        checkout.charge.side_effect = reference
    else:
        checkout.charge.return_value = reference

    with pytest.raises(ServiceUnavailable) as error:
        checkout.service.pay(str(ALICE), CART, KEY, b"")

    assert error.value.retry_after == 1
    checkout.payments.create.assert_called_once()
    checkout.payments.record_outcome.assert_not_called()
    checkout.carts.mark_checked_out.assert_not_called()


def test_key_for_another_cart_is_rejected(checkout: Checkout) -> None:
    checkout.payments.find_by_key.return_value = payment(cart_id=uuid4())

    with pytest.raises(Conflict, match="another cart"):
        checkout.service.pay(str(ALICE), CART, KEY, b"")

    checkout.payments.create.assert_not_called()
    checkout.charge.assert_not_called()


def test_competing_reservation_is_read_by_key(checkout: Checkout) -> None:
    checkout.payments.create.return_value = None
    checkout.payments.find_by_key.side_effect = [None, payment("succeeded")]

    result = checkout.service.pay(str(ALICE), CART, KEY, b"")

    assert result.id == PAYMENT_ID
    assert checkout.payments.find_by_key.call_count == 2
    checkout.charge.assert_not_called()


def test_competing_reservation_with_other_key_is_rejected(checkout: Checkout) -> None:
    checkout.payments.create.return_value = None

    with pytest.raises(Conflict, match="Retry its original"):
        checkout.service.pay(str(ALICE), CART, KEY, b"")

    checkout.charge.assert_not_called()


def test_competing_finalization_returns_stored_result(checkout: Checkout) -> None:
    checkout.payments.record_outcome.return_value = None
    checkout.payments.get.return_value = payment("succeeded")

    result = checkout.service.pay(str(ALICE), CART, KEY, b"")

    assert result.status == "succeeded"
    checkout.payments.get.assert_called_once_with(PAYMENT_ID)
    checkout.carts.mark_checked_out.assert_not_called()

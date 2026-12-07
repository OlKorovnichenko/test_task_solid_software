from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from decimal import Decimal
from unittest.mock import Mock, create_autospec
from uuid import UUID, uuid4

import pytest

from app.models import Cart, Payment, User
from app.repositories.base import (
    BaseCartRepository,
    BasePaymentMethodRepository,
    BasePaymentRepository,
    BaseUserRepository,
)
from app.services.cart_total import Quote
from app.services.errors import (
    CartNotFoundError,
    PaymentConflictError,
    PaymentDeclinedError,
    PaymentUnavailableError,
    UnknownUserError,
)
from app.services.payment_provider import ChargeDeclined, ChargeSucceeded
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
    transaction: Mock
    try_payment_lock: Mock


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
    transaction = Mock(side_effect=nullcontext)
    try_payment_lock = Mock(side_effect=lambda _: nullcontext(True))
    payments.find_by_key.return_value = None
    payments.has_open_or_paid.return_value = False
    payments.create.return_value = payment()
    payments.get.return_value = payment()
    payments.record_outcome.return_value = payment("succeeded")
    carts = create_autospec(BaseCartRepository, instance=True, spec_set=True)
    carts.find_owned.return_value = Cart(id=CART, user_id=ALICE, status="active")
    carts.has_items.return_value = True
    carts.mark_checked_out.return_value = True
    methods = create_autospec(BasePaymentMethodRepository, instance=True, spec_set=True)
    methods.find_default_ids.return_value = [METHOD]
    methods.get_token.return_value = TOKEN
    users = create_autospec(BaseUserRepository, instance=True, spec_set=True)
    users.get.return_value = User(id=ALICE, email="alice@example.com", name="Alice")
    quote_for = Mock(return_value=QUOTE)
    charge = Mock(return_value=ChargeSucceeded("provider-reference"))
    service = PaymentService(
        payments,
        carts,
        methods,
        users,
        quote_for,
        charge,
        transaction=transaction,
        try_payment_lock=try_payment_lock,
    )
    return Checkout(
        service, payments, carts, methods, users, quote_for, charge, transaction, try_payment_lock
    )


def test_unknown_user_stops_before_looking_up_cart(checkout: Checkout) -> None:
    checkout.users.get.return_value = None

    with pytest.raises(UnknownUserError, match="does not exist"):
        checkout.service.pay(ALICE, CART, KEY)

    checkout.carts.find_owned.assert_not_called()
    checkout.payments.create.assert_not_called()


def test_missing_cart_cannot_replay_a_payment(checkout: Checkout) -> None:
    checkout.carts.find_owned.return_value = None
    checkout.payments.find_by_key.return_value = payment("succeeded")

    with pytest.raises(CartNotFoundError):
        checkout.service.pay(ALICE, CART, KEY)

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

    with pytest.raises(PaymentConflictError, match=description):
        checkout.service.pay(ALICE, CART, KEY)

    checkout.quote_for.assert_not_called()
    checkout.payments.create.assert_not_called()
    checkout.charge.assert_not_called()


@pytest.mark.parametrize("quote", [None, Quote(Decimal("0.001"), "USD")])
def test_unavailable_quote_leaves_payment_uncreated(
    checkout: Checkout, quote: Quote | None
) -> None:
    checkout.quote_for.return_value = quote

    with pytest.raises(PaymentUnavailableError):
        checkout.service.pay(ALICE, CART, KEY)

    checkout.payments.create.assert_not_called()
    checkout.charge.assert_not_called()


def test_success_reserves_quoted_amount_and_records_checkout(checkout: Checkout) -> None:
    result = checkout.service.pay(ALICE, CART, KEY)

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
        result = checkout.service.pay(ALICE, CART, KEY)
        assert result.id == PAYMENT_ID
    else:
        with pytest.raises(PaymentDeclinedError) as error:
            checkout.service.pay(ALICE, CART, KEY)
        assert error.value.receipt.id == PAYMENT_ID
        assert error.value.receipt.failure_code == "card_declined"

    checkout.quote_for.assert_not_called()
    checkout.payments.create.assert_not_called()
    checkout.charge.assert_not_called()


def test_decline_is_saved_without_checking_out_cart(checkout: Checkout) -> None:
    checkout.charge.return_value = ChargeDeclined("insufficient_funds")
    checkout.payments.record_outcome.return_value = payment("failed")

    with pytest.raises(PaymentDeclinedError) as error:
        checkout.service.pay(ALICE, CART, KEY)

    assert error.value.receipt.id == PAYMENT_ID
    checkout.payments.record_outcome.assert_called_once_with(
        PAYMENT_ID, status="failed", provider_reference=None, failure_code="insufficient_funds"
    )
    checkout.carts.mark_checked_out.assert_not_called()


@pytest.mark.parametrize("reference", [TimeoutError(), OSError(), "", "   "])
def test_unknown_charge_result_leaves_attempt_pending(
    checkout: Checkout, reference: OSError | str
) -> None:
    if isinstance(reference, OSError):
        checkout.charge.side_effect = reference
    else:
        checkout.charge.return_value = ChargeSucceeded(reference)

    with pytest.raises(PaymentUnavailableError):
        checkout.service.pay(ALICE, CART, KEY)

    checkout.payments.create.assert_called_once()
    checkout.payments.record_outcome.assert_not_called()
    checkout.carts.mark_checked_out.assert_not_called()


def test_key_for_another_cart_is_rejected(checkout: Checkout) -> None:
    checkout.payments.find_by_key.return_value = payment(cart_id=uuid4())

    with pytest.raises(PaymentConflictError, match="another cart"):
        checkout.service.pay(ALICE, CART, KEY)

    checkout.payments.create.assert_not_called()
    checkout.charge.assert_not_called()


def test_competing_reservation_is_read_by_key(checkout: Checkout) -> None:
    checkout.payments.create.return_value = None
    checkout.payments.find_by_key.side_effect = [None, None, payment("succeeded")]

    result = checkout.service.pay(ALICE, CART, KEY)

    assert result.id == PAYMENT_ID
    assert checkout.payments.find_by_key.call_count == 3
    checkout.charge.assert_not_called()


def test_competing_reservation_with_other_key_is_rejected(checkout: Checkout) -> None:
    checkout.payments.create.return_value = None

    with pytest.raises(PaymentConflictError, match="Retry its original"):
        checkout.service.pay(ALICE, CART, KEY)

    checkout.charge.assert_not_called()


def test_competing_finalization_returns_stored_result(checkout: Checkout) -> None:
    checkout.payments.record_outcome.return_value = None
    checkout.payments.get.side_effect = [payment(), payment("succeeded")]

    result = checkout.service.pay(ALICE, CART, KEY)

    assert result.status == "succeeded"
    assert checkout.payments.get.call_count == 2
    checkout.carts.mark_checked_out.assert_not_called()


def test_pending_attempt_is_refreshed_after_acquiring_provider_lock(checkout: Checkout) -> None:
    checkout.payments.find_by_key.return_value = payment()
    checkout.payments.get.return_value = payment("succeeded")

    assert checkout.service.pay(ALICE, CART, KEY).status == "succeeded"
    checkout.try_payment_lock.assert_called_once_with(PAYMENT_ID)
    checkout.charge.assert_not_called()


def test_external_calls_are_outside_transactions(checkout: Checkout) -> None:
    in_transaction = False

    @contextmanager
    def transaction() -> Iterator[None]:
        nonlocal in_transaction
        assert not in_transaction
        in_transaction = True
        try:
            yield
        finally:
            in_transaction = False

    def quote_for(cart_id: UUID) -> Quote:
        assert not in_transaction
        return QUOTE

    def charge(token: str, quote: Quote, key: UUID) -> ChargeSucceeded:
        assert not in_transaction
        return ChargeSucceeded("provider-reference")

    checkout.transaction.side_effect = transaction
    checkout.quote_for.side_effect = quote_for
    checkout.charge.side_effect = charge

    assert checkout.service.pay(ALICE, CART, KEY).status == "succeeded"
    checkout.carts.find_owned.assert_called_with(CART, ALICE, lock=True)
    checkout.carts.has_items.assert_called_with(CART, lock=True)

from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session

from app.models import Payment
from app.repositories.payment import PaymentRepository
from tests.helpers import ALICE, BOB, CART, METHOD


@pytest.fixture
def repository(session: Session) -> PaymentRepository:
    return PaymentRepository(session)


def create_payment(
    repository: PaymentRepository, key: str = "checkout", *, cart_id: UUID = CART
) -> Payment | None:
    return repository.create(
        user_id=ALICE,
        cart_id=cart_id,
        method_id=METHOD,
        key=key,
        amount=Decimal("70.00"),
        currency="USD",
    )


def test_reservation_is_stored_and_found_by_user_and_key(
    repository: PaymentRepository, session: Session
) -> None:
    with session.begin():
        payment = create_payment(repository)

    assert payment is not None
    assert payment.status == "pending"
    assert payment.amount == Decimal("70.00")
    assert payment.payment_method_id == METHOD
    assert repository.find_by_key(ALICE, "checkout") is payment
    assert repository.find_by_key(BOB, "checkout") is None


def test_database_disallows_two_open_payments_per_cart(
    repository: PaymentRepository, session: Session
) -> None:
    with session.begin():
        assert create_payment(repository) is not None
        assert create_payment(repository, "second-key") is None


def test_key_cannot_be_reused_across_carts_for_the_same_user(
    repository: PaymentRepository, session: Session
) -> None:
    with session.begin():
        another_cart = session.execute(
            text("INSERT INTO carts (user_id) VALUES (:owner) RETURNING id"), {"owner": ALICE}
        ).scalar_one()
        assert create_payment(repository) is not None
        assert create_payment(repository, cart_id=another_cart) is None


def test_same_key_can_be_used_by_different_users(
    repository: PaymentRepository, session: Session
) -> None:
    with session.begin():
        bob_cart = session.execute(
            text("INSERT INTO carts (user_id) VALUES (:owner) RETURNING id"), {"owner": BOB}
        ).scalar_one()
        bob_method = session.execute(
            text(
                """
                INSERT INTO user_payment_methods (user_id, provider_token)
                VALUES (:owner, 'bob-card') RETURNING id
                """
            ),
            {"owner": BOB},
        ).scalar_one()

        alice_payment = create_payment(repository)
        bob_payment = repository.create(
            user_id=BOB,
            cart_id=bob_cart,
            method_id=bob_method,
            key="checkout",
            amount=Decimal("10.00"),
            currency="USD",
        )

    assert alice_payment is not None and bob_payment is not None
    assert repository.find_by_key(ALICE, "checkout") is alice_payment
    assert repository.find_by_key(BOB, "checkout") is bob_payment


@pytest.mark.parametrize(
    "status, reference, failure_code",
    [
        ("succeeded", "provider-ref", None),
        ("failed", None, "card_declined"),
    ],
)
def test_only_pending_attempt_allows_outcome_update(
    repository: PaymentRepository,
    session: Session,
    status: str,
    reference: str | None,
    failure_code: str | None,
) -> None:
    with session.begin():
        payment = create_payment(repository)
        assert payment is not None
        finalized = repository.record_outcome(
            payment.id, status=status, provider_reference=reference, failure_code=failure_code
        )
        assert (
            repository.record_outcome(
                payment.id, status=status, provider_reference=reference, failure_code=failure_code
            )
            is None
        )
        next_payment = create_payment(repository, "next-key")

    assert finalized is not None
    assert finalized.status == status
    assert finalized.provider_reference == reference
    assert finalized.failure_code == failure_code
    assert (next_payment is not None) == (status == "failed")


@pytest.mark.parametrize(
    "status, reference, failure_code",
    [
        ("pending", "unexpected-ref", None),
        ("succeeded", None, None),
        ("succeeded", "", None),
        ("succeeded", " \t\n", None),
        ("failed", None, None),
        ("failed", None, ""),
        ("failed", None, " \t\n"),
        ("failed", "unexpected-ref", "card_declined"),
    ],
)
def test_database_rejects_invalid_outcome_without_changing_attempt(
    repository: PaymentRepository,
    session: Session,
    status: str,
    reference: str | None,
    failure_code: str | None,
) -> None:
    with session.begin():
        payment = create_payment(repository)
        assert payment is not None
        payment_id = payment.id

    with pytest.raises(IntegrityError, match="ck_payments_outcome"), session.begin():
        repository.record_outcome(
            payment_id, status=status, provider_reference=reference, failure_code=failure_code
        )

    assert repository.get(payment_id).status == "pending"


@pytest.mark.parametrize("amount", ["NaN", "Infinity", "-Infinity", "10000000000", "0"])
def test_database_rejects_invalid_amounts(
    repository: PaymentRepository, session: Session, amount: str
) -> None:
    with pytest.raises((IntegrityError, DataError)) as error, session.begin():
        repository.create(
            user_id=ALICE,
            cart_id=CART,
            method_id=METHOD,
            key="checkout",
            amount=Decimal(amount),
            currency="USD",
        )
    assert getattr(error.value.orig, "sqlstate", None) in {"23514", "22003"}


def test_get_refreshes_an_attempt_finalized_by_another_session(
    repository: PaymentRepository, session: Session, engine: Engine
) -> None:
    with session.begin():
        pending = create_payment(repository)
        assert pending is not None

    with Session(engine) as other_session:
        other_repository = PaymentRepository(other_session)
        with other_session.begin():
            other_repository.record_outcome(
                pending.id, status="succeeded", provider_reference="charged", failure_code=None
            )

    with session.begin():
        assert pending.status == "pending"
        assert repository.get(pending.id).status == "succeeded"


def test_repository_transaction_rolls_back_failed_reservation(
    repository: PaymentRepository, session: Session
) -> None:
    with pytest.raises(RuntimeError, match="simulated failure"), session.begin():
        assert create_payment(repository) is not None
        raise RuntimeError("simulated failure")

    assert repository.find_by_key(ALICE, "checkout") is None

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.repositories.cart import CartRepository
from app.repositories.payment_method import PaymentMethodRepository
from app.repositories.user import UserRepository
from tests.helpers import ALICE, BOB, CART, METHOD


def test_users_are_looked_up_by_id(session: Session) -> None:
    repository = UserRepository(session)

    user = repository.get(ALICE)

    assert user is not None
    assert user.email == "alice@example.com"
    assert repository.get(uuid4()) is None


def test_cart_queries_are_scoped_to_the_owner_and_cart(session: Session) -> None:
    repository = CartRepository(session)

    cart = repository.find_owned(CART, ALICE)

    assert cart is not None
    assert cart.status == "active"
    assert repository.find_owned(CART, BOB) is None
    assert repository.has_items(CART)
    assert not repository.has_items(uuid4())


def test_checking_out_cart_updates_the_timestamp(session: Session) -> None:
    repository = CartRepository(session)
    previous_update = datetime(2000, 1, 1, tzinfo=UTC)
    with repository.transaction():
        session.execute(
            text("UPDATE carts SET updated_at = :timestamp"), {"timestamp": previous_update}
        )
        repository.mark_checked_out(CART)

    cart = repository.find_owned(CART, ALICE)

    assert cart is not None
    assert cart.status == "checked_out"
    assert cart.updated_at is not None
    assert cart.updated_at > previous_update


def test_saved_methods_are_filtered_by_owner_and_default(session: Session) -> None:
    repository = PaymentMethodRepository(session)
    with repository.transaction():
        session.execute(
            text(
                """
                INSERT INTO user_payment_methods (user_id, provider_token, is_default)
                VALUES (:alice, 'alice-secondary', false), (:bob, 'bob-default', true)
                """
            ),
            {"alice": ALICE, "bob": BOB},
        )

    assert repository.find_default_ids(ALICE) == [METHOD]
    assert repository.get_token(METHOD) == "tok_test_alice_visa"
    bob_methods = repository.find_default_ids(BOB)
    assert len(bob_methods) == 1
    assert repository.get_token(bob_methods[0]) == "bob-default"


def test_returned_defaults_are_limited_to_detect_ambiguity(session: Session) -> None:
    repository = PaymentMethodRepository(session)
    with repository.transaction():
        session.execute(
            text(
                """
                INSERT INTO user_payment_methods (user_id, provider_token, is_default)
                VALUES (:owner, 'another-default', true), (:owner, 'third-default', true)
                """
            ),
            {"owner": ALICE},
        )

    assert len(repository.find_default_ids(ALICE)) == 2

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from uuid import UUID

import pytest
from flask import Flask
from sqlalchemy import Engine
from werkzeug.test import TestResponse

from app.config import Settings
from app.main import create_app
from app.services.cart_total import Quote
from app.services.payment_provider import ChargeCard, charge_card
from tests.api.helpers import post
from tests.helpers import CART, execute, scalar

pytestmark = pytest.mark.usefixtures("seeded_engine")


def test_checkout_with_default_configuration(settings: Settings, engine: Engine) -> None:
    app = create_app(settings)
    try:
        response = post(app)
    finally:
        app.extensions["payments_engine"].dispose()

    assert response.status_code == 201
    body = response.get_json()
    payment_id = UUID(body["id"])
    assert body == {
        "id": str(payment_id),
        "cart_id": str(CART),
        "amount": "70.00",
        "currency": "USD",
        "status": "succeeded",
        "failure_code": None,
    }
    assert response.headers["Cache-Control"] == "no-store"
    assert scalar(engine, "SELECT status FROM carts") == "checked_out"
    assert scalar(engine, "SELECT provider_reference FROM payments") == f"mock_{payment_id}"


def test_replay_returns_same_payment(app: Flask, engine: Engine) -> None:
    first = post(app)
    assert post(app).get_json() == first.get_json()
    assert post(app, "different-key").status_code == 409
    assert scalar(engine, "SELECT count(*) FROM payments") == 1


def test_decline_is_recorded_and_allows_a_new_attempt(app: Flask, engine: Engine) -> None:
    execute(engine, "UPDATE user_payment_methods SET provider_token = 'tok_test_declined'")
    first = post(app)
    assert first.status_code == 402
    assert first.get_json() == {"detail": "The card was declined. Use a new key to try again."}
    assert post(app).get_json() == first.get_json()
    assert scalar(engine, "SELECT status FROM payments") == "failed"
    assert scalar(engine, "SELECT failure_code FROM payments") == "card_declined"
    assert scalar(engine, "SELECT status FROM carts") == "active"

    execute(
        engine,
        """
        UPDATE user_payment_methods SET is_default = false;
        INSERT INTO user_payment_methods (user_id, provider_token, is_default)
        SELECT user_id, 'tok_test_replacement', true FROM carts;
        """,
    )
    assert post(app, "replacement-card").status_code == 201
    assert scalar(engine, "SELECT count(*) FROM payments") == 2


def test_key_cannot_be_reused_for_another_cart(app: Flask, engine: Engine) -> None:
    assert post(app).status_code == 201
    with engine.begin() as connection:
        result = connection.exec_driver_sql(
            "INSERT INTO carts (user_id) SELECT user_id FROM carts RETURNING id"
        )
        another_cart = result.scalar_one()
    response = post(app, cart_id=another_cart)
    assert response.status_code == 409
    assert "another cart" in response.get_json()["detail"]


def test_unknown_outcome_reuses_original_charge_inputs(
    build_app: Callable[[ChargeCard], Flask], engine: Engine, quotes: dict[UUID, Quote]
) -> None:
    attempts: list[tuple[str, Quote, UUID]] = []

    def charge(token: str, quote: Quote, key: UUID) -> str:
        attempts.append((token, quote, key))
        if len(attempts) == 1:
            raise TimeoutError
        return f"recovered_{key}"

    app = build_app(charge)
    assert post(app).status_code == 503
    assert scalar(engine, "SELECT status FROM payments") == "pending"
    assert scalar(engine, "SELECT status FROM carts") == "active"
    assert post(app, "new-key").status_code == 409

    quotes[CART] = Quote(Decimal("999.00"), "EUR")
    result = post(app)
    assert result.status_code == 201
    assert result.get_json()["amount"] == "70.00"
    assert (
        attempts
        == [("tok_test_alice_visa", Quote(Decimal("70.00"), "USD"), UUID(result.get_json()["id"]))]
        * 2
    )
    assert scalar(engine, "SELECT count(*) FROM payments") == 1


def test_mock_provider_unavailable(app: Flask, engine: Engine) -> None:
    execute(engine, "UPDATE user_payment_methods SET provider_token = 'tok_test_unavailable'")
    assert post(app).status_code == 503
    assert post(app).status_code == 503
    assert scalar(engine, "SELECT status FROM payments") == "pending"


@pytest.mark.parametrize("same_key", [True, False])
def test_concurrent_requests_reuse_one_provider_charge_key(
    build_app: Callable[[ChargeCard], Flask], engine: Engine, same_key: bool
) -> None:
    barrier = Barrier(4)
    provider_barrier = Barrier(4) if same_key else None
    calls: list[UUID] = []

    def charge(token: str, quote: Quote, key: UUID) -> str | None:
        calls.append(key)
        if provider_barrier is not None:
            provider_barrier.wait(timeout=10)
        return charge_card(token, quote, key)

    app = build_app(charge)

    def checkout(index: int) -> TestResponse:
        barrier.wait(timeout=10)
        return post(app, "shared" if same_key else f"key-{index}")

    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(checkout, range(4)))
    assert sorted(response.status_code for response in responses) == (
        [201] * 4 if same_key else [201, 409, 409, 409]
    )
    assert len(calls) == (4 if same_key else 1)
    assert len(set(calls)) == 1
    assert scalar(engine, "SELECT count(*) FROM payments") == 1
    if same_key:
        assert {response.get_json()["id"] for response in responses} == {str(calls[0])}
        assert {response.get_json()["status"] for response in responses} == {"succeeded"}


def test_invalid_provider_reference_leaves_attempt_pending(
    build_app: Callable[[ChargeCard], Flask], engine: Engine
) -> None:
    app = build_app(lambda token, quote, key: " ")
    assert post(app).status_code == 503
    assert scalar(engine, "SELECT status FROM payments") == "pending"


def test_database_failure_rolls_back_checkout_and_reuses_provider_key(
    build_app: Callable[[ChargeCard], Flask], engine: Engine
) -> None:
    provider_keys: list[UUID] = []

    def charge(token: str, quote: Quote, key: UUID) -> str | None:
        provider_keys.append(key)
        return charge_card(token, quote, key)

    app = build_app(charge)
    app.config["PROPAGATE_EXCEPTIONS"] = False
    execute(
        engine, "ALTER TABLE carts ADD CONSTRAINT test_reject_checkout CHECK (status = 'active')"
    )
    try:
        response = post(app)
        assert response.status_code == 500
        assert response.get_json() == {"detail": "Internal Server Error"}
        assert scalar(engine, "SELECT status FROM carts") == "active"
        assert scalar(engine, "SELECT status FROM payments") == "pending"
        assert scalar(engine, "SELECT provider_reference FROM payments") is None
    finally:
        execute(engine, "ALTER TABLE carts DROP CONSTRAINT test_reject_checkout")
    assert post(app).status_code == 201
    assert len(provider_keys) == 2
    assert provider_keys[0] == provider_keys[1]

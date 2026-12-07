from uuid import UUID, uuid4

import pytest
from flask import Flask
from sqlalchemy import Engine

from app.services.cart_total import Quote
from tests.api.helpers import URL, authenticated_client, post
from tests.helpers import BOB, execute, scalar

pytestmark = pytest.mark.usefixtures("seeded_engine")


@pytest.mark.parametrize("user, status", [(BOB, 404), (uuid4(), 401), ("invalid", 401)])
def test_only_the_current_cart_owner_can_pay(app: Flask, user: UUID | str, status: int) -> None:
    with authenticated_client(app, user) as client:
        response = client.post(URL, headers={"Idempotency-Key": "checkout-1"})
    assert response.status_code == status


@pytest.mark.parametrize("cookie", [None, "tampered.session.cookie"])
def test_signed_session_is_required(app: Flask, cookie: str | None) -> None:
    with app.test_client() as client:
        if cookie:
            client.set_cookie("session", cookie)
        assert client.post(URL, headers={"Idempotency-Key": "checkout-1"}).status_code == 401


@pytest.mark.parametrize("key", [None, "", "with space", "a" * 129, "é", "bad/key"])
def test_invalid_or_missing_key(app: Flask, key: str | None) -> None:
    headers = {} if key is None else {"Idempotency-Key": key}
    with authenticated_client(app) as client:
        assert client.post(URL, headers=headers).status_code == 400


@pytest.mark.parametrize("body, status", [(b'{"amount":"0.01"}', 400), (b"x" * 1025, 413)])
def test_body_is_rejected(app: Flask, body: bytes, status: int) -> None:
    with authenticated_client(app) as client:
        response = client.post(URL, headers={"Idempotency-Key": "checkout-1"}, data=body)
    assert response.status_code == status


def test_unknown_cart_and_unsupported_method(app: Flask) -> None:
    assert post(app, cart_id=uuid4()).status_code == 404
    with authenticated_client(app) as client:
        response = client.get(URL)
    assert response.status_code == 405
    assert "POST" in response.headers["Allow"]


def test_malformed_cart_path_has_a_json_404(app: Flask) -> None:
    with authenticated_client(app) as client:
        response = client.post(
            "/carts/not-a-uuid/payments", headers={"Idempotency-Key": "checkout"}
        )
    assert response.status_code == 404
    assert isinstance(response.get_json()["detail"], str)


@pytest.mark.parametrize(
    "change, description",
    [
        ("UPDATE carts SET status = 'abandoned'", "The cart is not active."),
        ("UPDATE carts SET status = 'checked_out'", "The cart is not active."),
        ("DELETE FROM cart_items", "The cart is empty."),
        ("DELETE FROM user_payment_methods", "Exactly one default payment method is required."),
        (
            "UPDATE user_payment_methods SET provider_token = ''",
            "The saved payment method has an invalid provider token.",
        ),
        (
            "UPDATE user_payment_methods SET provider_token = E' \\t'",
            "The saved payment method has an invalid provider token.",
        ),
        (
            "UPDATE user_payment_methods SET is_default = false",
            "Exactly one default payment method is required.",
        ),
        (
            "INSERT INTO user_payment_methods (user_id, provider_token, is_default) "
            "SELECT user_id, 'duplicate', true FROM user_payment_methods",
            "Exactly one default payment method is required.",
        ),
    ],
)
def test_checkout_preconditions(app: Flask, engine: Engine, change: str, description: str) -> None:
    execute(engine, change)
    response = post(app)
    assert response.status_code == 409
    assert response.get_json() == {"detail": description}
    assert scalar(engine, "SELECT count(*) FROM payments") == 0


def test_missing_quote_does_not_create_an_attempt(
    app: Flask, engine: Engine, quotes: dict[UUID, Quote]
) -> None:
    quotes.clear()
    response = post(app)
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "1"
    assert scalar(engine, "SELECT count(*) FROM payments") == 0

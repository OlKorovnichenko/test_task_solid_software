from uuid import UUID

from flask import Flask
from flask.testing import FlaskClient
from werkzeug.test import TestResponse

from tests.helpers import ALICE, CART

URL = f"/carts/{CART}/payments"


def authenticated_client(app: Flask, user: UUID | str = ALICE) -> FlaskClient:
    client = app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = str(user)
    return client


def post(app: Flask, key: str = "checkout-1", *, cart_id: UUID = CART) -> TestResponse:
    with authenticated_client(app) as client:
        return client.post(f"/carts/{cart_id}/payments", headers={"Idempotency-Key": key})

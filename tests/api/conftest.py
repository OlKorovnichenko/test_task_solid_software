from collections.abc import Callable, Iterator
from decimal import Decimal
from uuid import UUID

import pytest
from flask import Flask
from pydantic import SecretStr
from sqlalchemy import Engine

from app.config import Settings
from app.main import create_app
from app.services.cart_total import Quote
from app.services.payment_provider import ChargeCard, charge_card
from tests.helpers import CART


@pytest.fixture
def quotes() -> dict[UUID, Quote]:
    return {CART: Quote(Decimal("70.00"), "USD")}


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(
        database_url=database_url,
        secret_key=SecretStr("local-test-secret-for-signing-cookies"),
        mock_totals_json=None,
        session_cookie_secure=False,
    )


@pytest.fixture
def build_app(
    settings: Settings, quotes: dict[UUID, Quote]
) -> Iterator[Callable[[ChargeCard], Flask]]:
    engines: list[Engine] = []

    def build(charge: ChargeCard) -> Flask:
        app = create_app(settings, quote_for=quotes.get, charge=charge)
        app.config["TESTING"] = True
        engines.append(app.extensions["payments_engine"])
        return app

    yield build
    for engine in engines:
        engine.dispose()


@pytest.fixture
def app(build_app: Callable[[ChargeCard], Flask]) -> Flask:
    return build_app(charge_card)

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import make_url


@pytest.fixture(scope="session")
def database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.fail("Set TEST_DATABASE_URL to a disposable PostgreSQL database ending in _test")
    parsed = make_url(url)
    if parsed.get_backend_name() != "postgresql" or not (parsed.database or "").endswith("_test"):
        pytest.fail("Set TEST_DATABASE_URL to a disposable PostgreSQL database ending in _test")
    return url


@pytest.fixture(scope="session")
def engine(database_url: str) -> Iterator[Engine]:
    with pytest.MonkeyPatch.context() as variables:
        variables.setenv("DATABASE_URL", database_url)
        command.upgrade(Config("alembic.ini"), "head")
    engine = create_engine(database_url)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def seeded_engine(engine: Engine) -> Engine:
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "TRUNCATE payments, cart_items, user_payment_methods, carts, products, users"
        )
        connection.exec_driver_sql(Path("scripts/seed.sql").read_text())
    return engine

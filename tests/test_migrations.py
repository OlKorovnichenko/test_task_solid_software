from io import StringIO
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine

from tests.conftest import ROOT
from tests.helpers import execute, scalar


def test_payment_constraint_upgrade_preserves_existing_attempt(
    seeded_engine: Engine,
    migration_config: Config,
    database_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    command.downgrade(migration_config, "002")
    try:
        assert scalar(seeded_engine, "SELECT version_num FROM alembic_version") == "002"
        execute(
            seeded_engine,
            """
            INSERT INTO payments (user_id, cart_id, payment_method_id, idempotency_key,
                                  amount, currency, status, failure_code)
            SELECT carts.user_id, carts.id, user_payment_methods.id,
                   'legacy', 70, 'USD', 'failed', ' '
            FROM carts JOIN user_payment_methods ON user_payment_methods.user_id = carts.user_id
        """,
        )
    finally:
        command.upgrade(migration_config, "head")
    assert scalar(seeded_engine, "SELECT version_num FROM alembic_version") == "004"
    assert scalar(seeded_engine, "SELECT failure_code FROM payments") == "unknown_failure"
    command.check(migration_config)


def test_offline_migration_without_database_url(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.chdir(tmp_path)
    output = StringIO()
    config = Config(str(ROOT / "alembic.ini"), output_buffer=output)
    command.upgrade(config, "001:head", sql=True)

    assert "CREATE TABLE payments" in output.getvalue()
    assert "amount < 10000000000" in output.getvalue()
    assert "provider_reference ~ '[^[:space:]]'" in output.getvalue()


def test_seed_can_be_reapplied_to_cart_items_with_legacy_ids(seeded_engine: Engine) -> None:
    execute(seeded_engine, "UPDATE cart_items SET id = gen_random_uuid()")
    execute(seeded_engine, (ROOT / "scripts/seed.sql").read_text(encoding="utf-8"))

    assert scalar(seeded_engine, "SELECT count(*) FROM cart_items") == 2
    assert scalar(seeded_engine, "SELECT count(*) FROM users") == 2

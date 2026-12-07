from alembic import context
from pydantic import ValidationError
from sqlalchemy import create_engine, pool

from app.config import DatabaseSettings
from app.models import Base

if context.is_offline_mode():
    url: str | None
    try:
        url = DatabaseSettings().database_url
    except ValidationError as exc:
        if exc.errors()[0]["type"] != "missing":
            raise
        url = None
    context.configure(
        url=url, dialect_name="postgresql", target_metadata=Base.metadata, literal_binds=True
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(DatabaseSettings().database_url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()

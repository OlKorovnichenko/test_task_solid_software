from uuid import UUID

from sqlalchemy import Engine

from app.services.cart_total import DEMO_CART_ID

ALICE = UUID("11111111-1111-1111-1111-111111111111")
BOB = UUID("22222222-2222-2222-2222-222222222222")
CART = DEMO_CART_ID
METHOD = UUID("11111111-2222-3333-4444-555555555555")


def scalar(engine: Engine, query: str) -> object:
    with engine.connect() as connection:
        return connection.exec_driver_sql(query).scalar_one()


def execute(engine: Engine, command: str) -> None:
    with engine.begin() as connection:
        connection.exec_driver_sql(command)

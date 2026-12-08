import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import UUID

from flask import current_app
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.repositories.cart import CartRepository
from app.repositories.payment import PaymentRepository
from app.repositories.payment_method import PaymentMethodRepository
from app.repositories.user import UserRepository
from app.services.cart_total import Quote
from app.services.payment_provider import ChargeCard
from app.services.payment_service import PaymentService

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PaymentDependencies:
    engine: Engine
    sessions: sessionmaker[Session]
    quote_for: Callable[[UUID], Quote | None]
    charge: ChargeCard


@contextmanager
def get_payment_service() -> Iterator[PaymentService]:
    dependencies: PaymentDependencies = current_app.extensions["payment_dependencies"]
    with dependencies.sessions() as session:

        @contextmanager
        def try_payment_lock(payment_id: UUID) -> Iterator[bool]:
            params = {"key": f"payment:{payment_id}"}
            with dependencies.engine.connect() as connection:
                try:
                    acquired = bool(
                        connection.scalar(
                            text("SELECT pg_try_advisory_lock(hashtextextended(:key, 0))"), params
                        )
                    )
                    connection.commit()
                except SQLAlchemyError:
                    connection.invalidate()
                    raise

                if not acquired:
                    yield False
                    return

                original_bind = session.bind
                session.bind = connection
                try:
                    yield True
                finally:
                    session.bind = original_bind
                    if not connection.invalidated:
                        try:
                            connection.execute(
                                text("SELECT pg_advisory_unlock(hashtextextended(:key, 0))"), params
                            )
                            connection.commit()
                        except SQLAlchemyError:
                            connection.invalidate()
                            logger.warning(
                                "Could not release advisory lock explicitly. "
                                "Connection invalidated. payment_id=%s",
                                payment_id,
                                exc_info=True,
                            )

        yield PaymentService(
            PaymentRepository(session),
            CartRepository(session),
            PaymentMethodRepository(session),
            UserRepository(session),
            dependencies.quote_for,
            dependencies.charge,
            transaction=session.begin,
            try_payment_lock=try_payment_lock,
        )

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import UUID

from flask import current_app
from punq import Container
from sqlalchemy.orm import Session, sessionmaker

from app.repositories.base import (
    BaseCartRepository,
    BasePaymentMethodRepository,
    BasePaymentRepository,
    BaseUserRepository,
)
from app.repositories.cart import CartRepository
from app.repositories.payment import PaymentRepository
from app.repositories.payment_method import PaymentMethodRepository
from app.repositories.user import UserRepository
from app.services.base import BasePaymentService
from app.services.cart_total import Quote
from app.services.payment_provider import ChargeCard
from app.services.payment_service import PaymentService


@dataclass(frozen=True)
class PaymentDependencies:
    sessions: sessionmaker[Session]
    quote_for: Callable[[UUID], Quote | None]
    charge: ChargeCard


@contextmanager
def get_payment_service() -> Iterator[BasePaymentService]:
    dependencies: PaymentDependencies = current_app.extensions["payment_dependencies"]
    with dependencies.sessions() as session:
        container = Container()
        container.register(Session, instance=session)
        container.register(BasePaymentRepository, PaymentRepository)
        container.register(BaseCartRepository, CartRepository)
        container.register(BasePaymentMethodRepository, PaymentMethodRepository)
        container.register(BaseUserRepository, UserRepository)
        container.register(
            BasePaymentService,
            PaymentService,
            quote_for=dependencies.quote_for,
            charge_card=dependencies.charge,
        )
        yield container.resolve(BasePaymentService)

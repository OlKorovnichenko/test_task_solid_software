import json
import re
from collections.abc import Callable
from uuid import UUID

from werkzeug.exceptions import (
    BadRequest,
    Conflict,
    HTTPException,
    NotFound,
    ServiceUnavailable,
    Unauthorized,
)
from werkzeug.wrappers import Response

from app.models import Cart, Payment
from app.repositories.base import (
    BaseCartRepository,
    BasePaymentMethodRepository,
    BasePaymentRepository,
    BaseUserRepository,
)
from app.schemas.payment import PaymentReceipt
from app.services.base import BasePaymentService
from app.services.cart_total import Quote
from app.services.payment_provider import ChargeCard


class PaymentService(BasePaymentService):
    def __init__(
        self,
        payments: BasePaymentRepository,
        carts: BaseCartRepository,
        payment_methods: BasePaymentMethodRepository,
        users: BaseUserRepository,
        quote_for: Callable[[UUID], Quote | None],
        charge_card: ChargeCard,
    ) -> None:
        self._payments = payments
        self._carts = carts
        self._payment_methods = payment_methods
        self._users = users
        self._quote_for = quote_for
        self._charge_card = charge_card

    def pay(self, identity: object, cart_id: UUID, key: str, body: bytes) -> PaymentReceipt:
        user_id = self._parse_user_id(identity)
        if re.fullmatch(r"[A-Za-z0-9_-]{1,128}", key) is None:
            raise BadRequest(
                description=(
                    "Idempotency-Key must contain 1-128 ASCII letters, digits, "
                    "underscores or hyphens."
                )
            )
        if body:
            raise BadRequest(description="This endpoint does not accept a body.")

        payment = self._reserve(user_id, cart_id, key)
        if payment.status == "pending":
            payment = self._charge(payment)
        if payment.status == "failed":
            raise HTTPException(
                response=Response(
                    json.dumps({"detail": "The card was declined. Use a new key to try again."}),
                    status=402,
                    mimetype="application/json",
                )
            )
        return PaymentReceipt.model_validate(payment)

    @staticmethod
    def _parse_user_id(identity: object) -> UUID:
        if not isinstance(identity, str):
            raise Unauthorized(description="An authenticated session is required.")
        try:
            return UUID(identity)
        except ValueError as exc:
            raise Unauthorized(description="The session contains an invalid user ID.") from exc

    def _reserve(self, user_id: UUID, cart_id: UUID, key: str) -> Payment:
        with self._payments.transaction():
            if self._users.get(user_id) is None:
                raise Unauthorized(description="The authenticated user does not exist.")

            cart = self._carts.find_owned(cart_id, user_id)
            if cart is None:
                raise NotFound(description="The cart was not found.")

            payment = self._payments.find_by_key(user_id, key)
            if payment is None:
                payment = self._create_payment(cart, key)
                if payment is not None:
                    return payment
                payment = self._payments.find_by_key(user_id, key)

            if payment is None:
                raise Conflict(
                    description="A payment already exists. Retry its original idempotency key."
                )
            if payment.cart_id != cart_id:
                raise Conflict(
                    description="This idempotency key was already used for another cart."
                )
            return payment

    def _create_payment(self, cart: Cart, key: str) -> Payment | None:
        if cart.status != "active":
            raise Conflict(description="The cart is not active.")
        if not self._carts.has_items(cart.id):
            raise Conflict(description="The cart is empty.")
        method_ids = self._payment_methods.find_default_ids(cart.user_id)
        if len(method_ids) != 1:
            raise Conflict(description="Exactly one default payment method is required.")
        quote = self._quote_for(cart.id)
        if quote is None:
            raise ServiceUnavailable(
                description="No payment quote is available for this cart.", retry_after=1
            )
        if not quote.is_valid():
            raise ServiceUnavailable(
                description="The total service returned an invalid quote.", retry_after=1
            )
        return self._payments.create(
            user_id=cart.user_id,
            cart_id=cart.id,
            method_id=method_ids[0],
            key=key,
            amount=quote.amount,
            currency=quote.currency,
        )

    def _charge(self, payment: Payment) -> Payment:
        with self._payments.transaction():
            token = self._payment_methods.get_token(payment.payment_method_id)

        quote = Quote(payment.amount, payment.currency)
        try:
            reference = self._charge_card(token, quote, payment.id)
        except TimeoutError as exc:
            raise ServiceUnavailable(
                description="Payment provider is unavailable. Retry the same key.", retry_after=1
            ) from exc

        if reference is not None and not reference.strip():
            raise ServiceUnavailable(
                description="The payment provider returned no reference. Retry the same key.",
                retry_after=1,
            )
        return self._record_outcome(payment, reference)

    def _record_outcome(self, payment: Payment, reference: str | None) -> Payment:
        declined = reference is None
        with self._payments.transaction():
            result = self._payments.record_outcome(
                payment.id,
                status="failed" if declined else "succeeded",
                provider_reference=reference,
                failure_code="card_declined" if declined else None,
            )
            if result is None:
                return self._payments.get(payment.id)
            if not declined:
                self._carts.mark_checked_out(payment.cart_id)
            return result

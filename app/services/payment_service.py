import logging
from collections.abc import Callable
from contextlib import AbstractContextManager
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError

from app.models import Payment
from app.repositories.base import (
    BaseCartRepository,
    BasePaymentMethodRepository,
    BasePaymentRepository,
    BaseUserRepository,
)
from app.schemas.payment import PaymentReceipt
from app.services.cart_total import Quote
from app.services.errors import (
    CartNotFoundError,
    PaymentConflictError,
    PaymentDeclinedError,
    PaymentUnavailableError,
    UnknownUserError,
)
from app.services.payment_provider import (
    ChargeCard,
    ChargeDeclined,
    ChargeOutcome,
    ChargeSucceeded,
    ProviderUnavailableError,
)

logger = logging.getLogger(__name__)


def _log_payment(
    level: int,
    event: str,
    *,
    user_id: UUID,
    cart_id: UUID,
    payment: Payment | None = None,
) -> None:
    context = {
        "payment_id": str(payment.id) if payment is not None else None,
        "cart_id": str(cart_id),
        "user_id": str(user_id),
        "status": payment.status if payment is not None else None,
    }
    logger.log(
        level,
        "%s payment_id=%s cart_id=%s user_id=%s status=%s",
        event,
        context["payment_id"],
        context["cart_id"],
        context["user_id"],
        context["status"],
        extra=context,
    )


class PaymentService:
    def __init__(
        self,
        payments: BasePaymentRepository,
        carts: BaseCartRepository,
        payment_methods: BasePaymentMethodRepository,
        users: BaseUserRepository,
        quote_for: Callable[[UUID], Quote | None],
        charge_card: ChargeCard,
        *,
        transaction: Callable[[], AbstractContextManager[object]],
        try_payment_lock: Callable[[UUID], AbstractContextManager[bool]],
    ) -> None:
        self._payments = payments
        self._carts = carts
        self._payment_methods = payment_methods
        self._users = users
        self._quote_for = quote_for
        self._charge_card = charge_card
        self._transaction = transaction
        self._try_payment_lock = try_payment_lock

    def pay(self, user_id: UUID, cart_id: UUID, key: str) -> PaymentReceipt:
        payment = None
        try:
            payment = self._reserve(user_id, cart_id, key)
            if payment.status == "pending":
                payment = self._charge(payment)
        except SQLAlchemyError:
            _log_payment(
                logging.ERROR,
                "Payment database operation failed",
                user_id=user_id,
                cart_id=cart_id,
                payment=payment,
            )
            raise

        receipt = PaymentReceipt.model_validate(payment)
        if payment.status == "failed":
            raise PaymentDeclinedError(receipt)
        return receipt

    def _reserve(self, user_id: UUID, cart_id: UUID, key: str) -> Payment:
        with self._transaction():
            checkout = self._check_checkout(user_id, cart_id, key)
        if isinstance(checkout, Payment):
            return checkout

        quote = self._get_quote(user_id, cart_id)

        with self._transaction():
            checkout = self._check_checkout(user_id, cart_id, key, lock=True)
            if isinstance(checkout, Payment):
                return checkout
            payment = self._payments.create(
                user_id=user_id,
                cart_id=cart_id,
                method_id=checkout,
                key=key,
                amount=quote.amount,
                currency=quote.currency,
            )
            if payment is None:
                existing = self._find_attempt(user_id, cart_id, key)
                if existing is not None:
                    return existing
                raise PaymentConflictError(
                    "A payment already exists. Retry its original idempotency key."
                )
        _log_payment(
            logging.INFO, "Payment reserved", user_id=user_id, cart_id=cart_id, payment=payment
        )
        return payment

    def _check_checkout(
        self, user_id: UUID, cart_id: UUID, key: str, *, lock: bool = False
    ) -> Payment | UUID:
        if self._users.get(user_id) is None:
            raise UnknownUserError("The authenticated user does not exist.")
        cart = self._carts.find_owned(cart_id, user_id, lock=lock)
        if cart is None:
            raise CartNotFoundError("The cart was not found.")

        payment = self._find_attempt(user_id, cart_id, key)
        if payment is not None:
            return payment
        if cart.status != "active":
            raise PaymentConflictError("The cart is not active.")
        if self._payments.has_open_or_paid(cart_id):
            raise PaymentConflictError(
                "A payment already exists. Retry its original idempotency key."
            )
        if not self._carts.has_items(cart_id, lock=lock):
            raise PaymentConflictError("The cart is empty.")
        methods = self._payment_methods.find_default_ids(user_id)
        if len(methods) != 1:
            raise PaymentConflictError("Exactly one default payment method is required.")
        self._get_token(methods[0])
        return methods[0]

    def _find_attempt(self, user_id: UUID, cart_id: UUID, key: str) -> Payment | None:
        payment = self._payments.find_by_key(user_id, key)
        if payment is not None and payment.cart_id != cart_id:
            raise PaymentConflictError("This idempotency key was already used for another cart.")
        return payment

    def _get_quote(self, user_id: UUID, cart_id: UUID) -> Quote:
        try:
            quote = self._quote_for(cart_id)
        except OSError as exc:
            _log_payment(
                logging.WARNING, "Total service unavailable", user_id=user_id, cart_id=cart_id
            )
            raise PaymentUnavailableError(
                "The total service is unavailable. Retry the same key."
            ) from exc
        if quote is None or not quote.is_valid():
            _log_payment(
                logging.WARNING,
                "Total service returned no usable quote",
                user_id=user_id,
                cart_id=cart_id,
            )
            if quote is None:
                raise PaymentUnavailableError("No payment quote is available for this cart.")
            raise PaymentUnavailableError("The total service returned an invalid quote.")
        return quote

    def _get_token(self, method_id: UUID) -> str:
        token = self._payment_methods.get_token(method_id)
        if not token.strip():
            raise PaymentConflictError("The saved payment method has an invalid provider token.")
        return token

    def _charge(self, payment: Payment) -> Payment:
        with self._try_payment_lock(payment.id) as acquired:
            if not acquired:
                raise PaymentConflictError(
                    "Payment is currently in progress. Retry shortly with the same key."
                )
            with self._transaction():
                payment = self._payments.get(payment.id)
                if payment.status != "pending":
                    return payment
                token = self._get_token(payment.payment_method_id)
            outcome = self._get_charge_outcome(payment, token)
            return self._record_outcome(payment, outcome)

    def _get_charge_outcome(self, payment: Payment, token: str) -> ChargeOutcome:
        try:
            outcome = self._charge_card(token, Quote(payment.amount, payment.currency), payment.id)
        except (OSError, ProviderUnavailableError) as exc:
            _log_payment(
                logging.WARNING,
                "Payment provider unavailable",
                user_id=payment.user_id,
                cart_id=payment.cart_id,
                payment=payment,
            )
            raise PaymentUnavailableError(
                "Payment provider is unavailable. Retry the same key."
            ) from exc

        if isinstance(outcome, ChargeSucceeded) and isinstance(outcome.reference, str):
            reference = outcome.reference.strip()
            if reference:
                return ChargeSucceeded(reference)
        if isinstance(outcome, ChargeDeclined) and isinstance(outcome.code, str):
            code = outcome.code.strip()
            if code:
                return ChargeDeclined(code)
        _log_payment(
            logging.WARNING,
            "Payment provider returned an invalid outcome",
            user_id=payment.user_id,
            cart_id=payment.cart_id,
            payment=payment,
        )
        raise PaymentUnavailableError(
            "The payment provider returned an invalid outcome. Retry the same key."
        )

    def _record_outcome(self, payment: Payment, outcome: ChargeOutcome) -> Payment:
        if isinstance(outcome, ChargeDeclined):
            status, reference, failure_code = "failed", None, outcome.code
        else:
            status, reference, failure_code = "succeeded", outcome.reference, None
        with self._transaction():
            result = self._payments.record_outcome(
                payment.id,
                status=status,
                provider_reference=reference,
                failure_code=failure_code,
            )
            if result is None:
                return self._payments.get(payment.id)
            needs_reconciliation = status == "succeeded" and not self._carts.mark_checked_out(
                payment.cart_id
            )

        _log_payment(
            logging.INFO,
            "Payment declined" if status == "failed" else "Payment succeeded",
            user_id=result.user_id,
            cart_id=result.cart_id,
            payment=result,
        )
        if needs_reconciliation:
            _log_payment(
                logging.CRITICAL,
                "Payment succeeded for an inactive cart. Reconciliation required",
                user_id=result.user_id,
                cart_id=result.cart_id,
                payment=result,
            )
        return result

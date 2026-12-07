from app.schemas.payment import PaymentReceipt


class PaymentError(Exception):
    pass


class UnknownUserError(PaymentError):
    pass


class CartNotFoundError(PaymentError):
    pass


class PaymentConflictError(PaymentError):
    pass


class PaymentUnavailableError(PaymentError):
    pass


class PaymentDeclinedError(PaymentError):
    def __init__(self, receipt: PaymentReceipt) -> None:
        super().__init__("The card was declined. Use a new key to try again.")
        self.receipt = receipt

import logging
from collections.abc import Callable
from uuid import UUID

from flask import Flask, Response, jsonify
from flask.logging import default_handler
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from werkzeug.exceptions import HTTPException
from werkzeug.wrappers import Response as WerkzeugResponse

from app.config import Settings
from app.dependencies import PaymentDependencies
from app.routers.payments import router
from app.services.cart_total import Quote, load_quotes
from app.services.errors import (
    CartNotFoundError,
    PaymentConflictError,
    PaymentDeclinedError,
    PaymentError,
    PaymentUnavailableError,
    UnknownUserError,
)
from app.services.payment_provider import ChargeCard, charge_card

logger = logging.getLogger(__name__)
PAYMENT_ERROR_STATUS: dict[type[PaymentError], int] = {
    UnknownUserError: 401,
    CartNotFoundError: 404,
    PaymentConflictError: 409,
    PaymentDeclinedError: 402,
    PaymentUnavailableError: 503,
}


def create_app(
    settings: Settings | None = None,
    *,
    quote_for: Callable[[UUID], Quote | None] | None = None,
    charge: ChargeCard = charge_card,
) -> Flask:
    app = Flask(__name__)
    app_logger = logging.getLogger("app")
    if not app_logger.hasHandlers():
        app_logger.addHandler(default_handler)
        app_logger.setLevel(logging.INFO)
    settings = settings or Settings()
    app.config.from_mapping(
        SECRET_KEY=settings.secret_key.get_secret_value(),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_SECURE=settings.session_cookie_secure,
        MAX_CONTENT_LENGTH=1024,
    )

    quotes = load_quotes(settings.mock_totals_json)
    if quote_for is None:
        quote_for = quotes.get
    engine = create_engine(settings.database_url, pool_pre_ping=True, hide_parameters=True)
    app.extensions["payments_engine"] = engine
    sessions = sessionmaker(engine, expire_on_commit=False)
    app.extensions["payment_dependencies"] = PaymentDependencies(
        engine, sessions, quote_for, charge
    )
    app.register_blueprint(router)

    @app.errorhandler(HTTPException)
    def http_error(error: HTTPException) -> WerkzeugResponse:
        response = error.get_response()
        detail = error.name if error.code == 500 else error.description
        response.set_data(app.json.dumps({"detail": detail}))
        response.mimetype = "application/json"
        return response

    @app.errorhandler(PaymentError)
    def payment_error(error: PaymentError) -> Response:
        payload: dict[str, object] = {"detail": str(error)}
        if isinstance(error, PaymentDeclinedError):
            payload.update(error.receipt.model_dump(mode="json"))
        response = jsonify(payload)
        response.status_code = PAYMENT_ERROR_STATUS[type(error)]
        if isinstance(error, PaymentUnavailableError):
            response.headers["Retry-After"] = "1"
        return response

    @app.errorhandler(Exception)
    def unexpected_error(error: Exception) -> tuple[Response, int]:
        logger.exception("Unexpected application error type=%s", type(error).__name__)
        return jsonify(detail="Internal Server Error"), 500

    @app.after_request
    def prevent_caching(response: Response) -> Response:
        response.headers["Cache-Control"] = "no-store"
        return response

    return app

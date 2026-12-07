import re
from uuid import UUID

from flask import Blueprint, Response, jsonify, request, session
from werkzeug.exceptions import BadRequest, Unauthorized

from app.dependencies import get_payment_service

router = Blueprint("payments", __name__)


@router.post("/carts/<uuid:cart_id>/payments")
def pay(cart_id: UUID) -> tuple[Response, int]:
    identity = session.get("user_id")
    if not isinstance(identity, str):
        raise Unauthorized(description="An authenticated session is required.")
    try:
        user_id = UUID(identity)
    except ValueError as exc:
        raise Unauthorized(description="The session contains an invalid user ID.") from exc

    key = request.headers.get("Idempotency-Key", "")
    if re.fullmatch(r"[A-Za-z0-9_-]{1,128}", key) is None:
        raise BadRequest(
            description="Idempotency-Key must contain 1-128 ASCII letters, digits, "
            "underscores or hyphens."
        )
    if request.get_data():
        raise BadRequest(description="This endpoint does not accept a body.")

    with get_payment_service() as service:
        result = service.pay(user_id, cart_id, key)
    return jsonify(result.model_dump(mode="json")), 201

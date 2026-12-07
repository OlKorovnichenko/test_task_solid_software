from uuid import UUID

from flask import Blueprint, Response, jsonify, request, session

from app.dependencies import get_payment_service

router = Blueprint("payments", __name__)


@router.post("/carts/<uuid:cart_id>/payments")
def pay(cart_id: UUID) -> tuple[Response, int]:
    with get_payment_service() as service:
        result = service.pay(
            session.get("user_id"),
            cart_id,
            request.headers.get("Idempotency-Key", ""),
            request.get_data(),
        )
    return jsonify(result.model_dump(mode="json")), 201

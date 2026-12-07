import pytest
from sqlalchemy import inspect

from app.models import Cart, CartItem, Payment, PaymentMethod, TimestampedModel, User


@pytest.mark.parametrize(
    "model, tracks_updates",
    [(Cart, True), (Payment, True), (User, True), (CartItem, False), (PaymentMethod, False)],
)
def test_every_model_uses_the_same_base_with_its_existing_timestamp_columns(
    model: type[TimestampedModel], tracks_updates: bool
) -> None:
    assert model.__bases__ == (TimestampedModel,)

    columns = inspect(model).columns
    created_at = columns["created_at"]
    assert created_at.server_default is not None
    assert not created_at.nullable
    assert ("updated_at" in columns) is tracks_updates
    if tracks_updates:
        updated_at = columns["updated_at"]
        assert updated_at.server_default is not None
        assert updated_at.onupdate is not None
        assert not updated_at.nullable

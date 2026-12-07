from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_serializer


class PaymentReceipt(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    cart_id: UUID
    amount: Decimal
    currency: str
    status: str
    failure_code: str | None

    @field_serializer("amount")
    def format_amount(self, amount: Decimal) -> str:
        return format(amount, ".2f")

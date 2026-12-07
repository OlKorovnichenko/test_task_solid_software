import sqlalchemy as sa
from alembic import op

revision = "002"
down_revision = "001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "payments",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("cart_id", sa.Uuid(), sa.ForeignKey("carts.id"), nullable=False),
        sa.Column(
            "payment_method_id",
            sa.Uuid(),
            sa.ForeignKey("user_payment_methods.id"),
            nullable=False,
        ),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="pending"),
        sa.Column("provider_reference", sa.Text(), unique=True),
        sa.Column("failure_code", sa.Text()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("user_id", "idempotency_key", name="uq_payments_user_key"),
        sa.CheckConstraint("amount > 0 AND amount <> 'NaN'::numeric", name="payments_amount_check"),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name="payments_currency_check"),
        sa.CheckConstraint(
            "status IN ('pending', 'succeeded', 'failed')", name="payments_status_check"
        ),
        sa.CheckConstraint("idempotency_key ~ '^[A-Za-z0-9_-]{1,128}$'", name="ck_payments_key"),
        sa.CheckConstraint(
            """
            (status = 'pending' AND provider_reference IS NULL AND failure_code IS NULL) OR
            (status = 'succeeded' AND length(trim(provider_reference)) > 0
                AND provider_reference IS NOT NULL AND failure_code IS NULL) OR
            (status = 'failed' AND provider_reference IS NULL AND failure_code IS NOT NULL)
            """,
            name="ck_payments_outcome",
        ),
    )
    op.create_index(
        "uq_payments_cart_open_or_paid",
        "payments",
        ["cart_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('pending', 'succeeded')"),
    )
    op.create_index("idx_payments_cart", "payments", ["cart_id"])
    op.create_index("idx_payments_method", "payments", ["payment_method_id"])


def downgrade() -> None:
    op.drop_table("payments")

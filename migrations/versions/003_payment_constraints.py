from alembic import op

revision = "003"
down_revision = "002"
branch_labels = None
depends_on = None

OUTCOME = """
    (status = 'pending' AND provider_reference IS NULL AND failure_code IS NULL) OR
    (status = 'succeeded' AND length(trim(provider_reference)) > 0
        AND provider_reference IS NOT NULL AND failure_code IS NULL) OR
    (status = 'failed' AND provider_reference IS NULL AND failure_code IS NOT NULL{failed_check})
"""


def _replace_checks(amount: str, failed_check: str = "") -> None:
    op.drop_constraint("payments_amount_check", "payments", type_="check")
    op.create_check_constraint("payments_amount_check", "payments", amount)
    op.drop_constraint("ck_payments_outcome", "payments", type_="check")
    op.create_check_constraint(
        "ck_payments_outcome", "payments", OUTCOME.format(failed_check=failed_check)
    )


def upgrade() -> None:
    op.execute("""
        UPDATE payments SET failure_code = 'unknown_failure'
        WHERE status = 'failed' AND failure_code !~ '[^[:space:]]'
    """)
    _replace_checks(
        "amount > 0 AND amount < 10000000000", "\n        AND failure_code ~ '[^[:space:]]'"
    )


def downgrade() -> None:
    _replace_checks("amount > 0 AND amount <> 'NaN'::numeric")

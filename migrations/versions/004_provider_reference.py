from alembic import op

revision = "004"
down_revision = "003"
branch_labels = None
depends_on = None

OUTCOME = """
    (status = 'pending' AND provider_reference IS NULL AND failure_code IS NULL) OR
    (status = 'succeeded' AND {reference_check}
        AND provider_reference IS NOT NULL AND failure_code IS NULL) OR
    (status = 'failed' AND provider_reference IS NULL AND failure_code IS NOT NULL
        AND failure_code ~ '[^[:space:]]')
"""


def _replace_outcome_check(reference_check: str) -> None:
    op.drop_constraint("ck_payments_outcome", "payments", type_="check")
    op.create_check_constraint(
        "ck_payments_outcome", "payments", OUTCOME.format(reference_check=reference_check)
    )


def upgrade() -> None:
    _replace_outcome_check("provider_reference ~ '[^[:space:]]'")


def downgrade() -> None:
    _replace_outcome_check("length(trim(provider_reference)) > 0")

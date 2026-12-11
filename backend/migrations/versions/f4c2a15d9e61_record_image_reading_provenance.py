"""Record which reading path and OCR status produced each answer."""

import sqlalchemy as sa
from alembic import op

revision = "f4c2a15d9e61"
down_revision = "d2f40f63a1b8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "submission_answers",
        sa.Column("suggestion_source", sa.String(length=24), nullable=True),
    )
    op.add_column(
        "submission_answers",
        sa.Column("ocr_was_run", sa.Boolean(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("submission_answers", "ocr_was_run")
    op.drop_column("submission_answers", "suggestion_source")

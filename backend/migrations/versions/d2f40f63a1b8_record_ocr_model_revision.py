"""Record the OCR model revision used for each answer reading."""

import sqlalchemy as sa
from alembic import op

revision = "d2f40f63a1b8"
down_revision = "c84db9a1736f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "submission_answers",
        sa.Column("ocr_model_version", sa.String(length=120), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("submission_answers", "ocr_model_version")

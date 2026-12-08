"""Record the exact YOLO checkpoints used for each answer reading."""

import sqlalchemy as sa
from alembic import op

revision = "b71941e25a6c"
down_revision = "8b0e29ad45f1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "submission_answers",
        sa.Column("model_version", sa.String(length=140), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("submission_answers", "model_version")

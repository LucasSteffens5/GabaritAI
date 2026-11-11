"""Add final grades and manual review decisions.

Revision ID: 8b0e29ad45f1
Revises: 3d4a8c2f1b90
Create Date: 2026-11-11
"""

import sqlalchemy as sa
from alembic import op

revision = "8b0e29ad45f1"
down_revision = "3d4a8c2f1b90"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("submissions", sa.Column("final_grade", sa.Numeric(4, 2), nullable=True))
    op.execute(
        "CREATE TRIGGER ck_submission_final_grade_range_insert "
        "BEFORE INSERT ON submissions WHEN NEW.final_grade IS NOT NULL "
        "AND (NEW.final_grade < 0 OR NEW.final_grade > 10) "
        "BEGIN SELECT RAISE(ABORT, 'final_grade must be between 0 and 10'); END"
    )
    op.execute(
        "CREATE TRIGGER ck_submission_final_grade_range_update "
        "BEFORE UPDATE OF final_grade ON submissions WHEN NEW.final_grade IS NOT NULL "
        "AND (NEW.final_grade < 0 OR NEW.final_grade > 10) "
        "BEGIN SELECT RAISE(ABORT, 'final_grade must be between 0 and 10'); END"
    )

    with op.batch_alter_table("submission_answers") as batch_op:
        batch_op.alter_column(
            "manual_override",
            existing_type=sa.String(length=1),
            type_=sa.String(length=8),
            existing_nullable=True,
        )


def downgrade() -> None:
    with op.batch_alter_table("submission_answers") as batch_op:
        batch_op.alter_column(
            "manual_override",
            existing_type=sa.String(length=8),
            type_=sa.String(length=1),
            existing_nullable=True,
        )

    op.execute("DROP TRIGGER ck_submission_final_grade_range_update")
    op.execute("DROP TRIGGER ck_submission_final_grade_range_insert")
    op.drop_column("submissions", "final_grade")

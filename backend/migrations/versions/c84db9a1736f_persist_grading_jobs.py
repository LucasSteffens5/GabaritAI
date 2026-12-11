"""Persist grading requests so batches can resume after a restart."""

import sqlalchemy as sa
from alembic import op

revision = "c84db9a1736f"
down_revision = "b71941e25a6c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "grading_jobs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("exam_id", sa.String(length=36), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("processed_count", sa.Integer(), nullable=False),
        sa.Column("graded_count", sa.Integer(), nullable=False),
        sa.Column("needs_review_count", sa.Integer(), nullable=False),
        sa.Column("pending_submission_count", sa.Integer(), nullable=False),
        sa.Column("pending_question_count", sa.Integer(), nullable=False),
        sa.Column("error_message", sa.String(length=300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'FAILED')",
            name="ck_grading_job_status",
        ),
        sa.CheckConstraint("processed_count >= 0", name="ck_grading_job_processed_nonnegative"),
        sa.CheckConstraint("graded_count >= 0", name="ck_grading_job_graded_nonnegative"),
        sa.CheckConstraint("needs_review_count >= 0", name="ck_grading_job_review_nonnegative"),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_grading_jobs_status_created", "grading_jobs", ["status", "created_at", "id"]
    )


def downgrade() -> None:
    op.drop_index("ix_grading_jobs_status_created", table_name="grading_jobs")
    op.drop_table("grading_jobs")

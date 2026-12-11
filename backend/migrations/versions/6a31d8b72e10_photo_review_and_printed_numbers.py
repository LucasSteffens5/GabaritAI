"""Store printed question numbers, image revisions and manual gate decisions."""

import sqlalchemy as sa
from alembic import op

revision = "6a31d8b72e10"
down_revision = "f4c2a15d9e61"
branch_labels = None
depends_on = None


def _create_sqlite_validation_triggers() -> None:
    op.execute(
        "CREATE TRIGGER ck_exam_questions_printed_number_insert "
        "BEFORE INSERT ON exam_questions "
        "WHEN NEW.printed_number IS NULL OR NEW.printed_number <= 0 "
        "BEGIN SELECT RAISE(ABORT, 'printed_number must be positive'); END"
    )
    op.execute(
        "CREATE TRIGGER ck_exam_questions_printed_number_update "
        "BEFORE UPDATE OF printed_number ON exam_questions "
        "WHEN NEW.printed_number IS NULL OR NEW.printed_number <= 0 "
        "BEGIN SELECT RAISE(ABORT, 'printed_number must be positive'); END"
    )
    op.execute(
        "CREATE TRIGGER ck_submissions_image_revision_insert "
        "BEFORE INSERT ON submissions "
        "WHEN NEW.image_revision <= 0 "
        "BEGIN SELECT RAISE(ABORT, 'image_revision must be positive'); END"
    )
    op.execute(
        "CREATE TRIGGER ck_submissions_image_revision_update "
        "BEFORE UPDATE OF image_revision ON submissions "
        "WHEN NEW.image_revision <= 0 "
        "BEGIN SELECT RAISE(ABORT, 'image_revision must be positive'); END"
    )


def _drop_sqlite_validation_triggers() -> None:
    for name in (
        "ck_exam_questions_printed_number_insert",
        "ck_exam_questions_printed_number_update",
        "ck_submissions_image_revision_insert",
        "ck_submissions_image_revision_update",
    ):
        op.execute(f"DROP TRIGGER IF EXISTS {name}")


def upgrade() -> None:
    bind = op.get_bind()
    op.add_column("exam_questions", sa.Column("printed_number", sa.Integer(), nullable=True))
    op.execute("UPDATE exam_questions SET printed_number = question_number")
    op.create_index(
        "uq_exam_printed_number", "exam_questions", ["exam_id", "printed_number"], unique=True
    )

    op.add_column(
        "submissions",
        sa.Column("quality_override_reason", sa.String(length=500), nullable=True),
    )
    op.add_column(
        "submissions", sa.Column("quality_override_by", sa.String(length=120), nullable=True)
    )
    op.add_column(
        "submissions",
        sa.Column("quality_override_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "submissions",
        sa.Column("image_revision", sa.Integer(), server_default="1", nullable=False),
    )
    op.add_column(
        "submissions",
        sa.Column("coverage_complete", sa.Boolean(), server_default=sa.true(), nullable=False),
    )
    op.add_column(
        "submissions",
        sa.Column("detected_question_regions", sa.JSON(), server_default="[]", nullable=False),
    )

    op.add_column(
        "submission_answers",
        sa.Column("question_located", sa.Boolean(), server_default=sa.true(), nullable=False),
    )
    op.add_column(
        "submission_answers", sa.Column("detected_printed_number", sa.Integer(), nullable=True)
    )
    op.add_column("submission_answers", sa.Column("question_region", sa.JSON(), nullable=True))
    op.add_column(
        "submission_answers", sa.Column("question_region_id", sa.String(length=40), nullable=True)
    )

    if bind.dialect.name == "sqlite":
        _create_sqlite_validation_triggers()
    else:
        op.alter_column("exam_questions", "printed_number", nullable=False)
        op.create_check_constraint(
            "ck_printed_number_positive", "exam_questions", "printed_number > 0"
        )
        op.create_check_constraint(
            "ck_submission_image_revision_positive", "submissions", "image_revision > 0"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        _drop_sqlite_validation_triggers()
    else:
        op.drop_constraint("ck_submission_image_revision_positive", "submissions", type_="check")
        op.drop_constraint("ck_printed_number_positive", "exam_questions", type_="check")
        op.alter_column("exam_questions", "printed_number", nullable=True)

    op.drop_column("submission_answers", "question_region")
    op.drop_column("submission_answers", "question_region_id")
    op.drop_column("submission_answers", "detected_printed_number")
    op.drop_column("submission_answers", "question_located")
    op.drop_column("submissions", "coverage_complete")
    op.drop_column("submissions", "detected_question_regions")
    op.drop_column("submissions", "image_revision")
    op.drop_column("submissions", "quality_override_at")
    op.drop_column("submissions", "quality_override_by")
    op.drop_column("submissions", "quality_override_reason")
    op.drop_index("uq_exam_printed_number", table_name="exam_questions")
    op.drop_column("exam_questions", "printed_number")

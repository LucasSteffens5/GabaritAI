"""Complete question matrices for existing draft exams.

Revision ID: 3d4a8c2f1b90
Revises: ea69cfdfae2e
Create Date: 2026-11-11
"""

from uuid import uuid4

from alembic import op
from sqlalchemy import text

revision = "3d4a8c2f1b90"
down_revision = "ea69cfdfae2e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    exams = connection.execute(
        text("SELECT id, total_questions, default_options_count FROM exams WHERE status = 'DRAFT'")
    ).mappings()

    for exam in exams:
        existing_numbers = set(
            connection.execute(
                text("SELECT question_number FROM exam_questions WHERE exam_id = :exam_id"),
                {"exam_id": exam["id"]},
            ).scalars()
        )
        for question_number in range(1, exam["total_questions"] + 1):
            if question_number in existing_numbers:
                continue
            connection.execute(
                text(
                    "INSERT INTO exam_questions "
                    "(id, exam_id, question_number, options_count, answer_key, is_custom_options) "
                    "VALUES (:id, :exam_id, :question_number, :options_count, NULL, 0)"
                ),
                {
                    "id": str(uuid4()),
                    "exam_id": exam["id"],
                    "question_number": question_number,
                    "options_count": exam["default_options_count"],
                },
            )


def downgrade() -> None:
    # Generated rows cannot be distinguished safely from later user edits.
    pass

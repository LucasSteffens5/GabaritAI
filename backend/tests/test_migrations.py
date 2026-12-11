from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from gabaritai.config import get_settings
from gabaritai.database import make_engine


def test_migration_upgrade_downgrade_and_upgrade_again(tmp_path: Path, monkeypatch) -> None:
    database_url = f"sqlite:///{tmp_path / 'migration.db'}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    get_settings.cache_clear()
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))

    try:
        command.upgrade(config, "head")
        with make_engine(database_url).connect() as connection:
            schema = inspect(connection)
            assert set(schema.get_table_names()) == {
                "alembic_version",
                "exam_questions",
                "exams",
                "grading_jobs",
                "submission_answers",
                "submissions",
            }
            assert {column["name"] for column in schema.get_columns("submission_answers")} >= {
                "model_version",
                "ocr_model_version",
                "suggestion_source",
                "ocr_was_run",
                "question_located",
                "detected_printed_number",
                "question_region",
                "question_region_id",
            }
            assert {column["name"] for column in schema.get_columns("exam_questions")} >= {
                "question_number",
                "printed_number",
            }
            assert {column["name"] for column in schema.get_columns("submissions")} >= {
                "quality_override_reason",
                "quality_override_by",
                "quality_override_at",
                "image_revision",
                "coverage_complete",
                "detected_question_regions",
            }
            assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
            with pytest.raises(IntegrityError):
                connection.exec_driver_sql(
                    "INSERT INTO exam_questions "
                    "(id, exam_id, question_number, printed_number, options_count, "
                    "answer_key, is_custom_options) "
                    "VALUES ('question-id', 'missing-exam', 1, 1, 4, NULL, 0)"
                )
            assert {
                foreign_key["referred_table"]
                for foreign_key in schema.get_foreign_keys("submission_answers")
            } == {"submissions"}
            assert {
                constraint["name"]
                for constraint in schema.get_unique_constraints("submission_answers")
            } == {"uq_submission_question_number"}
            assert {
                constraint["name"] for constraint in schema.get_unique_constraints("exam_questions")
            } == {"uq_exam_question_number"}
            assert {index["name"] for index in schema.get_indexes("exam_questions")} == {
                "uq_exam_printed_number"
            }
            assert "ix_submissions_exam_created_id" in {
                index["name"] for index in schema.get_indexes("submissions")
            }
            assert (
                connection.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()
                == "6a31d8b72e10"
            )
            connection.exec_driver_sql(
                "INSERT INTO exams "
                "(id, title, total_questions, default_options_count, "
                "status, created_at, updated_at) "
                "VALUES ('exam-id', 'Synthetic', 2, 4, 'DRAFT', '2026-11-10 12:00:00', "
                "'2026-11-10 12:00:00')"
            )
            connection.exec_driver_sql(
                "INSERT INTO exam_questions "
                "(id, exam_id, question_number, printed_number, options_count, "
                "answer_key, is_custom_options) "
                "VALUES ('question-valid', 'exam-id', 1, 27, 4, NULL, 0)"
            )
            with pytest.raises(IntegrityError):
                connection.exec_driver_sql(
                    "INSERT INTO exam_questions "
                    "(id, exam_id, question_number, printed_number, options_count, "
                    "answer_key, is_custom_options) "
                    "VALUES ('question-duplicate-print', 'exam-id', 2, 27, 4, NULL, 0)"
                )
            with pytest.raises(IntegrityError):
                connection.exec_driver_sql(
                    "INSERT INTO exam_questions "
                    "(id, exam_id, question_number, printed_number, options_count, "
                    "answer_key, is_custom_options) "
                    "VALUES ('question-zero-print', 'exam-id', 2, 0, 4, NULL, 0)"
                )
            with pytest.raises(IntegrityError):
                connection.exec_driver_sql(
                    "INSERT INTO exam_questions "
                    "(id, exam_id, question_number, printed_number, options_count, "
                    "answer_key, is_custom_options) "
                    "VALUES ('question-bool', 'exam-id', 4, 4, 4, NULL, 2)"
                )
            connection.exec_driver_sql(
                "INSERT INTO submissions "
                "(id, exam_id, student_identifier, image_key, quality_gate_status, "
                "quality_failure_reasons, grading_status, created_at, updated_at) "
                "VALUES ('submission-id', 'exam-id', 'SYNTHETIC', 'image.png', 'PENDING', "
                "'[]', 'PENDING_AI', '2026-11-10 12:00:00', '2026-11-10 12:00:00')"
            )
            with pytest.raises(IntegrityError):
                connection.exec_driver_sql(
                    "INSERT INTO submissions "
                    "(id, exam_id, student_identifier, image_key, quality_gate_status, "
                    "quality_failure_reasons, grading_status, created_at, updated_at) "
                    "VALUES ('submission-reasons', 'exam-id', 'SYNTHETIC', 'image-2.png', "
                    "'PENDING', '[\"TOO_DARK\"]', 'PENDING_AI', '2026-11-10 12:00:00', "
                    "'2026-11-10 12:00:00')"
                )
            with pytest.raises(IntegrityError):
                connection.exec_driver_sql(
                    "INSERT INTO submissions "
                    "(id, exam_id, student_identifier, image_key, quality_gate_status, "
                    "quality_failure_reasons, grading_status, created_at, updated_at) "
                    "VALUES ('submission-rejected', 'exam-id', 'SYNTHETIC', 'image-3.png', "
                    "'REJECTED', '[]', 'PENDING_AI', '2026-11-10 12:00:00', "
                    "'2026-11-10 12:00:00')"
                )
            with pytest.raises(IntegrityError):
                connection.exec_driver_sql(
                    "INSERT INTO submission_answers "
                    "(id, submission_id, question_number, read_option, confidence, is_uncertain, "
                    "uncertainty_reason, manual_override, is_correct) "
                    "VALUES ('answer-bool', 'submission-id', 1, NULL, NULL, 2, "
                    "'ambiguous', NULL, NULL)"
                )
            with pytest.raises(IntegrityError):
                connection.exec_driver_sql(
                    "INSERT INTO submission_answers "
                    "(id, submission_id, question_number, read_option, confidence, is_uncertain, "
                    "uncertainty_reason, manual_override, is_correct) "
                    "VALUES ('answer-correct', 'submission-id', 2, NULL, NULL, 0, NULL, NULL, 2)"
                )
            with pytest.raises(IntegrityError):
                connection.exec_driver_sql(
                    "INSERT INTO submission_answers "
                    "(id, submission_id, question_number, read_option, confidence, is_uncertain, "
                    "uncertainty_reason, manual_override, is_correct) "
                    "VALUES ('answer-reason', 'submission-id', 3, NULL, NULL, 1, NULL, NULL, NULL)"
                )

        command.downgrade(config, "base")
        with make_engine(database_url).connect() as connection:
            assert inspect(connection).get_table_names() == ["alembic_version"]
            assert connection.exec_driver_sql("SELECT version_num FROM alembic_version").all() == []

        command.upgrade(config, "head")
        with make_engine(database_url).connect() as connection:
            assert "exams" in inspect(connection).get_table_names()
    finally:
        get_settings.cache_clear()


def test_exam_matrix_migration_fills_only_missing_draft_questions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database_url = f"sqlite:///{tmp_path / 'exam-matrix-migration.db'}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    get_settings.cache_clear()
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))

    try:
        command.upgrade(config, "ea69cfdfae2e")
        with make_engine(database_url).begin() as connection:
            for exam_id, status in (
                ("partial", "DRAFT"),
                ("empty", "DRAFT"),
                ("published", "PUBLISHED"),
            ):
                connection.exec_driver_sql(
                    "INSERT INTO exams "
                    "(id, title, total_questions, default_options_count, "
                    "status, created_at, updated_at) "
                    "VALUES (?, ?, 3, 4, ?, '2026-11-10 12:00:00', '2026-11-10 12:00:00')",
                    (exam_id, exam_id, status),
                )
            connection.exec_driver_sql(
                "INSERT INTO exam_questions "
                "(id, exam_id, question_number, options_count, answer_key, is_custom_options) "
                "VALUES ('kept-id', 'partial', 2, 6, 'F', 1)"
            )

        command.upgrade(config, "head")
        with make_engine(database_url).connect() as connection:
            questions = connection.exec_driver_sql(
                "SELECT id, exam_id, question_number, printed_number, options_count, "
                "answer_key, is_custom_options "
                "FROM exam_questions ORDER BY exam_id, question_number"
            ).all()

        assert [(row.exam_id, row.question_number) for row in questions] == [
            ("empty", 1),
            ("empty", 2),
            ("empty", 3),
            ("partial", 1),
            ("partial", 2),
            ("partial", 3),
        ]
        assert all(row.printed_number == row.question_number for row in questions)
        preserved = next(row for row in questions if row.id == "kept-id")
        assert (preserved.question_number, preserved.options_count, preserved.answer_key) == (
            2,
            6,
            "F",
        )
        assert all(row.options_count == 4 for row in questions if row.id != "kept-id")
        assert all(
            row.answer_key is None and not row.is_custom_options
            for row in questions
            if row.id != "kept-id"
        )
    finally:
        get_settings.cache_clear()


def test_grading_migration_preserves_existing_submission_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database_url = f"sqlite:///{tmp_path / 'grading-migration.db'}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    get_settings.cache_clear()
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))

    try:
        command.upgrade(config, "3d4a8c2f1b90")
        with make_engine(database_url).begin() as connection:
            connection.exec_driver_sql(
                "INSERT INTO exams (id, title, total_questions, default_options_count, status, "
                "created_at, updated_at) VALUES ('exam-old', 'Old exam', 1, 4, 'PUBLISHED', "
                "'2026-11-10 12:00:00', '2026-11-10 12:00:00')"
            )
            connection.exec_driver_sql(
                "INSERT INTO exam_questions (id, exam_id, question_number, options_count, "
                "answer_key, is_custom_options) VALUES ('question-old', 'exam-old', 1, 4, 'B', 0)"
            )
            connection.exec_driver_sql(
                "INSERT INTO submissions (id, exam_id, student_identifier, image_key, "
                "quality_gate_status, quality_failure_reasons, grading_status, created_at, "
                "updated_at) VALUES ('submission-old', 'exam-old', 'SYNTHETIC', 'old.png', "
                "'APPROVED', '[]', 'NEEDS_REVIEW', '2026-11-10 12:00:00', "
                "'2026-11-10 12:00:00')"
            )
            connection.exec_driver_sql(
                "INSERT INTO submission_answers (id, submission_id, question_number, read_option, "
                "confidence, is_uncertain, uncertainty_reason, manual_override, is_correct) "
                "VALUES ('answer-old', 'submission-old', 1, 'A', 0.4, 1, 'ambiguous', NULL, NULL)"
            )

        command.upgrade(config, "head")

        with make_engine(database_url).begin() as connection:
            assert connection.exec_driver_sql(
                "SELECT grading_status, final_grade FROM submissions WHERE id = 'submission-old'"
            ).one() == ("NEEDS_REVIEW", None)
            assert connection.exec_driver_sql(
                "SELECT read_option, confidence, is_uncertain, uncertainty_reason, manual_override "
                "FROM submission_answers WHERE id = 'answer-old'"
            ).one() == ("A", 0.4, 1, "ambiguous", None)
            assert connection.exec_driver_sql(
                "SELECT suggestion_source, ocr_was_run FROM submission_answers "
                "WHERE id = 'answer-old'"
            ).one() == (None, None)
            connection.exec_driver_sql(
                "UPDATE submission_answers SET manual_override = 'ANNULLED' WHERE id = 'answer-old'"
            )
            connection.exec_driver_sql(
                "UPDATE submissions SET final_grade = 0.00 WHERE id = 'submission-old'"
            )
        with make_engine(database_url).connect() as connection:
            with pytest.raises(IntegrityError):
                connection.exec_driver_sql(
                    "UPDATE submissions SET final_grade = 10.01 WHERE id = 'submission-old'"
                )
    finally:
        get_settings.cache_clear()

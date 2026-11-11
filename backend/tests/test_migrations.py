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
                "submission_answers",
                "submissions",
            }
            assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
            with pytest.raises(IntegrityError):
                connection.exec_driver_sql(
                    "INSERT INTO exam_questions "
                    "(id, exam_id, question_number, options_count, answer_key, is_custom_options) "
                    "VALUES ('question-id', 'missing-exam', 1, 4, NULL, 0)"
                )
            assert {
                foreign_key["referred_table"]
                for foreign_key in schema.get_foreign_keys("submission_answers")
            } == {"submissions"}
            assert {
                constraint["name"]
                for constraint in schema.get_unique_constraints("submission_answers")
            } == {"uq_submission_question_number"}
            assert {index["name"] for index in schema.get_indexes("submissions")} == {
                "ix_submissions_exam_created_id"
            }
            assert (
                connection.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()
                == "ea69cfdfae2e"
            )
            connection.exec_driver_sql(
                "INSERT INTO exams "
                "(id, title, total_questions, default_options_count, "
                "status, created_at, updated_at) "
                "VALUES ('exam-id', 'Synthetic', 2, 4, 'DRAFT', '2026-11-10 12:00:00', "
                "'2026-11-10 12:00:00')"
            )
            with pytest.raises(IntegrityError):
                connection.exec_driver_sql(
                    "INSERT INTO exam_questions "
                    "(id, exam_id, question_number, options_count, answer_key, is_custom_options) "
                    "VALUES ('question-bool', 'exam-id', 1, 4, NULL, 2)"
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

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from gabaritai.database import Base
from gabaritai.grading import GradingEngineService, GradingQuestion
from gabaritai.models import Exam, ExamQuestion, Submission, SubmissionAnswer
from gabaritai.schemas import ApiError, GradingResult


class FixedConcurrencyAnswerReader:
    def grade(self, image_key: str, questions: list[GradingQuestion]) -> list[GradingResult]:
        del image_key
        return [
            GradingResult(
                question_number=question.question_number,
                read_option="B",
                confidence=0.6,
                is_uncertain=True,
                uncertainty_reason="Confirme na imagem.",
                model_version="test-checkpoints",
            )
            for question in questions
        ]


def test_concurrent_batch_and_review_writes_are_serialized(tmp_path: Path) -> None:
    database_path = tmp_path / "grading-concurrency.sqlite"
    engine = create_engine(
        f"sqlite:///{database_path.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 10},
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record) -> None:
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    with sessions() as session:
        exam = Exam(
            title="Prova concorrente",
            total_questions=10,
            status="PUBLISHED",
        )
        exam.questions = [
            ExamQuestion(
                question_number=number,
                options_count=4,
                answer_key="B",
                is_custom_options=False,
            )
            for number in range(1, 11)
        ]
        first = Submission(
            exam=exam,
            student_identifier="aluno-1",
            image_key="aluno-1.png",
            quality_gate_status="APPROVED",
            grading_status="PENDING_AI",
            quality_failure_reasons=[],
        )
        second = Submission(
            exam=exam,
            student_identifier="aluno-2",
            image_key="aluno-2.png",
            quality_gate_status="APPROVED",
            grading_status="PENDING_AI",
            quality_failure_reasons=[],
        )
        session.add_all([exam, first, second])
        session.commit()
        exam_id = exam.id
        submission_ids = [first.id, second.id]

    service = GradingEngineService(FixedConcurrencyAnswerReader())

    def grade_batch():
        with sessions() as session:
            return service.grade_batch(session, exam_id)

    with ThreadPoolExecutor(max_workers=2) as pool:
        batch_results = list(pool.map(lambda _index: grade_batch(), range(2)))

    assert sum(result.processed_count for result in batch_results) == 2
    assert sum(result.needs_review_count for result in batch_results) == 2

    with sessions() as session:
        uncertain_by_submission = {
            submission_id: list(
                session.scalars(
                    select(SubmissionAnswer.question_number).where(
                        SubmissionAnswer.submission_id == submission_id,
                        SubmissionAnswer.is_uncertain.is_(True),
                    )
                )
            )
            for submission_id in submission_ids
        }
    assert all(len(question_numbers) == 10 for question_numbers in uncertain_by_submission.values())

    first_submission_id, second_submission_id = submission_ids

    def resolve(submission_id: str, question_number: int, decision: str):
        with sessions() as session:
            try:
                return service.resolve(session, submission_id, question_number, decision)
            except ApiError as error:
                return error.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        close_results = list(
            pool.map(
                lambda question_number: resolve(first_submission_id, question_number, "B"),
                uncertain_by_submission[first_submission_id],
            )
        )
    assert all(not isinstance(result, int) for result in close_results)

    contested_question = uncertain_by_submission[second_submission_id][0]
    with ThreadPoolExecutor(max_workers=2) as pool:
        conflict_results = list(
            pool.map(
                lambda decision: resolve(second_submission_id, contested_question, decision),
                ["B", "BLANK"],
            )
        )
    assert sum(isinstance(result, int) and result == 409 for result in conflict_results) == 1
    assert sum(not isinstance(result, int) for result in conflict_results) == 1

    with sessions() as session:
        first_submission = session.get(Submission, first_submission_id)
        second_submission = session.get(Submission, second_submission_id)
        assert first_submission is not None
        assert first_submission.grading_status == "GRADED"
        assert first_submission.final_grade is not None
        assert second_submission is not None
        assert second_submission.grading_status == "NEEDS_REVIEW"
        assert second_submission.final_grade is None
        remaining_questions = session.scalars(
            select(SubmissionAnswer.question_number).where(
                SubmissionAnswer.submission_id == second_submission_id,
                SubmissionAnswer.is_uncertain.is_(True),
                SubmissionAnswer.manual_override.is_(None),
            )
        ).all()
        assert remaining_questions
        for question_number in remaining_questions:
            service.resolve(session, second_submission_id, question_number, "ANNULLED")
        session.refresh(second_submission)
        assert second_submission.grading_status == "GRADED"
        assert second_submission.final_grade is not None

    engine.dispose()

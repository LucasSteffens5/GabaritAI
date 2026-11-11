from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from gabaritai.models import Exam, ExamQuestion, Submission, SubmissionAnswer, utc_now
from gabaritai.schemas import ApiError, GradingResult, ReviewQuestion, ReviewQueue, ReviewQueueItem
from gabaritai.services import begin_write

UNCERTAINTY_THRESHOLD = 0.70


@dataclass(frozen=True)
class GradingQuestion:
    question_number: int
    options_count: int
    answer_key: str


class IGradingEngine(Protocol):
    def grade(
        self, submission_id: str, questions: Sequence[GradingQuestion]
    ) -> list[GradingResult]: ...


class StubGradingEngine:
    def grade(
        self, submission_id: str, questions: Sequence[GradingQuestion]
    ) -> list[GradingResult]:
        suffix = int(UUID(submission_id).hex[-2:], 16)
        results: list[GradingResult] = []
        for question in questions:
            key = question.answer_key
            if key is None:
                raise ValueError("The published exam has an unanswered question.")
            next_option = chr(ord("A") + (ord(key) - ord("A") + 1) % question.options_count)
            case = (suffix + question.question_number) % 10
            if case == 0:
                option, confidence, reason = key, 0.45, "Dupla marcação detectada"
            elif case == 1:
                option, confidence, reason = next_option, 0.60, "Marcação muito fraca/rasura"
            elif case == 2:
                option, confidence, reason = next_option, 0.90, None
            else:
                option, confidence, reason = key, 0.95, None
            results.append(
                GradingResult(
                    question_number=question.question_number,
                    read_option=option,
                    confidence=confidence,
                    uncertainty_reason=reason,
                )
            )
        return results


@dataclass(frozen=True)
class GradeBatchCounts:
    processed_count: int
    graded_count: int
    needs_review_count: int
    pending_submission_count: int
    pending_question_count: int


def _options(options_count: int) -> list[str]:
    return [chr(ord("A") + index) for index in range(options_count)]


def _validate_results(
    results: Sequence[GradingResult], questions: Sequence[GradingQuestion]
) -> None:
    by_number = {question.question_number: question for question in questions}
    if len(results) != len(by_number):
        raise ValueError("The grading engine must return exactly one result per question.")
    seen: set[int] = set()
    for result in results:
        question = by_number.get(result.question_number)
        if question is None or result.question_number in seen:
            raise ValueError("The grading engine returned an unknown or duplicate question.")
        seen.add(result.question_number)
        if result.read_option not in _options(question.options_count):
            raise ValueError("The grading engine returned an invalid option.")
        uncertain = result.confidence < UNCERTAINTY_THRESHOLD
        if not 0 <= result.confidence <= 1:
            raise ValueError("The grading engine returned an invalid confidence.")
        if uncertain != bool(result.uncertainty_reason):
            raise ValueError("Uncertainty reasons must match the confidence threshold.")


def _final_grade(is_correct: Sequence[bool | None], total_questions: int) -> Decimal:
    correct = sum(answer_correct is True for answer_correct in is_correct)
    grade = Decimal(10 * correct) / Decimal(total_questions)
    return grade.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _pending_counts(session: Session, exam_id: str) -> tuple[int, int]:
    pending = session.execute(
        select(Submission.id, SubmissionAnswer.id)
        .join(SubmissionAnswer, SubmissionAnswer.submission_id == Submission.id)
        .where(
            Submission.exam_id == exam_id,
            SubmissionAnswer.is_uncertain.is_(True),
            SubmissionAnswer.manual_override.is_(None),
        )
    ).all()
    return len({submission_id for submission_id, _ in pending}), len(pending)


class GradingEngineService:
    def __init__(self, engine: IGradingEngine):
        self.engine = engine

    def grade_batch(self, session: Session, exam_id: str) -> GradeBatchCounts:
        try:
            begin_write(session)
            exam = session.scalar(
                select(Exam).where(Exam.id == exam_id).options(selectinload(Exam.questions))
            )
            if exam is None:
                raise ApiError(404, "NOT_FOUND", "Prova não encontrada.")
            if exam.status != "PUBLISHED":
                raise ApiError(409, "STATE_CONFLICT", "A prova precisa estar publicada.")
            if any(question.answer_key is None for question in exam.questions):
                raise ApiError(422, "VALIDATION_ERROR", "O gabarito da prova está incompleto.")
            questions = sorted(exam.questions, key=lambda question: question.question_number)
            grading_questions = [
                GradingQuestion(
                    question_number=question.question_number,
                    options_count=question.options_count,
                    answer_key=question.answer_key,
                )
                for question in questions
                if question.answer_key is not None
            ]
            submissions = list(
                session.scalars(
                    select(Submission)
                    .where(
                        Submission.exam_id == exam_id,
                        Submission.quality_gate_status == "APPROVED",
                        Submission.grading_status == "PENDING_AI",
                    )
                    .order_by(Submission.created_at, Submission.id)
                )
            )
            graded_count = 0
            needs_review_count = 0
            for submission in submissions:
                results = self.engine.grade(submission.id, grading_questions)
                _validate_results(results, grading_questions)
                result_by_number = {result.question_number: result for result in results}
                for question in questions:
                    result = result_by_number[question.question_number]
                    uncertain = result.confidence < UNCERTAINTY_THRESHOLD
                    session.add(
                        SubmissionAnswer(
                            submission_id=submission.id,
                            question_number=question.question_number,
                            read_option=result.read_option,
                            confidence=result.confidence,
                            is_uncertain=uncertain,
                            uncertainty_reason=result.uncertainty_reason if uncertain else None,
                            is_correct=(
                                None if uncertain else result.read_option == question.answer_key
                            ),
                        )
                    )
                uncertain_answers = any(
                    result.confidence < UNCERTAINTY_THRESHOLD for result in results
                )
                if uncertain_answers:
                    submission.grading_status = "NEEDS_REVIEW"
                    submission.final_grade = None
                    needs_review_count += 1
                else:
                    submission.grading_status = "GRADED"
                    submission.final_grade = _final_grade(
                        [
                            result_by_number[q.question_number].read_option == q.answer_key
                            for q in questions
                        ],
                        exam.total_questions,
                    )
                    graded_count += 1
                submission.updated_at = utc_now()
            session.commit()
        except ApiError:
            session.rollback()
            raise
        except Exception as error:
            session.rollback()
            raise ApiError(
                503, "DEPENDENCY_UNAVAILABLE", "Não foi possível processar a correção."
            ) from error
        try:
            pending_submission_count, pending_question_count = _pending_counts(session, exam_id)
        except SQLAlchemyError as error:
            raise ApiError(
                503, "DEPENDENCY_UNAVAILABLE", "Não foi possível consultar a fila de revisão."
            ) from error
        return GradeBatchCounts(
            len(submissions),
            graded_count,
            needs_review_count,
            pending_submission_count,
            pending_question_count,
        )

    def review_queue(self, session: Session, exam_id: str) -> ReviewQueue:
        try:
            exam = session.get(Exam, exam_id)
            if exam is None:
                raise ApiError(404, "NOT_FOUND", "Prova não encontrada.")
            rows = session.execute(
                select(Submission, SubmissionAnswer, ExamQuestion)
                .join(SubmissionAnswer, SubmissionAnswer.submission_id == Submission.id)
                .join(
                    ExamQuestion,
                    (ExamQuestion.exam_id == Submission.exam_id)
                    & (ExamQuestion.question_number == SubmissionAnswer.question_number),
                )
                .where(
                    Submission.exam_id == exam_id,
                    SubmissionAnswer.is_uncertain.is_(True),
                    SubmissionAnswer.manual_override.is_(None),
                )
            ).all()
        except ApiError:
            raise
        except SQLAlchemyError as error:
            raise ApiError(
                503, "DEPENDENCY_UNAVAILABLE", "Não foi possível consultar a fila de revisão."
            ) from error
        grouped: dict[str, tuple[Submission, list[tuple[SubmissionAnswer, ExamQuestion]]]] = {}
        for submission, answer, question in rows:
            grouped.setdefault(submission.id, (submission, []))[1].append((answer, question))
        ordered_groups = sorted(
            grouped.values(),
            key=lambda group: (
                min(answer.confidence or 0 for answer, _ in group[1]),
                group[0].created_at,
                group[0].id,
            ),
        )
        items = []
        for submission, answers in ordered_groups:
            answers.sort(key=lambda item: (item[0].confidence or 0, item[0].question_number))
            items.append(
                ReviewQueueItem(
                    submission_id=submission.id,
                    student_identifier=submission.student_identifier,
                    image_url=f"/api/v1/submissions/{submission.id}/image",
                    questions=[
                        ReviewQuestion(
                            question_number=answer.question_number,
                            valid_options=_options(question.options_count),
                            read_option=answer.read_option,
                            confidence=answer.confidence,
                            uncertainty_reason=answer.uncertainty_reason or "",
                        )
                        for answer, question in answers
                    ],
                )
            )
        return ReviewQueue(
            pending_submission_count=len(items),
            pending_question_count=sum(len(item.questions) for item in items),
            items=items,
        )

    def resolve(
        self, session: Session, submission_id: str, question_number: int, decision: str
    ) -> Submission:
        try:
            begin_write(session)
            answer = session.scalar(
                select(SubmissionAnswer).where(
                    SubmissionAnswer.submission_id == submission_id,
                    SubmissionAnswer.question_number == question_number,
                )
            )
            if answer is None:
                raise ApiError(404, "NOT_FOUND", "Resposta não encontrada.")
            submission = session.scalar(
                select(Submission)
                .where(Submission.id == submission_id)
                .options(selectinload(Submission.answers))
            )
            if submission is None:
                raise ApiError(404, "NOT_FOUND", "Envio não encontrado.")
            question = session.scalar(
                select(ExamQuestion).where(
                    ExamQuestion.exam_id == submission.exam_id,
                    ExamQuestion.question_number == question_number,
                )
            )
            if question is None:
                raise ApiError(404, "NOT_FOUND", "Questão não encontrada.")
            valid = _options(question.options_count)
            if decision not in valid and decision not in {"BLANK", "ANNULLED"}:
                raise ApiError(422, "VALIDATION_ERROR", "A decisão não é uma opção desta questão.")
            if answer.manual_override is not None:
                if answer.manual_override != decision:
                    raise ApiError(409, "STATE_CONFLICT", "A resposta já foi decidida.")
                session.commit()
                return submission
            if not answer.is_uncertain:
                raise ApiError(409, "STATE_CONFLICT", "A resposta não precisa de revisão.")
            answer.manual_override = decision
            answer.is_correct = decision == question.answer_key if decision in valid else False
            remaining = any(
                item.is_uncertain and item.manual_override is None for item in submission.answers
            )
            if not remaining:
                submission.grading_status = "GRADED"
                submission.final_grade = _final_grade(
                    [item.is_correct for item in submission.answers],
                    submission.exam.total_questions,
                )
            submission.updated_at = utc_now()
            session.commit()
            session.refresh(submission)
            return submission
        except ApiError:
            session.rollback()
            raise
        except Exception as error:
            session.rollback()
            raise ApiError(
                503, "DEPENDENCY_UNAVAILABLE", "Não foi possível salvar a revisão."
            ) from error

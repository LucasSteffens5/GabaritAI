from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Protocol

from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from gabaritai.models import Exam, ExamQuestion, Submission, SubmissionAnswer, utc_now
from gabaritai.schemas import (
    ApiError,
    DetectedQuestionRegion,
    GradingResult,
    ReviewQuestion,
    ReviewQueue,
    ReviewQueueItem,
)
from gabaritai.services import begin_write


@dataclass(frozen=True)
class GradingQuestion:
    question_number: int
    options_count: int
    printed_number: int | None = None


class IGradingEngine(Protocol):
    def grade(
        self, image_key: str, questions: Sequence[GradingQuestion]
    ) -> list[GradingResult]: ...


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
        if result.read_option is not None and result.read_option not in _options(
            question.options_count
        ):
            raise ValueError("The grading engine returned an invalid option.")
        if result.confidence is not None and not 0 <= result.confidence <= 1:
            raise ValueError("The grading engine returned an invalid confidence.")
        if result.is_uncertain != bool(result.uncertainty_reason):
            raise ValueError("Uncertainty reasons must match the inference review status.")
        if not result.question_located and (
            result.read_option is not None or not result.is_uncertain
        ):
            raise ValueError("An unlocated question cannot carry an answer suggestion.")
        if not result.model_version:
            raise ValueError("The grading engine must identify the model weights used.")
        if len({region.id for region in result.detected_question_regions}) != len(
            result.detected_question_regions
        ):
            raise ValueError("The grading engine returned duplicate detected question regions.")
        if any(
            len(region.region) != 4
            or any(not 0 <= coordinate <= 1 for coordinate in region.region)
            or region.region[0] >= region.region[2]
            or region.region[1] >= region.region[3]
            for region in result.detected_question_regions
        ):
            raise ValueError("The grading engine returned an invalid question region.")
        if not result.is_uncertain and (result.read_option is None or result.confidence is None):
            raise ValueError("A confident result must include an option and a confidence score.")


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
            (
                (
                    SubmissionAnswer.is_uncertain.is_(True)
                    & SubmissionAnswer.manual_override.is_(None)
                )
                | (Submission.coverage_complete.is_(False))
            ),
        )
    ).all()
    return len({submission_id for submission_id, _ in pending}), len(pending)


class GradingEngineService:
    def __init__(self, engine: IGradingEngine):
        self.engine = engine

    def grade_batch(
        self,
        session: Session,
        exam_id: str,
        on_progress: Callable[[int, int, int], None] | None = None,
    ) -> GradeBatchCounts:
        try:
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
                    printed_number=question.printed_number,
                )
                for question in questions
            ]
            submissions = list(
                session.execute(
                    select(Submission.id, Submission.image_key, Submission.image_revision)
                    .where(
                        Submission.exam_id == exam_id,
                        or_(
                            Submission.quality_gate_status == "APPROVED",
                            Submission.quality_override_at.is_not(None),
                        ),
                        Submission.grading_status == "PENDING_AI",
                    )
                    .order_by(Submission.created_at, Submission.id)
                )
            )
            graded_count = 0
            needs_review_count = 0
            processed_count = 0
            for submission in submissions:
                submission_id, image_key, image_revision = submission
                results = self.engine.grade(image_key, grading_questions)
                _validate_results(results, grading_questions)
                result_by_number = {result.question_number: result for result in results}
                begin_write(session)
                current_submission = session.scalar(
                    select(Submission).where(
                        Submission.id == submission_id,
                        or_(
                            Submission.quality_gate_status == "APPROVED",
                            Submission.quality_override_at.is_not(None),
                        ),
                        Submission.grading_status == "PENDING_AI",
                        Submission.image_revision == image_revision,
                    )
                )
                if current_submission is None:
                    session.rollback()
                    continue
                for question in questions:
                    result = result_by_number[question.question_number]
                    uncertain = True
                    session.add(
                        SubmissionAnswer(
                            submission_id=current_submission.id,
                            question_number=question.question_number,
                            read_option=result.read_option,
                            confidence=result.confidence,
                            model_version=result.model_version,
                            ocr_model_version=result.ocr_model_version,
                            suggestion_source=result.suggestion_source,
                            ocr_was_run=result.ocr_was_run,
                            question_located=result.question_located,
                            detected_printed_number=result.detected_printed_number,
                            question_region=result.question_region,
                            question_region_id=result.question_region_id,
                            is_uncertain=uncertain,
                            uncertainty_reason=(
                                result.uncertainty_reason
                                or "Confirme a sugestão na foto antes de publicar a nota."
                            ),
                            is_correct=None,
                        )
                    )
                current_submission.coverage_complete = all(
                    result.question_located for result in results
                )
                current_submission.detected_question_regions = (
                    [region.model_dump() for region in results[0].detected_question_regions]
                    if results
                    else []
                )
                # Inference produces proposals only; a teacher must confirm every answer before
                # a grade is official.
                current_submission.grading_status = "NEEDS_REVIEW"
                current_submission.final_grade = None
                needs_review_count += 1
                current_submission.updated_at = utc_now()
                session.commit()
                processed_count += 1
                if on_progress is not None:
                    on_progress(processed_count, graded_count, needs_review_count)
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
            processed_count,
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
                    (
                        (
                            SubmissionAnswer.is_uncertain.is_(True)
                            & SubmissionAnswer.manual_override.is_(None)
                        )
                        | (Submission.coverage_complete.is_(False))
                    ),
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
            answers.sort(key=lambda item: item[1].printed_number)
            items.append(
                ReviewQueueItem(
                    submission_id=submission.id,
                    student_identifier=submission.student_identifier,
                    image_url=f"/api/v1/submissions/{submission.id}/image",
                    image_revision=submission.image_revision,
                    coverage_complete=submission.coverage_complete,
                    question_regions=submission.detected_question_regions,
                    missing_printed_numbers=[
                        question.printed_number
                        for answer, question in answers
                        if not answer.question_located
                    ],
                    questions=[
                        ReviewQuestion(
                            question_number=answer.question_number,
                            printed_number=question.printed_number,
                            detected_printed_number=answer.detected_printed_number,
                            question_located=answer.question_located,
                            question_region=answer.question_region,
                            question_region_id=answer.question_region_id,
                            valid_options=_options(question.options_count),
                            read_option=answer.read_option,
                            confidence=answer.confidence,
                            uncertainty_reason=answer.uncertainty_reason or "",
                            ocr_model_version=answer.ocr_model_version,
                            suggestion_source=answer.suggestion_source,
                            ocr_was_run=answer.ocr_was_run,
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

    def link_question_to_region(
        self,
        session: Session,
        submission_id: str,
        question_number: int,
        *,
        region_id: str,
        expected_image_revision: int,
    ) -> Submission:
        try:
            begin_write(session)
            submission = session.scalar(
                select(Submission)
                .where(Submission.id == submission_id)
                .options(selectinload(Submission.answers))
            )
            if submission is None:
                raise ApiError(404, "NOT_FOUND", "Envio não encontrado.")
            if submission.image_revision != expected_image_revision:
                raise ApiError(
                    409,
                    "STATE_CONFLICT",
                    "A foto mudou. Atualize a fila antes de vincular a questão.",
                )
            if submission.grading_status != "NEEDS_REVIEW" or not submission.answers:
                raise ApiError(
                    409,
                    "STATE_CONFLICT",
                    "A questão ainda não está disponível para revisão.",
                )

            answer_by_number = {answer.question_number: answer for answer in submission.answers}
            target = answer_by_number.get(question_number)
            if target is None:
                raise ApiError(404, "NOT_FOUND", "Questão não encontrada neste envio.")
            if not target.is_uncertain or target.manual_override is not None:
                raise ApiError(
                    409, "STATE_CONFLICT", "Somente um vínculo pendente pode ser corrigido."
                )

            region = next(
                (
                    item
                    for item in submission.detected_question_regions
                    if item.get("id") == region_id
                ),
                None,
            )
            if region is None:
                raise ApiError(
                    422, "VALIDATION_ERROR", "A região escolhida não pertence a esta foto."
                )
            detected_region = DetectedQuestionRegion.model_validate(region)
            region_owner = next(
                (
                    answer
                    for answer in submission.answers
                    if answer.question_region_id == region_id
                    and answer.question_number != question_number
                ),
                None,
            )
            if region_owner is not None and region_owner.manual_override is not None:
                raise ApiError(
                    409,
                    "STATE_CONFLICT",
                    "A questão vinculada à região já foi confirmada pelo professor.",
                )
            if target.question_region_id == region_id:
                session.commit()
                return submission

            if region_owner is not None:
                region_owner.question_located = False
                region_owner.detected_printed_number = None
                region_owner.question_region = None
                region_owner.question_region_id = None
                region_owner.read_option = None
                region_owner.confidence = None
                region_owner.suggestion_source = None
                region_owner.is_uncertain = True
                region_owner.uncertainty_reason = (
                    "A região foi vinculada a outra questão. Confira a foto e selecione a resposta."
                )
                region_owner.is_correct = None

            target.question_located = True
            target.detected_printed_number = detected_region.detected_printed_number
            target.question_region = detected_region.region
            target.question_region_id = region_id
            target.read_option = None
            target.confidence = None
            target.suggestion_source = None
            target.is_uncertain = True
            target.uncertainty_reason = (
                "Região vinculada manualmente. Confira a foto e selecione a resposta."
            )
            target.is_correct = None
            submission.coverage_complete = all(
                answer.question_located for answer in submission.answers
            )
            submission.final_grade = None
            submission.grading_status = "NEEDS_REVIEW"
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
                503, "DEPENDENCY_UNAVAILABLE", "Não foi possível vincular a questão à região."
            ) from error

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
            if not submission.coverage_complete or not answer.question_located:
                raise ApiError(
                    409,
                    "STATE_CONFLICT",
                    "A folha está incompleta. Envie uma foto que mostre todas as questões "
                    "antes de revisar.",
                )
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

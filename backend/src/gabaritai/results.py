from decimal import ROUND_HALF_UP, Decimal
from typing import cast

from sqlalchemy import Integer, and_, case, func, or_, select
from sqlalchemy import cast as sql_cast
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.sql.elements import ColumnElement
from sqlalchemy.sql.selectable import Select

from gabaritai.models import Exam, Submission, SubmissionAnswer
from gabaritai.schemas import (
    ApiError,
    ExamResultItem,
    ExamResultsPage,
    ExamResultsSummary,
    ResultQuestion,
    ResultStatus,
    SubmissionResultDetail,
)


def _published_exam(session: Session, exam_id: str) -> Exam:
    exam = session.get(Exam, exam_id)
    if exam is None:
        raise ApiError(404, "NOT_FOUND", "Prova não encontrada.")
    if exam.status != "PUBLISHED":
        raise ApiError(409, "STATE_CONFLICT", "A prova ainda não foi publicada.")
    return exam


def _result_status_expression() -> ColumnElement[str | None]:
    return cast(
        ColumnElement[str | None],
        case(
            (
                and_(
                    Submission.quality_gate_status == "REJECTED",
                    Submission.quality_override_at.is_(None),
                ),
                "REJECTED",
            ),
            (Submission.grading_status == "GRADED", "GRADED"),
            (Submission.grading_status == "NEEDS_REVIEW", "NEEDS_REVIEW"),
            else_=None,
        ),
    )


def _listed_submissions_query(exam_id: str) -> Select[Submission]:
    return select(Submission).where(
        Submission.exam_id == exam_id,
        or_(
            and_(
                Submission.quality_gate_status == "REJECTED",
                Submission.quality_override_at.is_(None),
            ),
            Submission.grading_status.in_(("GRADED", "NEEDS_REVIEW")),
        ),
    )


def results_summary(session: Session, exam_id: str) -> ExamResultsSummary:
    with session.begin():
        _published_exam(session, exam_id)
        has_grade = and_(Submission.grading_status == "GRADED", Submission.final_grade.is_not(None))
        aggregate = cast(
            tuple[
                int | None,
                int | None,
                int | None,
                int | None,
                int | None,
                int | None,
                Decimal | None,
                Decimal | None,
            ],
            session.execute(
                select(
                    func.count(Submission.id),
                    func.sum(case((Submission.grading_status == "GRADED", 1), else_=0)),
                    func.sum(
                        case(
                            (
                                and_(
                                    Submission.quality_gate_status == "REJECTED",
                                    Submission.quality_override_at.is_(None),
                                ),
                                1,
                            ),
                            else_=0,
                        )
                    ),
                    func.sum(case((Submission.grading_status == "NEEDS_REVIEW", 1), else_=0)),
                    func.sum(
                        case(
                            (
                                has_grade,
                                sql_cast(func.round(Submission.final_grade * 100), Integer),
                            ),
                            else_=0,
                        )
                    ),
                    func.count(case((has_grade, 1))),
                    func.max(case((has_grade, Submission.final_grade), else_=None)),
                    func.min(case((has_grade, Submission.final_grade), else_=None)),
                ).where(Submission.exam_id == exam_id)
            ).one(),
        )
        total, graded, rejected, needs_review, sum_cents, grade_count, highest, lowest = aggregate
        average = None
        if grade_count:
            average = float(
                (Decimal(sum_cents or 0) / Decimal(grade_count) / Decimal(100)).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
            )
        return ExamResultsSummary(
            total_submissions=total or 0,
            graded_count=graded or 0,
            rejected_count=rejected or 0,
            needs_review_count=needs_review or 0,
            average_grade=average,
            highest_grade=float(highest) if highest is not None else None,
            lowest_grade=float(lowest) if lowest is not None else None,
        )


def list_results(
    session: Session,
    exam_id: str,
    limit: int,
    offset: int,
    status: ResultStatus | None,
    query: str | None,
) -> ExamResultsPage:
    with session.begin():
        exam = _published_exam(session, exam_id)
        result_status = _result_status_expression()
        statement = _listed_submissions_query(exam_id)
        if status is not None:
            statement = statement.where(result_status == status)
        if query:
            statement = statement.where(
                func.instr(func.casefold(Submission.student_identifier), func.casefold(query)) > 0
            )
        total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
        submissions = session.scalars(
            statement.order_by(Submission.created_at.desc(), Submission.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
        counts: dict[str, int] = {}
        if submissions:
            grouped_counts = cast(
                list[tuple[str, int | None]],
                session.execute(
                    select(
                        SubmissionAnswer.submission_id,
                        func.sum(case((SubmissionAnswer.is_correct.is_(True), 1), else_=0)),
                    )
                    .where(SubmissionAnswer.submission_id.in_([item.id for item in submissions]))
                    .group_by(SubmissionAnswer.submission_id)
                ).all(),
            )
            counts = {submission_id: count or 0 for submission_id, count in grouped_counts}
        items = [
            _result_item(item, exam.total_questions, counts.get(item.id, 0)) for item in submissions
        ]
        return ExamResultsPage(items=items, total=total, limit=limit, offset=offset)


def _result_item(
    submission: Submission, total_questions: int, correct_count: int
) -> ExamResultItem:
    status: ResultStatus = cast(
        ResultStatus,
        "REJECTED"
        if submission.quality_gate_status == "REJECTED" and submission.quality_override_at is None
        else submission.grading_status,
    )
    is_graded = status == "GRADED"
    percentage = None
    if is_graded:
        percentage = float(
            (Decimal(correct_count * 100) / Decimal(total_questions)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
        )
    return ExamResultItem(
        id=submission.id,
        student_identifier=submission.student_identifier,
        status=status,
        final_grade=float(submission.final_grade)
        if is_graded and submission.final_grade is not None
        else None,
        correct_count=correct_count if is_graded else None,
        total_questions=total_questions,
        percentage=percentage,
    )


def submission_result_detail(session: Session, submission_id: str) -> SubmissionResultDetail:
    with session.begin():
        submission = session.scalar(
            select(Submission)
            .where(Submission.id == submission_id)
            .options(
                selectinload(Submission.exam).selectinload(Exam.questions),
                selectinload(Submission.answers),
            )
        )
        if submission is None:
            raise ApiError(404, "NOT_FOUND", "Envio não encontrado.")
        if submission.exam.status != "PUBLISHED":
            raise ApiError(409, "STATE_CONFLICT", "A prova ainda não foi publicada.")
        status: ResultStatus
        if submission.quality_gate_status == "REJECTED" and submission.quality_override_at is None:
            status = "REJECTED"
        elif submission.grading_status in ("GRADED", "NEEDS_REVIEW"):
            status = cast(ResultStatus, submission.grading_status)
        else:
            raise ApiError(409, "STATE_CONFLICT", "O resultado ainda não está disponível.")
        answer_by_number = {answer.question_number: answer for answer in submission.answers}
        questions: list[ResultQuestion] = []
        for question in sorted(submission.exam.questions, key=lambda item: item.question_number):
            answer = answer_by_number.get(question.question_number)
            if status == "REJECTED" or answer is None:
                questions.append(
                    ResultQuestion(
                        question_number=question.question_number,
                        printed_number=question.printed_number,
                        read_option=None,
                        manual_override=None,
                        effective_option=None,
                        correct_option=question.answer_key,
                        is_correct=None,
                        confidence=None,
                        uncertainty_reason=None,
                        model_version=None,
                        ocr_model_version=None,
                        suggestion_source=None,
                        ocr_was_run=None,
                    )
                )
                continue
            effective_option = answer.manual_override
            if effective_option is None and not answer.is_uncertain:
                effective_option = answer.read_option
            questions.append(
                ResultQuestion(
                    question_number=question.question_number,
                    printed_number=question.printed_number,
                    read_option=answer.read_option,
                    manual_override=answer.manual_override,
                    effective_option=effective_option,
                    correct_option=question.answer_key,
                    is_correct=answer.is_correct,
                    confidence=answer.confidence,
                    uncertainty_reason=answer.uncertainty_reason,
                    model_version=answer.model_version,
                    ocr_model_version=answer.ocr_model_version,
                    suggestion_source=answer.suggestion_source,
                    ocr_was_run=answer.ocr_was_run,
                )
            )
        correct_count = sum(answer.is_correct is True for answer in submission.answers)
        item = _result_item(submission, submission.exam.total_questions, correct_count)
        return SubmissionResultDetail(
            id=submission.id,
            exam_id=submission.exam_id,
            student_identifier=submission.student_identifier,
            image_url=f"/api/v1/submissions/{submission.id}/image",
            quality_gate_status=submission.quality_gate_status,
            quality_failure_reasons=submission.quality_failure_reasons,
            quality_override_reason=submission.quality_override_reason,
            quality_override_by=submission.quality_override_by,
            quality_override_at=submission.quality_override_at,
            image_revision=submission.image_revision,
            coverage_complete=submission.coverage_complete,
            grading_status=submission.grading_status,
            final_grade=item.final_grade,
            created_at=submission.created_at,
            updated_at=submission.updated_at,
            status=item.status,
            correct_count=item.correct_count,
            total_questions=item.total_questions,
            percentage=item.percentage,
            questions=questions,
        )

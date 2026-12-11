from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from gabaritai.database import Base


def new_id() -> str:
    return str(uuid4())


def utc_now() -> datetime:
    return datetime.now(UTC)


class Exam(Base):
    __tablename__ = "exams"
    __table_args__ = (
        CheckConstraint("total_questions > 0", name="ck_exams_total_questions_positive"),
        CheckConstraint("default_options_count BETWEEN 2 AND 26", name="ck_exams_options_count"),
        CheckConstraint("status IN ('DRAFT', 'PUBLISHED')", name="ck_exams_status"),
        Index("ix_exams_created_id", "created_at", "id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    total_questions: Mapped[int] = mapped_column(Integer, nullable=False)
    default_options_count: Mapped[int] = mapped_column(Integer, default=4, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="DRAFT", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )
    questions: Mapped[list["ExamQuestion"]] = relationship(
        back_populates="exam", cascade="all, delete-orphan"
    )
    submissions: Mapped[list["Submission"]] = relationship(back_populates="exam")


class ExamQuestion(Base):
    __tablename__ = "exam_questions"
    __table_args__ = (
        UniqueConstraint("exam_id", "question_number", name="uq_exam_question_number"),
        UniqueConstraint("exam_id", "printed_number", name="uq_exam_printed_number"),
        CheckConstraint("question_number > 0", name="ck_question_number_positive"),
        CheckConstraint("printed_number > 0", name="ck_printed_number_positive"),
        CheckConstraint("options_count BETWEEN 2 AND 26", name="ck_question_options_count"),
        CheckConstraint("is_custom_options IN (0, 1)", name="ck_question_custom_options_boolean"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    exam_id: Mapped[str] = mapped_column(
        ForeignKey("exams.id", ondelete="RESTRICT"), nullable=False
    )
    question_number: Mapped[int] = mapped_column(Integer, nullable=False)
    printed_number: Mapped[int] = mapped_column(
        Integer,
        default=lambda context: context.get_current_parameters()["question_number"],
        nullable=False,
    )
    options_count: Mapped[int] = mapped_column(Integer, nullable=False)
    answer_key: Mapped[str | None] = mapped_column(String(1), nullable=True)
    is_custom_options: Mapped[bool] = mapped_column(default=False, nullable=False)
    exam: Mapped[Exam] = relationship(back_populates="questions")


class Submission(Base):
    __tablename__ = "submissions"
    __table_args__ = (
        CheckConstraint(
            "quality_gate_status IN ('PENDING', 'APPROVED', 'REJECTED')",
            name="ck_submission_quality_status",
        ),
        CheckConstraint(
            "grading_status IN ('PENDING_AI', 'NEEDS_REVIEW', 'GRADED')",
            name="ck_submission_grading_status",
        ),
        CheckConstraint(
            "final_grade IS NULL OR final_grade BETWEEN 0 AND 10",
            name="ck_submission_final_grade_range",
        ),
        CheckConstraint(
            "json_valid(quality_failure_reasons) AND json_type(quality_failure_reasons) = 'array'",
            name="ck_submission_quality_reasons_json",
        ),
        CheckConstraint(
            "(quality_gate_status = 'REJECTED' AND json_array_length(quality_failure_reasons) > 0) "
            "OR (quality_gate_status IN ('PENDING', 'APPROVED') "
            "AND json_array_length(quality_failure_reasons) = 0)",
            name="ck_submission_quality_reasons_status",
        ),
        CheckConstraint("image_revision > 0", name="ck_submission_image_revision_positive"),
        Index("ix_submissions_exam_created_id", "exam_id", "created_at", "id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    exam_id: Mapped[str] = mapped_column(
        ForeignKey("exams.id", ondelete="RESTRICT"), nullable=False
    )
    student_identifier: Mapped[str] = mapped_column(String(200), nullable=False)
    image_key: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    quality_gate_status: Mapped[str] = mapped_column(String(16), default="PENDING", nullable=False)
    quality_failure_reasons: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    quality_override_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    quality_override_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    quality_override_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    image_revision: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    coverage_complete: Mapped[bool] = mapped_column(default=True, nullable=False)
    detected_question_regions: Mapped[list[dict[str, object]]] = mapped_column(
        JSON, default=list, server_default="[]", nullable=False
    )
    grading_status: Mapped[str] = mapped_column(String(16), default="PENDING_AI", nullable=False)
    final_grade: Mapped[Decimal | None] = mapped_column(Numeric(4, 2), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )
    exam: Mapped[Exam] = relationship(back_populates="submissions")
    answers: Mapped[list["SubmissionAnswer"]] = relationship(
        back_populates="submission", cascade="all, delete-orphan"
    )


class GradingJob(Base):
    __tablename__ = "grading_jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'FAILED')",
            name="ck_grading_job_status",
        ),
        CheckConstraint("processed_count >= 0", name="ck_grading_job_processed_nonnegative"),
        CheckConstraint("graded_count >= 0", name="ck_grading_job_graded_nonnegative"),
        CheckConstraint("needs_review_count >= 0", name="ck_grading_job_review_nonnegative"),
        Index("ix_grading_jobs_status_created", "status", "created_at", "id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    exam_id: Mapped[str] = mapped_column(
        ForeignKey("exams.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), default="QUEUED", nullable=False)
    processed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    graded_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    needs_review_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pending_submission_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pending_question_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_message: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class SubmissionAnswer(Base):
    __tablename__ = "submission_answers"
    __table_args__ = (
        UniqueConstraint("submission_id", "question_number", name="uq_submission_question_number"),
        CheckConstraint("question_number > 0", name="ck_submission_answer_question_positive"),
        CheckConstraint("is_uncertain IN (0, 1)", name="ck_answer_uncertain_boolean"),
        CheckConstraint(
            "is_correct IS NULL OR is_correct IN (0, 1)", name="ck_answer_correct_boolean"
        ),
        CheckConstraint(
            "(is_uncertain = 1 AND uncertainty_reason IS NOT NULL "
            "AND length(trim(uncertainty_reason)) > 0) "
            "OR (is_uncertain = 0 AND uncertainty_reason IS NULL)",
            name="ck_answer_uncertainty_reason",
        ),
        CheckConstraint(
            "confidence IS NULL OR (confidence >= 0 AND confidence <= 1)",
            name="ck_answer_confidence_range",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    submission_id: Mapped[str] = mapped_column(
        ForeignKey("submissions.id", ondelete="RESTRICT"), nullable=False
    )
    question_number: Mapped[int] = mapped_column(Integer, nullable=False)
    read_option: Mapped[str | None] = mapped_column(String(1), nullable=True)
    confidence: Mapped[float | None] = mapped_column(nullable=True)
    model_version: Mapped[str | None] = mapped_column(String(140), nullable=True)
    ocr_model_version: Mapped[str | None] = mapped_column(String(120), nullable=True)
    suggestion_source: Mapped[str | None] = mapped_column(String(24), nullable=True)
    ocr_was_run: Mapped[bool | None] = mapped_column(nullable=True)
    question_located: Mapped[bool] = mapped_column(default=True, nullable=False)
    detected_printed_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    question_region: Mapped[list[float] | None] = mapped_column(JSON, nullable=True)
    question_region_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    is_uncertain: Mapped[bool] = mapped_column(default=True, nullable=False)
    uncertainty_reason: Mapped[str | None] = mapped_column(String(100), nullable=True)
    manual_override: Mapped[str | None] = mapped_column(String(8), nullable=True)
    is_correct: Mapped[bool | None] = mapped_column(nullable=True)
    submission: Mapped[Submission] = relationship(back_populates="answers")

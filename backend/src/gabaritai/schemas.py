from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_serializer, field_validator

QualityStatus = Literal["PENDING", "APPROVED", "REJECTED"]
QualityReason = Literal["BAD_ANGLE", "TOO_DARK", "CROPPED", "DAMAGED_OR_BLURRY"]
GradingStatus = Literal["PENDING_AI", "NEEDS_REVIEW", "GRADED"]
ResultStatus = Literal["GRADED", "NEEDS_REVIEW", "REJECTED"]
ManualDecision = Literal[
    "A",
    "B",
    "C",
    "D",
    "E",
    "F",
    "G",
    "H",
    "I",
    "J",
    "K",
    "L",
    "M",
    "N",
    "O",
    "P",
    "Q",
    "R",
    "S",
    "T",
    "U",
    "V",
    "W",
    "X",
    "Y",
    "Z",
    "BLANK",
    "ANNULLED",
]


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    @field_serializer(
        "created_at", "updated_at", "quality_override_at", check_fields=False, when_used="json"
    )
    def serialize_utc(self, value: datetime | None) -> str | None:
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class ExamCreate(ApiModel):
    title: str = Field(min_length=1, max_length=200)
    total_questions: int = Field(gt=0, strict=True)
    default_options_count: int = Field(default=4, ge=2, le=26, strict=True)

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("title must not be blank")
        return value


class QuestionInput(ApiModel):
    question_number: int = Field(gt=0, strict=True)
    printed_number: int | None = Field(default=None, gt=0, strict=True)
    options_count: int | None = Field(default=None, ge=2, le=26, strict=True)
    answer_key: str | None = Field(default=None, min_length=1, max_length=1)

    @field_validator("answer_key")
    @classmethod
    def uppercase_option(cls, value: str | None) -> str | None:
        if value is not None and (len(value) != 1 or not "A" <= value <= "Z"):
            raise ValueError("answer_key must be an uppercase A-Z option")
        return value


class QuestionsReplace(ApiModel):
    questions: list[QuestionInput]


class AnswerKeyQuestionInput(ApiModel):
    question_number: int = Field(gt=0, strict=True)
    printed_number: int | None = Field(default=None, gt=0, strict=True)
    options_count: int = Field(ge=2, le=26, strict=True)
    answer_key: str | None = Field(min_length=1, max_length=1)

    @field_validator("answer_key")
    @classmethod
    def uppercase_option(cls, value: str | None) -> str | None:
        if value is not None and (len(value) != 1 or not "A" <= value <= "Z"):
            raise ValueError("answer_key must be an uppercase A-Z option")
        return value


class AnswerKeyReplace(ApiModel):
    questions: list[AnswerKeyQuestionInput]


class ExamSummary(ApiModel):
    id: UUID
    title: str
    total_questions: int
    default_options_count: int
    status: Literal["DRAFT", "PUBLISHED"]
    created_at: datetime
    updated_at: datetime


class QuestionRead(ApiModel):
    id: UUID
    exam_id: UUID
    question_number: int
    printed_number: int
    options_count: int
    answer_key: str | None
    is_custom_options: bool


class ExamDetail(ExamSummary):
    questions: list[QuestionRead]


class ExamPage(ApiModel):
    items: list[ExamDetail]
    total: int
    limit: int
    offset: int


class Page(ApiModel):
    items: list[ExamSummary]
    total: int
    limit: int
    offset: int


class SubmissionSummary(ApiModel):
    id: UUID
    exam_id: UUID
    student_identifier: str
    image_url: str
    quality_gate_status: QualityStatus
    quality_failure_reasons: list[QualityReason]
    quality_override_reason: str | None = None
    quality_override_by: str | None = None
    quality_override_at: datetime | None = None
    image_revision: int = 1
    coverage_complete: bool = True
    grading_status: GradingStatus
    final_grade: float | None
    created_at: datetime
    updated_at: datetime


class SubmissionAnswerRead(ApiModel):
    id: UUID
    submission_id: UUID
    question_number: int
    read_option: str | None
    confidence: float | None
    model_version: str | None
    ocr_model_version: str | None = None
    suggestion_source: Literal["yolo_boxes", "image_analysis"] | None = None
    ocr_was_run: bool | None = None
    question_located: bool = True
    detected_printed_number: int | None = None
    question_region: list[float] | None = None
    question_region_id: str | None = None
    is_uncertain: bool
    uncertainty_reason: str | None
    manual_override: str | None
    is_correct: bool | None


class SubmissionDetail(SubmissionSummary):
    answers: list[SubmissionAnswerRead]


GradingJobStatus = Literal["QUEUED", "RUNNING", "COMPLETED", "FAILED"]


class GradingJobRead(ApiModel):
    id: UUID
    exam_id: UUID
    status: GradingJobStatus
    processed_count: int
    graded_count: int
    needs_review_count: int
    pending_submission_count: int
    pending_question_count: int
    error_message: str | None
    created_at: datetime
    updated_at: datetime


class ReviewQuestion(ApiModel):
    question_number: int
    printed_number: int
    detected_printed_number: int | None = None
    question_located: bool = True
    question_region: list[float] | None = None
    question_region_id: str | None = None
    valid_options: list[str]
    read_option: str | None
    confidence: float | None
    uncertainty_reason: str
    ocr_model_version: str | None = None
    suggestion_source: Literal["yolo_boxes", "image_analysis"] | None = None
    ocr_was_run: bool | None = None


class DetectedQuestionRegion(ApiModel):
    id: str = Field(min_length=1, max_length=40)
    detected_printed_number: int | None = None
    region: list[float] = Field(min_length=4, max_length=4)


class ReviewQueueItem(ApiModel):
    submission_id: UUID
    student_identifier: str
    image_url: str
    image_revision: int = 1
    coverage_complete: bool = True
    missing_printed_numbers: list[int] = Field(default_factory=list)
    question_regions: list[DetectedQuestionRegion] = Field(default_factory=list)
    questions: list[ReviewQuestion]


class ReviewQueue(ApiModel):
    pending_submission_count: int
    pending_question_count: int
    items: list[ReviewQueueItem]


class ResolveAnswer(ApiModel):
    decision: ManualDecision


class QualityOverrideRequest(ApiModel):
    justification: str = Field(min_length=8, max_length=500)
    responsible_name: str = Field(min_length=2, max_length=120)
    expected_image_revision: int = Field(ge=1, strict=True)

    @field_validator("justification", "responsible_name")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("This field cannot be blank")
        return normalized


class QuestionLinkRequest(ApiModel):
    region_id: str = Field(min_length=1, max_length=40)
    expected_image_revision: int = Field(ge=1, strict=True)


class GradingResult(ApiModel):
    question_number: int
    read_option: str | None
    confidence: float | None
    is_uncertain: bool
    uncertainty_reason: str | None
    model_version: str
    ocr_model_version: str | None = None
    suggestion_source: Literal["yolo_boxes", "image_analysis"] | None = None
    ocr_was_run: bool | None = None
    question_located: bool = True
    detected_printed_number: int | None = None
    question_region: list[float] | None = None
    question_region_id: str | None = None
    detected_question_regions: list[DetectedQuestionRegion] = Field(default_factory=list)


class SubmissionPage(ApiModel):
    items: list[SubmissionSummary]
    total: int
    limit: int
    offset: int


class ExamResultsSummary(ApiModel):
    total_submissions: int
    graded_count: int
    rejected_count: int
    needs_review_count: int
    average_grade: float | None
    highest_grade: float | None
    lowest_grade: float | None


class ExamResultItem(ApiModel):
    id: UUID
    student_identifier: str
    status: ResultStatus
    final_grade: float | None
    correct_count: int | None
    total_questions: int
    percentage: float | None


class ExamResultsPage(ApiModel):
    items: list[ExamResultItem]
    total: int
    limit: int
    offset: int


class ResultQuestion(ApiModel):
    question_number: int
    printed_number: int
    read_option: str | None
    manual_override: str | None
    effective_option: str | None
    correct_option: str | None
    is_correct: bool | None
    confidence: float | None
    uncertainty_reason: str | None
    model_version: str | None
    ocr_model_version: str | None = None
    suggestion_source: Literal["yolo_boxes", "image_analysis"] | None = None
    ocr_was_run: bool | None = None


class SubmissionResultDetail(SubmissionSummary):
    status: ResultStatus
    correct_count: int | None
    total_questions: int
    percentage: float | None
    questions: list[ResultQuestion]


class BatchSubmissionItem(ApiModel):
    index: int
    submission: SubmissionSummary


class BatchSubmissionError(ApiModel):
    index: int
    code: str
    message: str


class BatchSubmissionResult(ApiModel):
    items: list[BatchSubmissionItem]
    errors: list[BatchSubmissionError]


class ErrorDetail(ApiModel):
    field: str | None = None
    code: str
    message: str


class ErrorResponse(ApiModel):
    code: str
    message: str
    details: list[ErrorDetail]
    request_id: str


class ApiError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: list[dict[str, Any]] | None = None,
    ):
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or []
        super().__init__(message)

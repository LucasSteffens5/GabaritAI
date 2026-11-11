import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import BinaryIO, Literal, Protocol
from uuid import uuid4

from PIL import Image, UnidentifiedImageError
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, selectinload

from gabaritai.config import Settings
from gabaritai.models import Exam, ExamQuestion, Submission, utc_now
from gabaritai.schemas import AnswerKeyQuestionInput, ApiError, ExamCreate, QuestionInput


class StoredImage:
    def __init__(self, key: str, media_type: str):
        self.key = key
        self.media_type = media_type


class ImageStorage(Protocol):
    def save(self, content: bytes, media_type: str) -> StoredImage: ...
    def open(self, key: str) -> BinaryIO: ...
    def delete(self, key: str) -> None: ...
    def check(self) -> None: ...


class LocalImageStorage:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        candidate = (self.root / key).resolve()
        if candidate.parent != self.root or Path(key).name != key:
            raise ApiError(404, "NOT_FOUND", "Imagem não encontrada.")
        return candidate

    def save(self, content: bytes, media_type: str) -> StoredImage:
        extension = {"image/jpeg": ".jpg", "image/png": ".png"}[media_type]
        key = f"{uuid4()}{extension}"
        target = self._path(key)
        temporary = target.with_suffix(target.suffix + ".tmp")
        try:
            temporary.write_bytes(content)
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
        return StoredImage(key, media_type)

    def open(self, key: str) -> BinaryIO:
        try:
            return self._path(key).open("rb")
        except FileNotFoundError as error:
            raise ApiError(
                503, "DEPENDENCY_UNAVAILABLE", "A imagem armazenada não está disponível."
            ) from error

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def check(self) -> None:
        probe = self.root / f".health-{uuid4()}"
        probe.touch()
        probe.unlink()


def validate_image(content: bytes, declared_type: str | None, settings: Settings) -> str:
    if len(content) > settings.max_upload_bytes:
        raise ApiError(413, "UPLOAD_TOO_LARGE", "A imagem excede o limite de 10 MiB.")
    try:
        with Image.open(BytesIO(content)) as image:
            media_type = Image.MIME.get(image.format or "")
            if media_type not in {"image/jpeg", "image/png"}:
                raise ApiError(415, "UNSUPPORTED_IMAGE_TYPE", "Envie uma imagem JPEG ou PNG.")
            if declared_type and declared_type != media_type:
                raise ApiError(
                    415, "UNSUPPORTED_IMAGE_TYPE", "O tipo declarado não corresponde à imagem."
                )
            if getattr(image, "n_frames", 1) != 1:
                raise ApiError(422, "VALIDATION_ERROR", "Imagens animadas não são aceitas.")
            width, height = image.size
            if width <= 0 or height <= 0 or width * height > settings.max_image_pixels:
                raise ApiError(
                    422, "VALIDATION_ERROR", "As dimensões da imagem excedem o limite permitido."
                )
            image.load()
            return media_type
    except ApiError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise ApiError(
            422, "VALIDATION_ERROR", "O arquivo não contém uma imagem válida."
        ) from error


def option_letter_is_valid(value: str | None, options_count: int) -> bool:
    return value is None or (len(value) == 1 and "A" <= value <= chr(ord("A") + options_count - 1))


def create_exam(session: Session, payload: ExamCreate) -> Exam:
    exam = Exam(**payload.model_dump())
    exam.questions = [
        ExamQuestion(
            question_number=question_number,
            options_count=exam.default_options_count,
            answer_key=None,
            is_custom_options=False,
        )
        for question_number in range(1, exam.total_questions + 1)
    ]
    session.add(exam)
    session.commit()
    return exam


def begin_write(session: Session) -> None:
    if session.bind is not None and session.bind.dialect.name == "sqlite":
        session.execute(text("BEGIN IMMEDIATE"))


def replace_questions(session: Session, exam_id: str, questions: list[QuestionInput]) -> Exam:
    begin_write(session)
    exam = session.scalar(
        select(Exam).where(Exam.id == exam_id).options(selectinload(Exam.questions))
    )
    if exam is None:
        raise ApiError(404, "NOT_FOUND", "Prova não encontrada.")
    if exam.status != "DRAFT":
        raise ApiError(409, "STATE_CONFLICT", "Provas publicadas não podem ser alteradas.")
    seen: set[int] = set()
    supplied: dict[int, QuestionInput] = {}
    for input_question in questions:
        if (
            input_question.question_number > exam.total_questions
            or input_question.question_number in seen
        ):
            raise ApiError(422, "VALIDATION_ERROR", "Número de questão duplicado ou fora da prova.")
        seen.add(input_question.question_number)
        options_count = input_question.options_count or exam.default_options_count
        if not option_letter_is_valid(input_question.answer_key, options_count):
            raise ApiError(422, "VALIDATION_ERROR", "O gabarito não pertence às opções da questão.")
        supplied[input_question.question_number] = input_question
    existing = {question.question_number: question for question in exam.questions}
    changed = False
    for question_number in range(1, exam.total_questions + 1):
        replacement = supplied.get(question_number)
        options_count = (
            replacement.options_count or exam.default_options_count
            if replacement is not None
            else exam.default_options_count
        )
        answer_key = replacement.answer_key if replacement is not None else None
        saved_question = existing.get(question_number)
        if saved_question is None:
            changed = True
            exam.questions.append(
                ExamQuestion(
                    question_number=question_number,
                    options_count=options_count,
                    answer_key=answer_key,
                    is_custom_options=options_count != exam.default_options_count,
                )
            )
        else:
            if (
                saved_question.options_count,
                saved_question.answer_key,
                saved_question.is_custom_options,
            ) != (
                options_count,
                answer_key,
                options_count != exam.default_options_count,
            ):
                changed = True
            saved_question.options_count = options_count
            saved_question.answer_key = answer_key
            saved_question.is_custom_options = options_count != exam.default_options_count
    if changed:
        exam.updated_at = utc_now()
    session.commit()
    session.refresh(exam)
    return exam


def replace_answer_key(
    session: Session, exam_id: str, questions: list[AnswerKeyQuestionInput]
) -> Exam:
    begin_write(session)
    exam = session.scalar(
        select(Exam).where(Exam.id == exam_id).options(selectinload(Exam.questions))
    )
    if exam is None:
        raise ApiError(404, "NOT_FOUND", "Prova não encontrada.")
    if exam.status != "DRAFT":
        raise ApiError(409, "STATE_CONFLICT", "Provas publicadas não podem ser alteradas.")
    question_by_number = {question.question_number: question for question in exam.questions}
    supplied_numbers = [question.question_number for question in questions]
    expected_numbers = set(range(1, exam.total_questions + 1))
    if (
        len(supplied_numbers) != len(set(supplied_numbers))
        or set(supplied_numbers) != expected_numbers
    ):
        session.rollback()
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "Envie exatamente uma configuração para cada questão da prova.",
            [
                {
                    "field": "questions",
                    "code": "INVALID_QUESTION_SET",
                    "message": "Questões ausentes, duplicadas ou fora da prova.",
                }
            ],
        )
    for question_input in questions:
        if not option_letter_is_valid(question_input.answer_key, question_input.options_count):
            session.rollback()
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "O gabarito não pertence às opções da questão.",
                [
                    {
                        "field": f"questions.{question_input.question_number - 1}.answer_key",
                        "code": "INVALID_OPTION",
                        "message": "A alternativa não pertence à questão.",
                    }
                ],
            )
    changed = False
    for question_input in questions:
        question = question_by_number.get(question_input.question_number)
        if question is None:
            session.rollback()
            raise ApiError(422, "VALIDATION_ERROR", "A matriz da prova está incompleta.")
        is_custom_options = question_input.options_count != exam.default_options_count
        if (question.options_count, question.answer_key, question.is_custom_options) != (
            question_input.options_count,
            question_input.answer_key,
            is_custom_options,
        ):
            question.options_count = question_input.options_count
            question.answer_key = question_input.answer_key
            question.is_custom_options = is_custom_options
            changed = True
    if changed:
        exam.updated_at = utc_now()
    session.commit()
    session.refresh(exam)
    return exam


def publish_exam(session: Session, exam_id: str) -> Exam:
    begin_write(session)
    exam = session.scalar(
        select(Exam).where(Exam.id == exam_id).options(selectinload(Exam.questions))
    )
    if exam is None:
        raise ApiError(404, "NOT_FOUND", "Prova não encontrada.")
    if exam.status == "PUBLISHED":
        return exam
    numbers = sorted(question.question_number for question in exam.questions)
    if numbers != list(range(1, exam.total_questions + 1)):
        raise ApiError(422, "VALIDATION_ERROR", "A prova precisa conter todas as questões.")
    if any(
        not option_letter_is_valid(question.answer_key, question.options_count)
        or question.answer_key is None
        for question in exam.questions
    ):
        raise ApiError(422, "VALIDATION_ERROR", "Todas as questões precisam de um gabarito válido.")
    exam.status = "PUBLISHED"
    session.commit()
    session.refresh(exam)
    return exam


def list_exams(session: Session, limit: int, offset: int) -> tuple[list[Exam], int]:
    total = session.scalar(select(func.count()).select_from(Exam)) or 0
    items = list(
        session.scalars(
            select(Exam)
            .options(selectinload(Exam.questions))
            .order_by(Exam.created_at.desc(), Exam.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    for exam in items:
        exam.questions.sort(key=lambda question: question.question_number)
    return items, total


def get_exam(session: Session, exam_id: str) -> Exam:
    exam = session.scalar(
        select(Exam).where(Exam.id == exam_id).options(selectinload(Exam.questions))
    )
    if exam is None:
        raise ApiError(404, "NOT_FOUND", "Prova não encontrada.")
    exam.questions.sort(key=lambda question: question.question_number)
    return exam


def list_submissions(
    session: Session, exam_id: str, limit: int, offset: int
) -> tuple[list[Submission], int]:
    if session.get(Exam, exam_id) is None:
        raise ApiError(404, "NOT_FOUND", "Prova não encontrada.")
    statement = select(Submission).where(Submission.exam_id == exam_id)
    total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
    items = list(
        session.scalars(
            statement.order_by(Submission.created_at.desc(), Submission.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return items, total


def confidence_is_valid(confidence: float | None) -> bool:
    return confidence is None or (math.isfinite(confidence) and 0 <= confidence <= 1)


@dataclass(frozen=True)
class ImageInput:
    content: bytes
    media_type: str
    contract_version: str
    original_filename: str | None = None


@dataclass(frozen=True)
class QuestionInputContract:
    question_number: int
    options_count: int


@dataclass(frozen=True)
class QualityGateResult:
    contract_version: str
    model_version: str
    status: Literal["APPROVED", "REJECTED"]
    failure_reasons: tuple[str, ...]
    parameters: dict[str, object]


@dataclass(frozen=True)
class ReadAnswer:
    question_number: int
    option: str | None
    confidence: float | None
    is_uncertain: bool
    uncertainty_reason: str | None


@dataclass(frozen=True)
class AnswerReadResult:
    contract_version: str
    model_version: str
    parameters: dict[str, object]
    answers: tuple[ReadAnswer, ...]


class ServiceNotConfigured(Exception):
    pass


class UnsupportedInferenceInput(Exception):
    pass


class InferenceTimeout(Exception):
    pass


class InvalidInferenceResult(Exception):
    pass


class IImageQualityGate(Protocol):
    def evaluate(self, image: ImageInput) -> QualityGateResult: ...


QualityGateService = IImageQualityGate


class StubImageQualityGate:
    def evaluate(self, image: ImageInput) -> QualityGateResult:
        filename = (image.original_filename or "").replace("\\", "/").rsplit("/", 1)[-1]
        base_name = filename.rsplit(".", 1)[0].casefold()
        reasons = tuple(
            reason
            for reason in ("BAD_ANGLE", "TOO_DARK", "CROPPED", "DAMAGED_OR_BLURRY")
            if f"[{reason.lower()}]" in base_name
        )
        return QualityGateResult(
            contract_version=image.contract_version,
            model_version="stub-1",
            status="REJECTED" if reasons else "APPROVED",
            failure_reasons=reasons,
            parameters={},
        )


class AnswerReader(Protocol):
    def read(
        self, image: ImageInput, questions: Sequence[QuestionInputContract]
    ) -> AnswerReadResult: ...


def validate_quality_result(result: QualityGateResult) -> QualityGateResult:
    valid_reasons = {"BAD_ANGLE", "TOO_DARK", "CROPPED", "DAMAGED_OR_BLURRY"}
    if not result.contract_version or not result.model_version:
        raise InvalidInferenceResult("model and contract versions are required")
    if result.status not in {"APPROVED", "REJECTED"}:
        raise InvalidInferenceResult("quality result contains an invalid status")
    if result.status == "REJECTED" and not result.failure_reasons:
        raise InvalidInferenceResult("rejected quality results require a reason")
    if result.status == "APPROVED" and result.failure_reasons:
        raise InvalidInferenceResult("approved quality results cannot contain failure reasons")
    if (
        len(set(result.failure_reasons)) != len(result.failure_reasons)
        or not set(result.failure_reasons) <= valid_reasons
    ):
        raise InvalidInferenceResult("quality result contains invalid failure reasons")
    try:
        json.dumps(result.parameters, allow_nan=False)
    except (TypeError, ValueError) as error:
        raise InvalidInferenceResult("quality result parameters must be JSON values") from error
    return result


def validate_answer_result(
    result: AnswerReadResult, questions: Sequence[QuestionInputContract]
) -> AnswerReadResult:
    if not result.contract_version or not result.model_version:
        raise InvalidInferenceResult("model and contract versions are required")
    try:
        json.dumps(result.parameters, allow_nan=False)
    except (TypeError, ValueError) as error:
        raise InvalidInferenceResult("answer result parameters must be JSON values") from error
    question_map = {question.question_number: question for question in questions}
    if any(
        question.question_number < 1 or not 2 <= question.options_count <= 26
        for question in questions
    ):
        raise InvalidInferenceResult("question input contains invalid constraints")
    seen: set[int] = set()
    for answer in result.answers:
        question = question_map.get(answer.question_number)
        if question is None or answer.question_number in seen:
            raise InvalidInferenceResult("answer result contains an unknown or duplicate question")
        seen.add(answer.question_number)
        if not option_letter_is_valid(answer.option, question.options_count):
            raise InvalidInferenceResult("answer result contains an invalid option")
        if not confidence_is_valid(answer.confidence):
            raise InvalidInferenceResult("answer result contains invalid confidence")
        if answer.is_uncertain != bool(answer.uncertainty_reason):
            raise InvalidInferenceResult("uncertain answers require a reason")
    return result

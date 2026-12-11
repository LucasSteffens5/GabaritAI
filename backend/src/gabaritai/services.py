import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import BinaryIO, Literal, Protocol, cast
from uuid import uuid4

import cv2
import numpy as np
from PIL import Image, UnidentifiedImageError
from PIL.ImageOps import exif_transpose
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
            printed_number=question_number,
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
    seen_printed: set[int] = set()
    supplied: dict[int, QuestionInput] = {}
    for input_question in questions:
        if (
            input_question.question_number > exam.total_questions
            or input_question.question_number in seen
        ):
            raise ApiError(422, "VALIDATION_ERROR", "Número de questão duplicado ou fora da prova.")
        seen.add(input_question.question_number)
        if input_question.printed_number is not None:
            if input_question.printed_number in seen_printed:
                raise ApiError(
                    422, "VALIDATION_ERROR", "O número impresso deve ser único na prova."
                )
            seen_printed.add(input_question.printed_number)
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
        printed_number = (
            replacement.printed_number
            if replacement is not None and replacement.printed_number is not None
            else saved_question.printed_number
            if saved_question is not None
            else question_number
        )
        if saved_question is None:
            changed = True
            exam.questions.append(
                ExamQuestion(
                    question_number=question_number,
                    printed_number=printed_number,
                    options_count=options_count,
                    answer_key=answer_key,
                    is_custom_options=options_count != exam.default_options_count,
                )
            )
        else:
            if (
                saved_question.options_count,
                saved_question.printed_number,
                saved_question.answer_key,
                saved_question.is_custom_options,
            ) != (
                options_count,
                printed_number,
                answer_key,
                options_count != exam.default_options_count,
            ):
                changed = True
            saved_question.options_count = options_count
            saved_question.printed_number = printed_number
            saved_question.answer_key = answer_key
            saved_question.is_custom_options = options_count != exam.default_options_count
    printed_values = [question.printed_number for question in exam.questions]
    if len(printed_values) != len(set(printed_values)):
        session.rollback()
        raise ApiError(422, "VALIDATION_ERROR", "O número impresso deve ser único na prova.")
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
    printed_numbers = [
        question_input.printed_number
        if question_input.printed_number is not None
        else question_by_number[question_input.question_number].printed_number
        for question_input in questions
    ]
    if len(printed_numbers) != len(set(printed_numbers)):
        session.rollback()
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "O número impresso deve ser inteiro positivo e único por prova.",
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
        printed_number = question_input.printed_number or question.printed_number
        if (
            question.options_count,
            question.printed_number,
            question.answer_key,
            question.is_custom_options,
        ) != (
            question_input.options_count,
            printed_number,
            question_input.answer_key,
            is_custom_options,
        ):
            question.options_count = question_input.options_count
            question.printed_number = printed_number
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


class OpenCVImageQualityGate:
    """Evaluate document framing and readability using local CPU image operations."""

    contract_version = "1"
    model_version = "opencv-quality-gate-5"
    analysis_size = (1200, 1200)
    minimum_page_area = 0.15
    minimum_frame_margin = 0.01
    minimum_print_frame_margin = 0.015
    minimum_partial_page_occupancy = 0.15
    minimum_partial_frame_margin_ratio = 0.02
    minimum_partial_supported_edges = 3
    minimum_background_frame_texture_ratio = 0.10
    maximum_partial_rotation_degrees = 4.0
    minimum_partial_bottom_luminance = 130.0
    minimum_partial_bottom_bright_ratio = 0.45
    minimum_ink_pixels_for_partial_page = 100
    minimum_frame_ink_pixels = 40
    minimum_page_boundary_contrast = 4.0
    minimum_page_boundary_near_support_ratio = 0.25
    minimum_page_boundary_support_ratio = 0.35
    maximum_rotation_degrees = 12.0
    maximum_corner_deviation_degrees = 18.0
    maximum_opposite_edge_ratio = 1.35
    minimum_page_luminance = 115.0
    minimum_local_luminance = 125.0
    minimum_shadow_luminance_delta = 45.0
    minimum_sharpness = 24.0
    minimum_print_contrast = 12
    minimum_print_pixel_ratio = 0.001

    def evaluate(self, image: ImageInput) -> QualityGateResult:
        with Image.open(BytesIO(image.content)) as source:
            source.load()
            decoded = exif_transpose(source).convert("RGB")
        decoded.thumbnail(self.analysis_size, Image.Resampling.LANCZOS)
        rgb = np.asarray(decoded)
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        detected_page = self._find_page(gray)

        if detected_page is None:
            reasons, metrics = self._evaluate_partial_page(gray, rgb)
            parameters: dict[str, object] = {
                "analysis_size": list(reversed(decoded.size)),
                "contour_confirmed": False,
                "outline_detection_method": "not_confirmed",
                "metrics": metrics,
                "thresholds": self._thresholds(),
            }
        else:
            page, detection_method = detected_page
            reasons, metrics = self._evaluate_page(gray, page, rgb)
            parameters = {
                "analysis_size": list(reversed(decoded.size)),
                "contour_confirmed": True,
                "outline_detection_method": detection_method,
                "metrics": metrics,
                "thresholds": self._thresholds(),
            }

        ordered_reasons = tuple(
            reason
            for reason in ("BAD_ANGLE", "TOO_DARK", "CROPPED", "DAMAGED_OR_BLURRY")
            if reason in reasons
        )
        return QualityGateResult(
            contract_version=self.contract_version,
            model_version=self.model_version,
            status="REJECTED" if ordered_reasons else "APPROVED",
            failure_reasons=ordered_reasons,
            parameters=parameters,
        )

    def _thresholds(self) -> dict[str, object]:
        return {
            "minimum_page_area": self.minimum_page_area,
            "minimum_frame_margin": self.minimum_frame_margin,
            "minimum_print_frame_margin": self.minimum_print_frame_margin,
            "minimum_partial_page_occupancy": self.minimum_partial_page_occupancy,
            "minimum_partial_frame_margin_ratio": self.minimum_partial_frame_margin_ratio,
            "minimum_partial_supported_edges": self.minimum_partial_supported_edges,
            "minimum_background_frame_texture_ratio": self.minimum_background_frame_texture_ratio,
            "minimum_page_boundary_contrast": self.minimum_page_boundary_contrast,
            "minimum_page_boundary_near_support_ratio": (
                self.minimum_page_boundary_near_support_ratio
            ),
            "minimum_page_boundary_support_ratio": self.minimum_page_boundary_support_ratio,
            "page_boundary_sample_offset_ratios": [0.008, 0.016],
            "minimum_edge_support_ratio": 0.60,
            "edge_support_radius_pixels": 10,
            "maximum_rotation_degrees": self.maximum_rotation_degrees,
            "maximum_partial_rotation_degrees": self.maximum_partial_rotation_degrees,
            "maximum_corner_deviation_degrees": self.maximum_corner_deviation_degrees,
            "maximum_opposite_edge_ratio": self.maximum_opposite_edge_ratio,
            "minimum_page_luminance": self.minimum_page_luminance,
            "minimum_local_luminance": self.minimum_local_luminance,
            "minimum_shadow_luminance_delta": self.minimum_shadow_luminance_delta,
            "minimum_sharpness": self.minimum_sharpness,
            "minimum_print_contrast": self.minimum_print_contrast,
            "minimum_print_pixel_ratio": self.minimum_print_pixel_ratio,
        }

    @classmethod
    def _find_page(cls, gray: np.ndarray) -> tuple[np.ndarray, str] | None:
        height, width = gray.shape
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        raw_edges = cv2.Canny(blurred, 8, 25)
        edges = cv2.dilate(
            raw_edges,
            cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)),
            iterations=2,
        )
        edges = cv2.morphologyEx(
            edges,
            cv2.MORPH_CLOSE,
            cv2.getStructuringElement(cv2.MORPH_RECT, (11, 11)),
            iterations=2,
        )
        contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        minimum_area = width * height * cls.minimum_page_area

        candidates: list[tuple[float, np.ndarray]] = []
        for contour in contours:
            area = cv2.contourArea(contour)
            if area < minimum_area or area >= width * height * 0.95:
                continue
            hull = cv2.convexHull(contour)
            perimeter = cv2.arcLength(hull, True)
            polygon = cv2.approxPolyDP(hull, perimeter * 0.02, True)
            if len(polygon) == 4 and cv2.isContourConvex(polygon):
                candidates.append(
                    (cv2.contourArea(polygon), polygon.reshape(4, 2).astype(np.float32))
                )

        edges_by_distance = cv2.distanceTransform(cv2.bitwise_not(raw_edges), cv2.DIST_L2, 3)
        verified: list[tuple[float, np.ndarray]] = []
        for _, corners in sorted(candidates, key=lambda candidate: candidate[0], reverse=True):
            ordered = cls._order_corners(corners)
            support = cls._edge_support_scores(edges_by_distance, ordered)
            if min(support) >= 0.60 and cls._has_page_boundary_support(gray, ordered):
                area_ratio = cv2.contourArea(ordered) / (width * height)
                verified.append((area_ratio * min(support), ordered))

        if verified:
            return max(verified, key=lambda candidate: candidate[0])[1], "edge_contours"
        line_candidate = cls._find_page_from_lines(gray)
        return (line_candidate, "hough_lines") if line_candidate is not None else None

    @staticmethod
    def _order_corners(corners: np.ndarray) -> np.ndarray:
        center = corners.mean(axis=0)
        angles = np.arctan2(corners[:, 1] - center[1], corners[:, 0] - center[0])
        ordered = corners[np.argsort(angles)]
        start = int(np.argmin(ordered.sum(axis=1)))
        ordered = np.roll(ordered, -start, axis=0)
        if ordered[1, 0] < ordered[-1, 0]:
            ordered = ordered[[0, 3, 2, 1]]
        return ordered.astype(np.float32)

    @staticmethod
    def _edge_support_scores(distance_map: np.ndarray, corners: np.ndarray) -> list[float]:
        height, width = distance_map.shape
        support_scores: list[float] = []
        for index in range(4):
            start = corners[index]
            end = corners[(index + 1) % 4]
            length = float(np.linalg.norm(end - start))
            sample_count = max(20, int(length / 8))
            positions = np.linspace(0.05, 0.95, sample_count)
            points = start[None, :] + positions[:, None] * (end - start)[None, :]
            xs = np.clip(np.rint(points[:, 0]).astype(int), 0, width - 1)
            ys = np.clip(np.rint(points[:, 1]).astype(int), 0, height - 1)
            support_scores.append(float(np.mean(distance_map[ys, xs] <= 10.0)))
        return support_scores

    @classmethod
    def _has_page_boundary_support(cls, gray: np.ndarray, corners: np.ndarray) -> bool:
        height, width = gray.shape
        minimum_dimension = min(height, width)
        near_offset = max(3, int(round(minimum_dimension * 0.008)))
        far_offset = max(3, int(round(minimum_dimension * 0.016)))
        center = corners.mean(axis=0)
        polarity: int | None = None

        for index in range(4):
            start = corners[index]
            end = corners[(index + 1) % 4]
            midpoint = (start + end) / 2.0
            inward = center - midpoint
            inward /= np.linalg.norm(inward)
            positions = np.linspace(0.15, 0.85, 60)
            edge_points = start[None, :] + positions[:, None] * (end - start)[None, :]
            contrasts: list[np.ndarray] = []
            for offset in (near_offset, far_offset):
                inside = edge_points + inward[None, :] * offset
                outside = edge_points - inward[None, :] * offset
                inside_values = cls._sample_gray(gray, inside)
                outside_values = cls._sample_gray(gray, outside)
                contrasts.append(inside_values.astype(np.float32) - outside_values)
            near_contrast, far_contrast = contrasts
            near_supported = np.abs(near_contrast) >= cls.minimum_page_boundary_contrast
            far_supported = np.abs(far_contrast) >= cls.minimum_page_boundary_contrast
            near_support_ratio = float(np.mean(near_supported))
            far_support_ratio = float(np.mean(far_supported))
            if (
                near_support_ratio < cls.minimum_page_boundary_near_support_ratio
                or far_support_ratio < cls.minimum_page_boundary_support_ratio
            ):
                return False
            if near_support_ratio >= 0.5 and far_support_ratio >= 0.5:
                near_polarity = 1 if float(np.median(near_contrast[near_supported])) > 0 else -1
                far_polarity = 1 if float(np.median(far_contrast[far_supported])) > 0 else -1
                if near_polarity != far_polarity:
                    return False
            side_polarity = 1 if float(np.median(far_contrast[far_supported])) > 0 else -1
            if polarity is not None and side_polarity != polarity:
                return False
            polarity = side_polarity
        return True

    @staticmethod
    def _sample_gray(gray: np.ndarray, points: np.ndarray) -> np.ndarray:
        height, width = gray.shape
        xs = np.clip(np.rint(points[:, 0]).astype(int), 0, width - 1)
        ys = np.clip(np.rint(points[:, 1]).astype(int), 0, height - 1)
        return cast(np.ndarray, gray[ys, xs])

    @staticmethod
    def _orientation_distance(first: float, second: float) -> float:
        difference = abs(first - second)
        return min(difference, 180.0 - difference)

    @classmethod
    def _find_page_from_lines(cls, gray: np.ndarray) -> np.ndarray | None:
        height, width = gray.shape
        minimum_dimension = min(height, width)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        edges = cv2.Canny(blurred, 4, 12)
        segments = cv2.HoughLinesP(
            edges,
            1,
            np.pi / 720,
            threshold=40,
            minLineLength=int(minimum_dimension * 0.28),
            maxLineGap=35,
        )
        if segments is None:
            return None

        raw_lines: list[tuple[float, float, float]] = []
        for segment in segments[:, 0]:
            x1, y1, x2, y2 = map(float, segment)
            dx, dy = x2 - x1, y2 - y1
            length = float(np.hypot(dx, dy))
            angle = float(np.degrees(np.arctan2(dy, dx)))
            if angle > 90.0:
                angle -= 180.0
            elif angle <= -90.0:
                angle += 180.0
            radians = np.radians(angle)
            normal = np.array([-np.sin(radians), np.cos(radians)])
            distance = float(np.dot(normal, np.array([x1, y1])))
            raw_lines.append((angle, distance, length))

        lines: list[tuple[float, float, float]] = []
        for line in sorted(raw_lines, key=lambda candidate: candidate[2], reverse=True)[:300]:
            angle, distance, length = line
            duplicate_index = next(
                (
                    index
                    for index, existing in enumerate(lines)
                    if cls._orientation_distance(angle, existing[0]) < 3.0
                    and abs(distance - existing[1]) < 10.0
                ),
                None,
            )
            if duplicate_index is None:
                lines.append(line)
            elif length > lines[duplicate_index][2]:
                lines[duplicate_index] = line
        lines = sorted(lines, key=lambda candidate: candidate[2], reverse=True)[:30]
        if len(lines) < 4:
            return None

        edge_distances = cv2.distanceTransform(cv2.bitwise_not(edges), cv2.DIST_L2, 3)
        parallel_pairs: list[tuple[tuple[float, float, float], tuple[float, float, float]]] = []
        for index, first in enumerate(lines):
            for second in lines[index + 1 :]:
                angle_distance = cls._orientation_distance(first[0], second[0])
                if angle_distance <= 12.0 and abs(first[1] - second[1]) >= minimum_dimension * 0.35:
                    parallel_pairs.append((first, second))
        parallel_pairs = sorted(
            parallel_pairs,
            key=lambda pair: min(pair[0][2], pair[1][2]),
            reverse=True,
        )[:60]

        def intersection(
            first: tuple[float, float, float], second: tuple[float, float, float]
        ) -> np.ndarray | None:
            first_angle = np.radians(first[0])
            second_angle = np.radians(second[0])
            first_normal = np.array([-np.sin(first_angle), np.cos(first_angle)])
            second_normal = np.array([-np.sin(second_angle), np.cos(second_angle)])
            determinant = float(
                first_normal[0] * second_normal[1] - second_normal[0] * first_normal[1]
            )
            if abs(determinant) < 0.1:
                return None
            x = (first[1] * second_normal[1] - second[1] * first_normal[1]) / determinant
            y = (first_normal[0] * second[1] - second_normal[0] * first[1]) / determinant
            return np.array([x, y], dtype=np.float64)

        candidates: list[tuple[float, np.ndarray]] = []
        minimum_area = width * height * cls.minimum_page_area
        minimum_margin = minimum_dimension * cls.minimum_frame_margin
        for pair_index, (first_a, first_b) in enumerate(parallel_pairs):
            first_angle = (first_a[0] + first_b[0]) / 2.0
            for second_a, second_b in parallel_pairs[pair_index + 1 :]:
                second_angle = (second_a[0] + second_b[0]) / 2.0
                cross_angle = cls._orientation_distance(first_angle, second_angle)
                if not 65.0 <= cross_angle <= 115.0:
                    continue

                corners = [
                    intersection(first_a, second_a),
                    intersection(first_a, second_b),
                    intersection(first_b, second_b),
                    intersection(first_b, second_a),
                ]
                if any(corner is None for corner in corners):
                    continue
                points = np.asarray(corners, dtype=np.float32)
                if not np.isfinite(points).all():
                    continue
                center = points.mean(axis=0)
                points = points[
                    np.argsort(np.arctan2(points[:, 1] - center[1], points[:, 0] - center[0]))
                ]
                points = np.roll(points, -int(np.argmin(points.sum(axis=1))), axis=0)
                if points[1, 0] < points[-1, 0]:
                    points = points[[0, 3, 2, 1]]
                if not cv2.isContourConvex(points):
                    continue

                area = cv2.contourArea(points)
                if area < minimum_area or area >= width * height * 0.95:
                    continue
                margins = np.minimum(
                    np.minimum(points[:, 0], width - 1 - points[:, 0]),
                    np.minimum(points[:, 1], height - 1 - points[:, 1]),
                )
                if float(np.min(margins)) < minimum_margin:
                    continue

                lengths = np.linalg.norm(np.roll(points, -1, axis=0) - points, axis=1)
                opposite_ratio_a = max(lengths[0], lengths[2]) / min(lengths[0], lengths[2])
                opposite_ratio_b = max(lengths[1], lengths[3]) / min(lengths[1], lengths[3])
                aspect_ratio = max(
                    float((lengths[0] + lengths[2]) / (lengths[1] + lengths[3])),
                    float((lengths[1] + lengths[3]) / (lengths[0] + lengths[2])),
                )
                if opposite_ratio_a > 2.0 or opposite_ratio_b > 2.0 or aspect_ratio > 2.0:
                    continue

                support = cls._edge_support_scores(edge_distances, points)
                if min(support) >= 0.60 and cls._has_page_boundary_support(gray, points):
                    candidates.append((area * min(support), points))

        if not candidates:
            return None
        return max(candidates, key=lambda candidate: candidate[0])[1]

    def _evaluate_page(
        self, gray: np.ndarray, corners: np.ndarray, rgb: np.ndarray
    ) -> tuple[set[str], dict[str, float]]:
        height, width = gray.shape
        reasons: set[str] = set()
        margins = np.minimum(
            np.minimum(corners[:, 0], width - 1 - corners[:, 0]),
            np.minimum(corners[:, 1], height - 1 - corners[:, 1]),
        )
        angle_reasons, angle_metrics = self._angle_metrics(corners)
        reasons.update(angle_reasons)
        warped = self._rectify(gray, corners)
        content_top = int(round(warped.shape[0] * 0.02))
        content_bottom = int(round(warped.shape[0] * 0.98))
        content_left = int(round(warped.shape[1] * 0.02))
        content_right = int(round(warped.shape[1] * 0.98))
        content_page = warped[content_top:content_bottom, content_left:content_right]
        printed_mask = self._printed_ink_mask(content_page)
        printed_pixels = np.argwhere(printed_mask)
        if len(printed_pixels):
            printed_y_min, printed_x_min = printed_pixels.min(axis=0)
            printed_y_max, printed_x_max = printed_pixels.max(axis=0)
            content_margins = (
                (content_left + printed_x_min) / warped.shape[1],
                (warped.shape[1] - 1 - (content_left + printed_x_max)) / warped.shape[1],
                (content_top + printed_y_min) / warped.shape[0],
                (warped.shape[0] - 1 - (content_top + printed_y_max)) / warped.shape[0],
            )
            if min(content_margins) < self.minimum_print_frame_margin:
                reasons.add("CROPPED")
        else:
            content_margins = (1.0, 1.0, 1.0, 1.0)
        printed_support = self._printed_support(printed_mask)
        lighting_reasons, lighting_metrics = self._lighting_metrics(content_page, printed_support)
        reasons.update(lighting_reasons)
        skin_metrics = self._skin_occlusion_metrics(rgb, np.zeros(gray.shape, dtype=bool))
        skin_metrics["skin_at_frame"] = float(self._skin_at_page_frame(rgb, corners))
        skin_metrics["skin_over_print"] = float(
            self._skin_over_page_print(rgb, corners, warped.shape, printed_mask)
        )
        if skin_metrics["skin_over_print"]:
            reasons.add("CROPPED")
        if skin_metrics["skin_at_frame"]:
            reasons.add("CROPPED")
        inner = warped[
            int(warped.shape[0] * 0.08) : int(warped.shape[0] * 0.92),
            int(warped.shape[1] * 0.08) : int(warped.shape[1] * 0.92),
        ]
        local_background = cv2.GaussianBlur(inner, (31, 31), 0)
        inner_printed_mask = (
            inner.astype(np.int16)
            <= local_background.astype(np.int16) - self.minimum_print_contrast
        )
        printed_pixel_ratio = float(np.mean(inner_printed_mask))
        laplacian = cv2.Laplacian(inner, cv2.CV_64F)
        printed_regions_measured = printed_pixel_ratio >= self.minimum_print_pixel_ratio
        if printed_regions_measured:
            printed_sharpness = float(np.var(laplacian[inner_printed_mask]))
        else:
            printed_sharpness = 0.0
        if printed_regions_measured and printed_sharpness < self.minimum_sharpness:
            reasons.add("DAMAGED_OR_BLURRY")
        metrics = {
            "page_area_ratio": float(cv2.contourArea(corners) / (width * height)),
            "minimum_frame_margin_ratio": float(np.min(margins) / min(width, height)),
            "minimum_print_frame_margin_ratio": float(min(content_margins)),
            "printed_sharpness_laplacian_variance": printed_sharpness,
            "printed_pixel_ratio": printed_pixel_ratio,
            "printed_regions_measured": float(printed_regions_measured),
            **angle_metrics,
            **skin_metrics,
            **lighting_metrics,
        }
        return reasons, metrics

    def _angle_metrics(self, corners: np.ndarray) -> tuple[set[str], dict[str, float]]:
        edges = np.roll(corners, -1, axis=0) - corners
        lengths = np.linalg.norm(edges, axis=1)
        angles = np.degrees(np.arctan2(edges[:, 1], edges[:, 0]))
        horizontal_angles = np.array([angles[0], angles[2]])
        horizontal_angles = np.where(
            horizontal_angles > 90, horizontal_angles - 180, horizontal_angles
        )
        horizontal_angles = np.where(
            horizontal_angles < -90, horizontal_angles + 180, horizontal_angles
        )
        rotation = abs(float(np.mean(horizontal_angles)))
        rotation = min(rotation, abs(90.0 - rotation))

        corner_angles: list[float] = []
        for index in range(4):
            previous = -edges[(index - 1) % 4]
            following = edges[index]
            cosine = float(
                np.dot(previous, following) / (lengths[(index - 1) % 4] * lengths[index])
            )
            corner_angles.append(float(np.degrees(np.arccos(np.clip(cosine, -1.0, 1.0)))))
        corner_deviation = max(abs(angle - 90.0) for angle in corner_angles)
        opposite_ratios = (
            max(lengths[0], lengths[2]) / max(min(lengths[0], lengths[2]), 1.0),
            max(lengths[1], lengths[3]) / max(min(lengths[1], lengths[3]), 1.0),
        )
        reasons: set[str] = set()
        if (
            rotation > self.maximum_rotation_degrees
            or corner_deviation > self.maximum_corner_deviation_degrees
            or max(opposite_ratios) > self.maximum_opposite_edge_ratio
        ):
            reasons.add("BAD_ANGLE")
        return reasons, {
            "rotation_degrees": rotation,
            "maximum_corner_deviation_degrees": corner_deviation,
            "maximum_opposite_edge_ratio": float(max(opposite_ratios)),
        }

    @staticmethod
    def _rectify(gray: np.ndarray, corners: np.ndarray) -> np.ndarray:
        top_width = np.linalg.norm(corners[1] - corners[0])
        bottom_width = np.linalg.norm(corners[2] - corners[3])
        left_height = np.linalg.norm(corners[3] - corners[0])
        right_height = np.linalg.norm(corners[2] - corners[1])
        output_width = max(300, int(max(top_width, bottom_width)))
        output_height = max(400, int(max(left_height, right_height)))
        destination = np.array(
            [
                [0, 0],
                [output_width - 1, 0],
                [output_width - 1, output_height - 1],
                [0, output_height - 1],
            ],
            dtype=np.float32,
        )
        transform = cv2.getPerspectiveTransform(corners, destination)
        return cv2.warpPerspective(gray, transform, (output_width, output_height))

    def _evaluate_partial_page(
        self, gray: np.ndarray, rgb: np.ndarray
    ) -> tuple[set[str], dict[str, float]]:
        height, width = gray.shape
        reasons: set[str] = set()
        ink_mask = self._printed_ink_mask(gray)
        ink_count = int(np.count_nonzero(ink_mask))
        frame_band = max(3, int(round(min(height, width) * self.minimum_print_frame_margin)))
        frame_ink_counts = {
            "left": int(np.count_nonzero(ink_mask[:, :frame_band])),
            "right": int(np.count_nonzero(ink_mask[:, width - frame_band :])),
            "top": int(np.count_nonzero(ink_mask[:frame_band, :])),
            "bottom": int(np.count_nonzero(ink_mask[height - frame_band :, :])),
        }
        bottom_strip = gray[height - frame_band :, :]
        bottom_bright_ratio = float(np.mean(bottom_strip >= self.minimum_partial_bottom_luminance))
        frame_ink_threshold = max(self.minimum_frame_ink_pixels, int(width * 0.45))
        angle_metrics = self._partial_angle_metrics(gray)
        skin_metrics = self._skin_occlusion_metrics(rgb, ink_mask)
        content_touches_frame = any(
            count >= frame_ink_threshold for count in frame_ink_counts.values()
        )
        print_is_measurable = ink_count >= self.minimum_ink_pixels_for_partial_page
        ink_points = np.argwhere(ink_mask)
        if len(ink_points):
            print_top, print_left = ink_points.min(axis=0)
            print_bottom, print_right = ink_points.max(axis=0)
            print_margins = (
                print_left / width,
                (width - 1 - print_right) / width,
                print_top / height,
                (height - 1 - print_bottom) / height,
            )
        else:
            print_margins = (0.0, 0.0, 0.0, 0.0)
        minimum_print_margin = float(min(print_margins))
        bottom_margin_is_blank = (
            bottom_bright_ratio >= self.minimum_partial_bottom_bright_ratio
            and frame_ink_counts["bottom"] < frame_ink_threshold
        )
        outline_support_count = self._partial_page_outline_support_count(gray)
        background_texture_ratio = self._background_frame_texture_ratio(gray)
        outline_is_supported = (
            outline_support_count >= self.minimum_partial_supported_edges
            or background_texture_ratio >= self.minimum_background_frame_texture_ratio
        )

        partial_angle_is_bad = (
            angle_metrics["partial_rotation_degrees"] > self.maximum_partial_rotation_degrees
            or angle_metrics["partial_perspective_spread_degrees"] > 10.0
        )
        if partial_angle_is_bad:
            reasons.add("BAD_ANGLE")
            # Without a confirmed page boundary, strong skew leaves content integrity uncertain.
            reasons.add("CROPPED")
        if skin_metrics["skin_at_frame"]:
            reasons.add("CROPPED")
        if content_touches_frame:
            reasons.add("CROPPED")
        if not (
            print_is_measurable
            and bottom_margin_is_blank
            and outline_is_supported
            and not skin_metrics["skin_at_frame"]
            and not content_touches_frame
        ):
            reasons.add("CROPPED")

        lighting_reasons: set[str] = set()
        lighting_metrics: dict[str, float] = {}
        sharpness_metrics: dict[str, float] = {}
        if print_is_measurable:
            lighting_support = cv2.dilate(
                ink_mask.astype(np.uint8),
                cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31)),
            ).astype(bool)
            lighting_reasons, lighting_metrics = self._lighting_metrics(gray, lighting_support)
            reasons.update(lighting_reasons)

            local_background = cv2.GaussianBlur(gray, (31, 31), 0)
            contrast_mask = gray.astype(np.int16) <= (
                local_background.astype(np.int16) - self.minimum_print_contrast
            )
            printed_region = cv2.dilate(
                ink_mask.astype(np.uint8),
                cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11)),
            ).astype(bool)
            measured_print = contrast_mask & printed_region
            printed_pixel_ratio = float(np.mean(measured_print))
            laplacian = cv2.Laplacian(gray, cv2.CV_64F)
            printed_sharpness = (
                float(np.var(laplacian[measured_print]))
                if printed_pixel_ratio >= self.minimum_print_pixel_ratio
                else 0.0
            )
            printed_regions_measured = printed_pixel_ratio >= self.minimum_print_pixel_ratio
            if printed_regions_measured and printed_sharpness < self.minimum_sharpness:
                reasons.add("DAMAGED_OR_BLURRY")
            sharpness_metrics = {
                "printed_sharpness_laplacian_variance": printed_sharpness,
                "printed_pixel_ratio": printed_pixel_ratio,
                "printed_regions_measured": float(printed_regions_measured),
            }
        metrics = {
            "printed_pixel_count": float(ink_count),
            "minimum_print_frame_margin_ratio": float(minimum_print_margin),
            "frame_ink_left_pixels": float(frame_ink_counts["left"]),
            "frame_ink_right_pixels": float(frame_ink_counts["right"]),
            "frame_ink_top_pixels": float(frame_ink_counts["top"]),
            "frame_ink_bottom_pixels": float(frame_ink_counts["bottom"]),
            "bottom_strip_bright_ratio": bottom_bright_ratio,
            "partial_outline_supported": float(outline_is_supported),
            "partial_page_supported_edge_count": float(outline_support_count),
            "background_frame_texture_ratio": background_texture_ratio,
            "long_line_outline_candidate_count": angle_metrics["long_line_count"],
            **angle_metrics,
            **skin_metrics,
            **lighting_metrics,
            **sharpness_metrics,
        }
        return reasons, metrics

    @classmethod
    def _partial_page_outline_support_count(cls, gray: np.ndarray) -> int:
        height, width = gray.shape
        minimum_dimension = min(height, width)
        page_mask = (cv2.GaussianBlur(gray, (5, 5), 0) >= 150).astype(np.uint8)
        kernel_size = max(9, int(round(minimum_dimension * 0.025)) | 1)
        closed_page_mask = cv2.morphologyEx(
            page_mask,
            cv2.MORPH_CLOSE,
            cv2.getStructuringElement(cv2.MORPH_RECT, (kernel_size, kernel_size)),
        )
        component_count, _, stats, _ = cv2.connectedComponentsWithStats(closed_page_mask)
        candidates = sorted(
            (tuple(map(int, stats[label])) for label in range(1, component_count)),
            key=lambda component: component[4],
            reverse=True,
        )
        maximum_support_count = 0
        for x, y, component_width, component_height, area in candidates:
            if (
                component_width * component_height
                < width * height * cls.minimum_partial_page_occupancy
                or component_width < width * 0.45
                or component_height < height * 0.5
                or area < width * height * cls.minimum_partial_page_occupancy
            ):
                continue
            support_count = cls._partial_page_boundary_support_count(
                gray, x, y, component_width, component_height
            )
            maximum_support_count = max(maximum_support_count, support_count)
            if support_count >= cls.minimum_partial_supported_edges:
                return support_count
        return maximum_support_count

    @staticmethod
    def _background_frame_texture_ratio(gray: np.ndarray) -> float:
        height, width = gray.shape
        band = max(3, int(round(min(height, width) * 0.05)))
        coordinates = np.indices((height, width))
        frame = (
            (coordinates[0] < band)
            | (coordinates[0] >= height - band)
            | (coordinates[1] < band)
            | (coordinates[1] >= width - band)
        )
        values = gray.astype(np.float32)
        local_mean = cv2.boxFilter(values, -1, (9, 9))
        local_squared_mean = cv2.boxFilter(values * values, -1, (9, 9))
        local_std = np.sqrt(np.maximum(local_squared_mean - local_mean * local_mean, 0.0))
        return float(np.mean(local_std[frame] >= 6.0))

    @classmethod
    def _partial_page_boundary_support_count(
        cls, gray: np.ndarray, left: int, top: int, page_width: int, page_height: int
    ) -> int:
        height, width = gray.shape
        minimum_dimension = min(gray.shape)
        near_offset = max(3, int(round(minimum_dimension * 0.008)))
        far_offset = max(3, int(round(minimum_dimension * 0.016)))
        frame_margin = int(round(minimum_dimension * cls.minimum_partial_frame_margin_ratio))
        edges = (
            (
                np.array([left, top]),
                np.array([left + page_width - 1, top]),
                np.array([0.0, 1.0]),
                max(0.15, min(0.85, 1.0 - (2.0 * frame_margin) / page_width)),
                top >= far_offset,
            ),
            (
                np.array([left, top]),
                np.array([left, top + page_height - 1]),
                np.array([1.0, 0.0]),
                max(0.15, min(0.85, 1.0 - (2.0 * frame_margin) / page_height)),
                left >= far_offset,
            ),
            (
                np.array([left + page_width - 1, top]),
                np.array([left + page_width - 1, top + page_height - 1]),
                np.array([-1.0, 0.0]),
                max(0.15, min(0.85, 1.0 - (2.0 * frame_margin) / page_height)),
                width - (left + page_width) >= far_offset,
            ),
            (
                np.array([left, top + page_height - 1]),
                np.array([left + page_width - 1, top + page_height - 1]),
                np.array([0.0, -1.0]),
                max(0.15, min(0.85, 1.0 - (2.0 * frame_margin) / page_width)),
                height - (top + page_height) >= far_offset,
            ),
        )
        polarity: int | None = None
        supported_edge_count = 0
        for start, end, inward, end_ratio, visible in edges:
            if not visible:
                continue
            positions = np.linspace(0.15, end_ratio, 60)
            edge_points = start[None, :] + positions[:, None] * (end - start)[None, :]
            contrasts = []
            for offset in (near_offset, far_offset):
                inside = edge_points + inward[None, :] * offset
                outside = edge_points - inward[None, :] * offset
                contrasts.append(
                    cls._sample_gray(gray, inside).astype(np.float32)
                    - cls._sample_gray(gray, outside).astype(np.float32)
                )
            near_contrast, far_contrast = contrasts
            near_supported = np.abs(near_contrast) >= cls.minimum_page_boundary_contrast
            far_supported = np.abs(far_contrast) >= cls.minimum_page_boundary_contrast
            near_support_ratio = float(np.mean(near_supported))
            far_support_ratio = float(np.mean(far_supported))
            if (
                near_support_ratio < cls.minimum_page_boundary_near_support_ratio
                or far_support_ratio < cls.minimum_page_boundary_support_ratio
            ):
                continue
            side_polarity = 1 if float(np.median(far_contrast[far_supported])) > 0 else -1
            if polarity is not None and side_polarity != polarity:
                continue
            if near_support_ratio >= 0.5 and far_support_ratio >= 0.5:
                near_polarity = 1 if float(np.median(near_contrast[near_supported])) > 0 else -1
                if near_polarity != side_polarity:
                    continue
            polarity = side_polarity
            supported_edge_count += 1
        return supported_edge_count

    @staticmethod
    def _printed_ink_mask(gray: np.ndarray) -> np.ndarray:
        local_background = cv2.GaussianBlur(gray, (0, 0), sigmaX=12.0)
        difference = local_background.astype(np.int16) - gray.astype(np.int16)
        return (difference >= 45) & (local_background >= 160) & (gray < 150)

    @staticmethod
    def _printed_support(printed_mask: np.ndarray) -> np.ndarray:
        height, width = printed_mask.shape
        filtered = printed_mask.astype(np.uint8).copy()
        component_count, labels, stats, _ = cv2.connectedComponentsWithStats(filtered)
        for label in range(1, component_count):
            _, _, component_width, component_height, area = map(int, stats[label])
            if (
                component_width >= width * 0.2
                and component_height <= max(8, height * 0.025)
                and component_width / max(component_height, 1) >= 10
            ):
                filtered[labels == label] = 0
        row_threshold = max(3, int(round(width * 0.001)))
        printed_rows = np.sum(filtered, axis=1) >= row_threshold
        kernel_height = max(31, int(round(height * 0.09)) | 1)
        row_support = cv2.dilate(
            printed_rows.astype(np.uint8).reshape(-1, 1),
            cv2.getStructuringElement(cv2.MORPH_RECT, (1, kernel_height)),
        ).astype(bool)
        return np.repeat(row_support, width, axis=1)

    @classmethod
    def _partial_angle_metrics(cls, gray: np.ndarray) -> dict[str, float]:
        height, width = gray.shape
        minimum_dimension = min(height, width)
        edges = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 8, 25)
        segments = cv2.HoughLinesP(
            edges,
            1,
            np.pi / 720,
            threshold=40,
            minLineLength=max(20, int(minimum_dimension * 0.25)),
            maxLineGap=35,
        )
        angles: list[float] = []
        weights: list[float] = []
        if segments is not None:
            for segment in segments[:, 0]:
                x1, y1, x2, y2 = map(float, segment)
                length = float(np.hypot(x2 - x1, y2 - y1))
                midpoint_x = (x1 + x2) / 2.0
                midpoint_y = (y1 + y2) / 2.0
                if length < minimum_dimension * 0.25:
                    continue
                if not (
                    minimum_dimension * 0.02 <= midpoint_x <= width - minimum_dimension * 0.02
                    and minimum_dimension * 0.02 <= midpoint_y <= height - minimum_dimension * 0.02
                ):
                    continue
                angle = float(np.degrees(np.arctan2(y2 - y1, x2 - x1)))
                normalized = (angle + 45.0) % 90.0 - 45.0
                angles.append(normalized)
                weights.append(length)

        if not angles:
            return {
                "partial_rotation_degrees": 0.0,
                "partial_perspective_spread_degrees": 0.0,
                "long_line_count": 0.0,
            }

        order = np.argsort(angles)
        ordered_angles = np.asarray(angles)[order]
        ordered_weights = np.asarray(weights)[order]
        cumulative_weight = np.cumsum(ordered_weights)
        total_weight = float(cumulative_weight[-1])
        median = float(ordered_angles[np.searchsorted(cumulative_weight, total_weight * 0.5)])
        lower = float(ordered_angles[np.searchsorted(cumulative_weight, total_weight * 0.1)])
        upper = float(ordered_angles[np.searchsorted(cumulative_weight, total_weight * 0.9)])
        return {
            "partial_rotation_degrees": abs(median),
            "partial_perspective_spread_degrees": upper - lower,
            "long_line_count": float(len(angles)),
        }

    @staticmethod
    def _skin_occlusion_metrics(rgb: np.ndarray, ink_mask: np.ndarray) -> dict[str, float]:
        height, width = ink_mask.shape
        hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
        hue = hsv[:, :, 0]
        saturation = hsv[:, :, 1]
        value = hsv[:, :, 2]
        skin_mask = OpenCVImageQualityGate._skin_mask(hue, saturation, value)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(skin_mask)
        valid_skin = np.zeros(skin_mask.shape, dtype=bool)
        skin_components: list[tuple[int, int, int, int, int]] = []
        for label in range(1, count):
            x, y, component_width, component_height, area = map(int, stats[label])
            if (
                component_width < width * 0.06
                or component_width > width * 0.45
                or component_height < height * 0.06
                or area < width * height * 0.002
            ):
                continue
            valid_skin[labels == label] = True
            skin_components.append((x, y, component_width, component_height, area))

        ink_points = np.argwhere(ink_mask & ~valid_skin)
        ink_bounds = None
        if len(ink_points):
            y_min, x_min = ink_points.min(axis=0)
            y_max, x_max = ink_points.max(axis=0)
            ink_bounds = (int(x_min), int(y_min), int(x_max), int(y_max))

        skin_over_print = False
        skin_at_frame = False
        total_skin_pixels = 0
        for x, y, component_width, component_height, area in skin_components:
            total_skin_pixels += area
            if ink_bounds is not None:
                ink_left, ink_top, ink_right, ink_bottom = ink_bounds
                overlaps_print_bounds = (
                    x <= ink_right
                    and x + component_width - 1 >= ink_left
                    and y <= ink_bottom
                    and y + component_height - 1 >= ink_top
                )
                skin_over_print = skin_over_print or overlaps_print_bounds
            if x <= width * 0.12 and y + component_height >= height * 0.94 and y >= height * 0.5:
                skin_at_frame = True

        return {
            "skin_occlusion_pixel_count": float(total_skin_pixels),
            "skin_over_print": float(skin_over_print),
            "skin_at_frame": float(skin_at_frame),
        }

    @staticmethod
    def _skin_mask(hue: np.ndarray, saturation: np.ndarray, value: np.ndarray) -> np.ndarray:
        skin_mask = (((hue >= 3) & (hue <= 25)) & (saturation >= 60) & (value >= 70)).astype(
            np.uint8
        )
        return cv2.morphologyEx(
            skin_mask,
            cv2.MORPH_OPEN,
            cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)),
        )

    @classmethod
    def _skin_at_page_frame(cls, rgb: np.ndarray, corners: np.ndarray) -> bool:
        height, width = rgb.shape[:2]
        hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
        skin = cls._skin_mask(hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2])
        page_region = np.zeros((height, width), dtype=np.uint8)
        cv2.fillConvexPoly(page_region, np.rint(corners).astype(np.int32), 1)
        inside_page = skin.astype(bool) & page_region.astype(bool)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(inside_page.astype(np.uint8))
        _, source_labels, source_stats, _ = cv2.connectedComponentsWithStats(skin)
        for label in range(1, count):
            x, y, component_width, component_height, area = map(int, stats[label])
            if (
                component_width < width * 0.06
                or component_width > width * 0.45
                or component_height < height * 0.06
                or area < width * height * 0.002
                or x > width * 0.12
                or y + component_height < height * 0.94
                or y < height * 0.5
            ):
                continue
            source_ids = source_labels[labels == label]
            source_ids = source_ids[source_ids > 0]
            if not len(source_ids):
                continue
            source_label = int(np.bincount(source_ids).argmax())
            source_area = int(source_stats[source_label, cv2.CC_STAT_AREA])
            if source_area > 0 and area / source_area >= 0.75:
                return True
        return False

    @classmethod
    def _skin_over_page_print(
        cls,
        rgb: np.ndarray,
        corners: np.ndarray,
        page_shape: tuple[int, int],
        print_mask: np.ndarray,
    ) -> bool:
        hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
        skin = cls._skin_mask(hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2])
        height, width = page_shape
        destination = np.array(
            [[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]],
            dtype=np.float32,
        )
        transform = cv2.getPerspectiveTransform(corners, destination)
        page_skin = cv2.warpPerspective(skin, transform, (width, height)) > 0
        top = int(round(height * 0.02))
        bottom = int(round(height * 0.98))
        left = int(round(width * 0.02))
        right = int(round(width * 0.98))
        page_skin = page_skin[top:bottom, left:right]
        component_count, labels, stats, _ = cv2.connectedComponentsWithStats(
            page_skin.astype(np.uint8)
        )
        valid_page_skin = np.zeros(page_skin.shape, dtype=bool)
        for label in range(1, component_count):
            x, y, component_width, component_height, area = map(int, stats[label])
            if (
                component_width >= width * 0.06
                and component_width <= width * 0.45
                and component_height >= height * 0.06
                and area >= width * height * 0.002
            ):
                valid_page_skin[labels == label] = True
        print_region = cv2.dilate(
            (print_mask & ~valid_page_skin).astype(np.uint8),
            cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31)),
        ).astype(bool)
        return bool(np.count_nonzero(valid_page_skin & print_region) >= 30)

    def _lighting_metrics(
        self, page: np.ndarray, printed_support: np.ndarray | None = None
    ) -> tuple[set[str], dict[str, float]]:
        reasons: set[str] = set()
        if printed_support is not None and np.count_nonzero(printed_support) >= 100:
            measured_region = printed_support
        else:
            measured_region = np.ones(page.shape, dtype=bool)
        measured_pixels = page[measured_region]
        page_percentile = float(np.percentile(measured_pixels, 70))
        page_contrast = float(
            np.percentile(measured_pixels, 90) - np.percentile(measured_pixels, 10)
        )

        def tile_percentiles(grid_size: int, percentile: int = 70) -> list[float]:
            values: list[float] = []
            row_bounds = np.linspace(0, page.shape[0], grid_size + 1, dtype=int)
            col_bounds = np.linspace(0, page.shape[1], grid_size + 1, dtype=int)
            for row in range(grid_size):
                for column in range(grid_size):
                    row_slice = slice(row_bounds[row], row_bounds[row + 1])
                    col_slice = slice(col_bounds[column], col_bounds[column + 1])
                    tile_region = measured_region[row_slice, col_slice]
                    if np.count_nonzero(tile_region) >= 10:
                        values.append(
                            float(
                                np.percentile(page[row_slice, col_slice][tile_region], percentile)
                            )
                        )
            return values or [page_percentile]

        tile_luminance = tile_percentiles(4)
        fine_tile_luminance = tile_percentiles(8, percentile=30)
        bright_reference = float(np.percentile(fine_tile_luminance, 75))
        shadowed_tile_count = sum(
            value < self.minimum_local_luminance
            and bright_reference - value >= self.minimum_shadow_luminance_delta
            for value in fine_tile_luminance
        )
        if page_percentile < self.minimum_page_luminance:
            reasons.add("TOO_DARK")
        elif (
            sum(value < self.minimum_local_luminance for value in tile_luminance) >= 2
            or shadowed_tile_count >= 1
        ):
            reasons.add("TOO_DARK")
        return reasons, {
            "page_luminance_percentile_70": page_percentile,
            "printed_luminance_contrast_p90_p10": page_contrast,
            "minimum_tile_luminance_percentile_70": min(tile_luminance),
            "minimum_fine_tile_luminance_percentile_70": min(fine_tile_luminance),
            "bright_reference_fine_tile_luminance_percentile_70": bright_reference,
            "shadowed_fine_tile_count": float(shadowed_tile_count),
            "dim_tile_count": float(
                sum(value < self.minimum_local_luminance for value in tile_luminance)
            ),
        }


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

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


class OpenCVImageQualityGate:
    """Evaluate document framing and readability using local CPU image operations."""

    contract_version = "1"
    model_version = "opencv-quality-gate-4"
    analysis_size = (1200, 1200)
    minimum_page_area = 0.15
    minimum_frame_margin = 0.01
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
            reasons: set[str] = {"CROPPED"}
            parameters: dict[str, object] = {
                "analysis_size": list(reversed(decoded.size)),
                "contour_confirmed": False,
                "outline_detection_method": "not_confirmed",
            }
        else:
            page, detection_method = detected_page
            reasons, metrics = self._evaluate_page(gray, page)
            parameters = {
                "analysis_size": list(reversed(decoded.size)),
                "contour_confirmed": True,
                "outline_detection_method": detection_method,
                "metrics": metrics,
                "thresholds": {
                    "minimum_page_area": self.minimum_page_area,
                    "minimum_frame_margin": self.minimum_frame_margin,
                    "minimum_page_boundary_contrast": self.minimum_page_boundary_contrast,
                    "minimum_page_boundary_near_support_ratio": (
                        self.minimum_page_boundary_near_support_ratio
                    ),
                    "minimum_page_boundary_support_ratio": self.minimum_page_boundary_support_ratio,
                    "page_boundary_sample_offset_ratios": [0.008, 0.016],
                    "minimum_edge_support_ratio": 0.60,
                    "edge_support_radius_pixels": 10,
                    "maximum_rotation_degrees": self.maximum_rotation_degrees,
                    "maximum_corner_deviation_degrees": self.maximum_corner_deviation_degrees,
                    "maximum_opposite_edge_ratio": self.maximum_opposite_edge_ratio,
                    "minimum_page_luminance": self.minimum_page_luminance,
                    "minimum_local_luminance": self.minimum_local_luminance,
                    "minimum_shadow_luminance_delta": self.minimum_shadow_luminance_delta,
                    "minimum_sharpness": self.minimum_sharpness,
                    "minimum_print_contrast": self.minimum_print_contrast,
                    "minimum_print_pixel_ratio": self.minimum_print_pixel_ratio,
                },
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
        self, gray: np.ndarray, corners: np.ndarray
    ) -> tuple[set[str], dict[str, float]]:
        height, width = gray.shape
        reasons: set[str] = set()
        margins = np.minimum(
            np.minimum(corners[:, 0], width - 1 - corners[:, 0]),
            np.minimum(corners[:, 1], height - 1 - corners[:, 1]),
        )
        if float(np.min(margins)) < min(width, height) * self.minimum_frame_margin:
            reasons.add("CROPPED")

        angle_reasons, angle_metrics = self._angle_metrics(corners)
        reasons.update(angle_reasons)
        warped = self._rectify(gray, corners)
        lighting_reasons, lighting_metrics = self._lighting_metrics(warped)
        reasons.update(lighting_reasons)
        inner = warped[
            int(warped.shape[0] * 0.08) : int(warped.shape[0] * 0.92),
            int(warped.shape[1] * 0.08) : int(warped.shape[1] * 0.92),
        ]
        local_background = cv2.GaussianBlur(inner, (31, 31), 0)
        printed_mask = (
            inner.astype(np.int16)
            <= local_background.astype(np.int16) - self.minimum_print_contrast
        )
        printed_pixel_ratio = float(np.mean(printed_mask))
        laplacian = cv2.Laplacian(inner, cv2.CV_64F)
        printed_regions_measured = printed_pixel_ratio >= self.minimum_print_pixel_ratio
        if printed_regions_measured:
            printed_sharpness = float(np.var(laplacian[printed_mask]))
        else:
            printed_sharpness = 0.0
        if printed_regions_measured and printed_sharpness < self.minimum_sharpness:
            reasons.add("DAMAGED_OR_BLURRY")
        metrics = {
            "page_area_ratio": float(cv2.contourArea(corners) / (width * height)),
            "minimum_frame_margin_ratio": float(np.min(margins) / min(width, height)),
            "printed_sharpness_laplacian_variance": printed_sharpness,
            "printed_pixel_ratio": printed_pixel_ratio,
            "printed_regions_measured": float(printed_regions_measured),
            **angle_metrics,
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

    def _lighting_metrics(self, page: np.ndarray) -> tuple[set[str], dict[str, float]]:
        reasons: set[str] = set()
        page_percentile = float(np.percentile(page, 70))
        tile_luminance = [
            float(np.percentile(tile, 70))
            for row in np.array_split(page, 4, axis=0)
            for tile in np.array_split(row, 4, axis=1)
        ]
        fine_tile_luminance = [
            float(np.percentile(tile, 70))
            for row in np.array_split(page, 8, axis=0)
            for tile in np.array_split(row, 8, axis=1)
        ]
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

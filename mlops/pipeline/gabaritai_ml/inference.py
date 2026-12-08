"""YOLO question and marked-option inference used by the production grading flow."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps, UnidentifiedImageError

from gabaritai_ml.ocr import (
    OCR_CONFIDENCE_THRESHOLD,
    LetterRecognizer,
    Recognition,
)

QUESTION_IMAGE_SIZE = 1024
OPTION_IMAGE_SIZE = 1280
DETECTION_CONFIDENCE = 0.25
DETECTION_IOU = 0.7
OCR_LABEL_WIDTH_RATIO = 0.16
OCR_LABEL_MIN_WIDTH = 32


@dataclass(frozen=True)
class QuestionToRead:
    question_number: int
    options_count: int


@dataclass(frozen=True)
class AnswerSuggestion:
    question_number: int
    read_option: str | None
    confidence: float | None
    is_uncertain: bool
    uncertainty_reason: str | None


@dataclass(frozen=True)
class Box:
    x1: float
    y1: float
    x2: float
    y2: float
    confidence: float

    @property
    def center_x(self) -> float:
        return (self.x1 + self.x2) / 2

    @property
    def center_y(self) -> float:
        return (self.y1 + self.y2) / 2


class YoloAnswerReader:
    """Keep both loaded checkpoints available and read a single photographed page."""

    def __init__(
        self,
        question_weights: Path,
        answer_weights: Path,
        *,
        letter_recognizer: LetterRecognizer,
        device: str = "cpu",
        model_factory: Any | None = None,
    ) -> None:
        self.question_weights = question_weights.resolve(strict=True)
        self.answer_weights = answer_weights.resolve(strict=True)
        self.device = device
        self.letter_recognizer = letter_recognizer
        if model_factory is None:
            from ultralytics import YOLO

            model_factory = YOLO
        self.question_model = model_factory(str(self.question_weights))
        self.answer_model = model_factory(str(self.answer_weights))
        self._validate_class_names(self.question_model.names, {"question": 0})
        self._validate_class_names(self.answer_model.names, {"option": 0, "response": 1})
        self.model_version = ":".join(
            (self._sha256(self.question_weights), self._sha256(self.answer_weights))
        )

    def read(
        self, image_content: bytes, questions: tuple[QuestionToRead, ...]
    ) -> tuple[AnswerSuggestion, ...]:
        image = self._decode_image(image_content)
        question_boxes = self._predict(self.question_model, image, QUESTION_IMAGE_SIZE)
        expected_numbers = tuple(question.question_number for question in questions)
        ordered_questions = self._ordered_questions(question_boxes, expected_numbers, image.width)
        if ordered_questions is None:
            return tuple(
                self._uncertain(
                    question.question_number,
                    "Não foi possível separar e numerar as questões desta foto.",
                )
                for question in questions
            )

        suggestions: list[AnswerSuggestion] = []
        for question, question_box in zip(questions, ordered_questions, strict=True):
            crop_bounds = self._crop_bounds(question_box, image.width, image.height)
            if crop_bounds is None:
                suggestions.append(
                    self._uncertain(
                        question.question_number, "A região da questão está incompleta na foto."
                    )
                )
                continue
            crop = image.crop(crop_bounds)
            detections = self._predict(self.answer_model, crop, OPTION_IMAGE_SIZE)
            options = sorted(detections.get("option", ()), key=lambda box: box.center_y)
            if not self._has_separated_vertical_options(options, question.options_count):
                suggestions.append(
                    self._uncertain(
                        question.question_number,
                        "As alternativas não estão separadas em uma coluna legível.",
                    )
                )
                continue
            responses = detections.get("response", ())
            suggestion = self._suggest_option(
                question,
                options,
                responses,
                crop,
                self.letter_recognizer.recognize,
            )
            suggestions.append(suggestion)

        return tuple(suggestions)

    @staticmethod
    def _decode_image(content: bytes) -> Image.Image:
        try:
            with Image.open(BytesIO(content)) as source:
                return ImageOps.exif_transpose(source).convert("RGB")
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
            raise ValueError("A imagem submetida não pode ser processada.") from error

    def _predict(
        self, model: Any, image: Image.Image, image_size: int
    ) -> dict[str, tuple[Box, ...]]:
        result = model.predict(
            source=image,
            imgsz=image_size,
            conf=DETECTION_CONFIDENCE,
            iou=DETECTION_IOU,
            max_det=1000,
            device=self.device,
            verbose=False,
        )[0]
        detections: dict[str, list[Box]] = {}
        for coordinates, class_id, confidence in zip(
            result.boxes.xyxy.tolist(),
            result.boxes.cls.tolist(),
            result.boxes.conf.tolist(),
            strict=True,
        ):
            class_name = str(model.names[int(class_id)])
            detections.setdefault(class_name, []).append(
                Box(*map(float, coordinates), float(confidence))
            )
        return {name: tuple(boxes) for name, boxes in detections.items()}

    @staticmethod
    def _ordered_questions(
        detections: dict[str, tuple[Box, ...]], expected_numbers: tuple[int, ...], page_width: int
    ) -> tuple[Box, ...] | None:
        boxes = detections.get("question", ())
        if len(boxes) != len(expected_numbers) or not boxes:
            return None
        ordered = tuple(sorted(boxes, key=lambda box: box.center_y))
        if any(abs(box.center_x - page_width / 2) > page_width * 0.35 for box in ordered):
            return None
        for previous, current in zip(ordered, ordered[1:], strict=False):
            if current.y1 < previous.y2:
                return None
        return ordered

    @staticmethod
    def _crop_bounds(
        box: Box, image_width: int, image_height: int
    ) -> tuple[int, int, int, int] | None:
        left = max(0, int(box.x1))
        top = max(0, int(box.y1))
        right = min(image_width, int(box.x2 + 0.999))
        bottom = min(image_height, int(box.y2 + 0.999))
        if right <= left or bottom <= top:
            return None
        return left, top, right, bottom

    @staticmethod
    def _has_separated_vertical_options(options: list[Box], options_count: int) -> bool:
        if len(options) != options_count:
            return False
        for previous, current in zip(options, options[1:], strict=False):
            previous_height = previous.y2 - previous.y1
            current_height = current.y2 - current.y1
            overlap = max(0.0, min(previous.y2, current.y2) - max(previous.y1, current.y1))
            if overlap > min(previous_height, current_height) * 0.2:
                return False
        return True

    @classmethod
    def _suggest_option(
        cls,
        question: QuestionToRead,
        options: list[Box],
        responses: tuple[Box, ...],
        question_crop: Image.Image,
        recognize: Any,
    ) -> AnswerSuggestion:
        if not responses:
            return cls._uncertain(
                question.question_number,
                "Nenhuma marca foi localizada com segurança; confirme na foto "
                "se a resposta está em branco.",
            )
        if len(responses) != 1:
            return cls._uncertain(
                question.question_number,
                "Foram detectadas marcas em mais de uma região.",
            )
        response = responses[0]
        matched = [option for option in options if cls._response_is_inside_option(response, option)]
        if len(matched) != 1:
            return cls._uncertain(
                question.question_number,
                "A marca não pode ser associada a uma única alternativa.",
            )

        option = matched[0]
        label_crop_bounds = cls._label_crop_bounds(option, question_crop.size)
        if label_crop_bounds is None:
            return cls._uncertain(question.question_number, "O recorte da letra está vazio.")
        recognition: Recognition | None = recognize(question_crop.crop(label_crop_bounds))
        if recognition is None:
            return cls._uncertain(
                question.question_number, "O OCR não conseguiu ler a letra da alternativa."
            )
        letter = cls._extract_letter(recognition.text)
        if letter is None or letter not in tuple(
            chr(ord("A") + index) for index in range(question.options_count)
        ):
            return cls._uncertain(
                question.question_number, "O OCR não encontrou uma letra válida nesta alternativa."
            )
        if recognition.confidence < OCR_CONFIDENCE_THRESHOLD:
            return cls._uncertain(
                question.question_number, "A leitura OCR ficou abaixo da confiança mínima."
            )

        confidence = min(option.confidence, response.confidence, recognition.confidence)
        return AnswerSuggestion(
            question.question_number,
            letter,
            confidence,
            True,
            "Sugestão lida por OCR no recorte YOLO. Confirme a letra na foto "
            "antes de fechar a nota.",
        )

    @staticmethod
    def _label_crop_bounds(
        option: Box, image_size: tuple[int, int]
    ) -> tuple[int, int, int, int] | None:
        width, height = image_size
        box_width = option.x2 - option.x1
        box_height = option.y2 - option.y1
        if box_width <= 0 or box_height <= 0:
            return None

        # OCR needs the printed choice label, not the full line of alternative text.
        label_width = min(
            box_width, max(OCR_LABEL_MIN_WIDTH, int(box_width * OCR_LABEL_WIDTH_RATIO))
        )
        padding_y = max(2, int(box_height * 0.1))
        left = max(0, int(option.x1) - 2)
        top = max(0, int(option.y1) - padding_y)
        right = min(width, int(option.x1 + label_width + 0.999))
        bottom = min(height, int(option.y2 + padding_y + 0.999))
        if right <= left or bottom <= top:
            return None
        return left, top, right, bottom

    @staticmethod
    def _extract_letter(text: str) -> str | None:
        match = re.match(r"^\s*[([{]?([A-Z])(?=$|[\s).:\]}-])", text.upper())
        return match.group(1) if match is not None else None

    @staticmethod
    def _response_is_inside_option(response: Box, option: Box) -> bool:
        response_area = max(0.0, response.x2 - response.x1) * max(0.0, response.y2 - response.y1)
        if response_area == 0:
            return False
        intersection_width = max(0.0, min(response.x2, option.x2) - max(response.x1, option.x1))
        intersection_height = max(0.0, min(response.y2, option.y2) - max(response.y1, option.y1))
        intersection_area = intersection_width * intersection_height
        return intersection_area / response_area >= 0.75

    @staticmethod
    def _uncertain(question_number: int, reason: str) -> AnswerSuggestion:
        return AnswerSuggestion(question_number, None, None, True, reason)

    @staticmethod
    def _validate_class_names(names: Any, expected: dict[str, int]) -> None:
        if isinstance(names, list):
            names = dict(enumerate(names))
        actual = {str(name): int(index) for index, name in names.items()}
        if actual != expected:
            raise ValueError(f"O modelo não implementa o contrato de classes esperado: {expected}.")

    @staticmethod
    def _sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as weight_file:
            for chunk in iter(lambda: weight_file.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

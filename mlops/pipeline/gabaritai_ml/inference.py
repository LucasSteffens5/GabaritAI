"""YOLO question and marked-option inference used by the production grading flow."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from statistics import median
from typing import Any, Literal

from PIL import Image, ImageOps, UnidentifiedImageError

from gabaritai_ml.image_fallback import (
    RowBand,
    detect_marked_rows,
    find_option_row_sequences,
    validate_option_labels,
)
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
MAX_IMAGE_ROW_SEQUENCE_CANDIDATES = 8
IMAGE_FALLBACK_OCR_CONFIDENCE_THRESHOLD = 0.55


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
    suggestion_source: Literal["yolo_boxes", "image_analysis"] | None = None
    ocr_was_run: bool = False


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
                    "Não conseguimos localizar todas as questões. Confira se a folha inteira aparece na foto.",
                )
                for question in questions
            )

        suggestions: list[AnswerSuggestion] = []
        for question, question_box in zip(questions, ordered_questions, strict=True):
            crop_bounds = self._crop_bounds(question_box, image.width, image.height)
            if crop_bounds is None:
                suggestions.append(
                    self._uncertain(
                        question.question_number,
                        "A questão está cortada. Envie uma foto que mostre a questão completa.",
                    )
                )
                continue
            crop = image.crop(crop_bounds)
            detections = self._predict(self.answer_model, crop, OPTION_IMAGE_SIZE)
            options = sorted(detections.get("option", ()), key=lambda box: box.center_y)
            if not self._has_separated_vertical_options(options, question.options_count):
                suggestions.append(self._suggest_from_image(question, crop))
                continue
            yolo_suggestion = self._suggest_option(
                question,
                options,
                detections.get("response", ()),
                crop,
                self.letter_recognizer.recognize,
            )
            suggestions.append(
                yolo_suggestion
                if yolo_suggestion.read_option is not None
                else self._suggest_from_image(question, crop, tuple(options))
            )

        return tuple(suggestions)

    def _suggest_from_image(
        self,
        question: QuestionToRead,
        question_crop: Image.Image,
        option_boxes: tuple[Box, ...] = (),
    ) -> AnswerSuggestion:
        rows_to_read = find_option_row_sequences(question_crop, question.options_count)
        if self._has_separated_vertical_options(list(option_boxes), question.options_count):
            aligned_rows = self._align_option_row_sequences(rows_to_read, option_boxes)
            if aligned_rows:
                rows_to_read = aligned_rows
            elif not rows_to_read:
                rows_to_read = (
                    tuple(
                        RowBand(
                            max(0, int(option.y1)),
                            min(question_crop.height, int(option.y2 + 0.999)),
                        )
                        for option in option_boxes
                    ),
                )
        if not rows_to_read:
            return self._uncertain(
                question.question_number,
                "Não localizamos todas as alternativas. Confira se a questão inteira aparece na foto.",
                source="image_analysis",
            )
        if len(rows_to_read) > MAX_IMAGE_ROW_SEQUENCE_CANDIDATES:
            return self._uncertain(
                question.question_number,
                "Há muitas linhas compatíveis com as alternativas. Revise o enquadramento da questão na foto.",
                source="image_analysis",
            )

        prechecked_marked_rows: tuple[int, ...] | None = None
        if len(rows_to_read) == 1:
            prechecked_marked_rows = detect_marked_rows(question_crop, rows_to_read[0])
            if not prechecked_marked_rows:
                return self._uncertain(
                    question.question_number,
                    "Não identificamos uma marca única. Confirme se está em branco ou escolha a letra.",
                    source="image_analysis",
                )
            if len(prechecked_marked_rows) > 1:
                return self._uncertain(
                    question.question_number,
                    "Há marcas em mais de uma alternativa. Confira a imagem e escolha a resposta.",
                    source="image_analysis",
                )

        valid_sequences: list[tuple[tuple[RowBand, ...], tuple[float, ...], int | None]] = []
        ocr_was_run = False
        for rows in rows_to_read:
            labels: list[str | None] = []
            confidences: list[float] = []
            for row_index, row in enumerate(rows):
                expected_letter = chr(ord("A") + row_index)
                readings: list[tuple[str, float]] = []
                crop_attempts = ((0.02, 0.07, 0), (0.03, 0.08, 0), (0.005, 0.09, 0), (0.05, 0.14, 0))
                for left_ratio, right_ratio, horizontal_shift in crop_attempts:
                    label_crop = self._image_label_crop(
                        question_crop,
                        row,
                        horizontal_shift=horizontal_shift,
                        left_ratio=left_ratio,
                        right_ratio=right_ratio,
                    )
                    if label_crop is None:
                        continue
                    recognition = self.letter_recognizer.recognize(label_crop)
                    ocr_was_run = True
                    if recognition is None:
                        continue
                    letter = self._extract_letter(recognition.text)
                    if letter is not None:
                        readings.append((letter, recognition.confidence))
                        if (
                            letter == expected_letter
                            and recognition.confidence >= IMAGE_FALLBACK_OCR_CONFIDENCE_THRESHOLD
                        ):
                            break
                expected_reading = next(
                    (
                        reading
                        for reading in readings
                        if reading[0] == expected_letter
                        and reading[1] >= IMAGE_FALLBACK_OCR_CONFIDENCE_THRESHOLD
                    ),
                    None,
                )
                labels.append(expected_letter if expected_reading else None)
                if expected_reading is not None:
                    confidences.append(expected_reading[1])

            label_sequence = validate_option_labels(tuple(labels), question.options_count)
            if label_sequence.is_valid:
                valid_sequences.append((rows, tuple(confidences), label_sequence.missing_index))
                if len(valid_sequences) > 1:
                    break

        if len(valid_sequences) != 1:
            reason = (
                "A imagem permite mais de uma sequência de alternativas. Revise a questão na foto."
                if len(valid_sequences) > 1
                else "Não conseguimos ler a sequência de alternativas. Revise os rótulos na foto."
            )
            return self._uncertain(
                question.question_number,
                reason,
                source="image_analysis",
                ocr_was_run=ocr_was_run,
            )

        rows, confidences, missing_index = valid_sequences[0]
        marked_rows = prechecked_marked_rows or detect_marked_rows(question_crop, rows)
        if not marked_rows:
            return self._uncertain(
                question.question_number,
                "Não identificamos uma marca única. Confirme se está em branco ou escolha a letra.",
                source="image_analysis",
                ocr_was_run=ocr_was_run,
            )
        if len(marked_rows) > 1:
            return self._uncertain(
                question.question_number,
                "Há marcas em mais de uma alternativa. Confira a imagem e escolha a resposta.",
                source="image_analysis",
                ocr_was_run=ocr_was_run,
            )

        marked_index = marked_rows[0]
        if missing_index is not None and missing_index != marked_index:
            return self._uncertain(
                question.question_number,
                "A marca e o rótulo ilegível não coincidem. Revise a associação na foto.",
                source="image_analysis",
                ocr_was_run=ocr_was_run,
            )

        letter = chr(ord("A") + marked_index)
        return AnswerSuggestion(
            question.question_number,
            letter,
            min(confidences) if confidences else None,
            True,
            "Sugestão pela análise da imagem e sequência OCR. Confirme na foto antes de fechar a nota.",
            "image_analysis",
            ocr_was_run,
        )

    @staticmethod
    def _align_option_row_sequences(
        row_sequences: tuple[tuple[RowBand, ...], ...], option_boxes: tuple[Box, ...]
    ) -> tuple[tuple[RowBand, ...], ...]:
        """Keep image row groups whose centers agree with separated YOLO option boxes."""
        if not row_sequences or len(option_boxes) < 2:
            return ()
        option_gaps = [
            current.center_y - previous.center_y
            for previous, current in zip(option_boxes, option_boxes[1:], strict=False)
        ]
        if not option_gaps or min(option_gaps) <= 0:
            return ()
        alignment_tolerance = max(5.0, median(option_gaps) * 0.2)
        return tuple(
            rows
            for rows in row_sequences
            if len(rows) == len(option_boxes)
            and all(
                abs(row.center_y - option.center_y) <= alignment_tolerance
                for row, option in zip(rows, option_boxes, strict=True)
            )
        )

    @staticmethod
    def _image_label_crop(
        question_crop: Image.Image,
        row: RowBand,
        *,
        horizontal_shift: int = 0,
        left_ratio: float = 0.05,
        right_ratio: float = 0.14,
    ) -> Image.Image | None:
        width, height = question_crop.size
        left = max(0, int(width * left_ratio) + horizontal_shift)
        right = min(width, max(left + 1, int(width * right_ratio)))
        crop_height = max(13, int(round(row.height * 1.35)))
        padding_y = int(round(crop_height * 0.38))
        top = max(0, row.top - padding_y)
        bottom = min(height, top + crop_height)
        if right <= left or bottom <= top:
            return None
        label_crop = question_crop.crop((left, top, right, bottom))
        return label_crop.resize((label_crop.width * 3, max(36, label_crop.height * 3)))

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
                "Não localizamos uma marca com segurança. Confirme se está em branco ou escolha a letra.",
                source="yolo_boxes",
            )
        if len(responses) != 1:
            return cls._uncertain(
                question.question_number,
                "O YOLO detectou mais de uma marca. Confira a imagem e escolha a resposta.",
                source="yolo_boxes",
            )
        response = responses[0]
        matched = [option for option in options if cls._response_is_inside_option(response, option)]
        if len(matched) != 1:
            return cls._uncertain(
                question.question_number,
                "A marca não pôde ser associada a uma alternativa. Confira a questão na foto.",
                source="yolo_boxes",
            )

        option = matched[0]
        label_crop_bounds = cls._label_crop_bounds(option, question_crop.size)
        if label_crop_bounds is None:
            return cls._uncertain(
                question.question_number,
                "O recorte da letra ficou vazio. Confira o enquadramento da questão.",
                source="yolo_boxes",
            )
        recognition: Recognition | None = recognize(question_crop.crop(label_crop_bounds))
        if recognition is None:
            return cls._uncertain(
                question.question_number,
                "O OCR não conseguiu ler o rótulo da alternativa. Revise a letra na foto.",
                source="yolo_boxes",
                ocr_was_run=True,
            )
        letter = cls._extract_letter(recognition.text)
        if letter is None or letter not in tuple(
            chr(ord("A") + index) for index in range(question.options_count)
        ):
            return cls._uncertain(
                question.question_number,
                "O OCR não reconheceu um rótulo válido. Revise a letra na foto.",
                source="yolo_boxes",
                ocr_was_run=True,
            )
        if recognition.confidence < OCR_CONFIDENCE_THRESHOLD:
            return cls._uncertain(
                question.question_number,
                "A leitura da letra ficou pouco nítida. Revise a alternativa na foto.",
                source="yolo_boxes",
                ocr_was_run=True,
            )

        confidence = min(option.confidence, response.confidence, recognition.confidence)
        return AnswerSuggestion(
            question.question_number,
            letter,
            confidence,
            True,
            "Sugestão pelo YOLO e OCR. Confirme a letra na foto antes de fechar a nota.",
            "yolo_boxes",
            True,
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
    def _uncertain(
        question_number: int,
        reason: str,
        *,
        source: Literal["yolo_boxes", "image_analysis"] | None = None,
        ocr_was_run: bool = False,
    ) -> AnswerSuggestion:
        return AnswerSuggestion(question_number, None, None, True, reason, source, ocr_was_run)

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

"""YOLO question and marked-option inference used by the production grading flow."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, replace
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
QUESTION_NUMBER_OCR_THRESHOLD = 0.55
SUGGESTIONS_DISABLED_REASON = (
    "A sugestão automática está desativada enquanto os pesos não atingirem "
    "o critério de cobertura. Confira a marcação na foto."
)


@dataclass(frozen=True)
class QuestionToRead:
    question_number: int
    options_count: int
    printed_number: int | None = None

    @property
    def expected_printed_number(self) -> int:
        return self.printed_number or self.question_number


@dataclass(frozen=True)
class AnswerSuggestion:
    question_number: int
    read_option: str | None
    confidence: float | None
    is_uncertain: bool
    uncertainty_reason: str | None
    suggestion_source: Literal["yolo_boxes", "image_analysis"] | None = None
    ocr_was_run: bool = False
    question_located: bool = True
    detected_printed_number: int | None = None
    question_region: tuple[float, float, float, float] | None = None
    question_region_id: str | None = None
    detected_question_regions: tuple[QuestionRegion, ...] = ()


@dataclass(frozen=True)
class QuestionRegion:
    id: str
    detected_printed_number: int | None
    region: tuple[float, float, float, float]


def apply_suggestion_release_gate(
    suggestions: tuple[AnswerSuggestion, ...], *, enabled: bool
) -> tuple[AnswerSuggestion, ...]:
    if enabled:
        return suggestions
    return tuple(
        replace(
            suggestion,
            read_option=None,
            confidence=None,
            is_uncertain=True,
            uncertainty_reason=SUGGESTIONS_DISABLED_REASON,
        )
        if suggestion.read_option is not None
        else suggestion
        for suggestion in suggestions
    )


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
        regions, candidate_regions, number_ocr_was_run = self._associate_question_regions(
            question_boxes, image, questions
        )
        suggestions: list[AnswerSuggestion] = []
        for question in questions:
            region = regions.get(question.question_number)
            if region is None:
                suggestions.append(
                    self._uncertain(
                        question.question_number,
                        f"Não localizamos a questão impressa {question.expected_printed_number} na foto. "
                        "Confira o enquadramento ou envie uma folha completa.",
                        question_located=False,
                        ocr_was_run=number_ocr_was_run,
                    )
                )
                continue
            question_box, detected_number, crop_bounds, region_id = region
            crop = image.crop(crop_bounds)
            detections = self._predict(self.answer_model, crop, OPTION_IMAGE_SIZE)
            options = sorted(detections.get("option", ()), key=lambda box: box.center_y)
            if not self._has_separated_vertical_options(options, question.options_count):
                suggestion = self._suggest_from_image(question, crop)
                suggestions.append(
                    self._attach_question_region(
                        suggestion,
                        question_box,
                        detected_number,
                        region_id,
                        image.size,
                        ocr_was_run=True,
                    )
                )
                continue
            yolo_suggestion = self._suggest_option(
                question,
                options,
                detections.get("response", ()),
                crop,
                self.letter_recognizer.recognize,
            )
            suggestion = (
                yolo_suggestion
                if yolo_suggestion.read_option is not None
                else self._suggest_from_image(question, crop, tuple(options))
            )
            suggestions.append(
                self._attach_question_region(
                    suggestion,
                    question_box,
                    detected_number,
                    region_id,
                    image.size,
                    ocr_was_run=True,
                )
            )

        if suggestions:
            suggestions[0] = replace(
                suggestions[0], detected_question_regions=candidate_regions
            )

        return tuple(suggestions)

    def _associate_question_regions(
        self,
        detections: dict[str, tuple[Box, ...]],
        image: Image.Image,
        questions: tuple[QuestionToRead, ...],
    ) -> tuple[
        dict[int, tuple[Box, int, tuple[int, int, int, int], str]],
        tuple[QuestionRegion, ...],
        bool,
    ]:
        expected_by_printed = {question.expected_printed_number: question for question in questions}
        matches: dict[int, list[tuple[Box, int, tuple[int, int, int, int], str]]] = {}
        sorted_boxes = sorted(
            detections.get("question", ()), key=lambda box: (box.y1, box.x1, box.y2, box.x2)
        )
        candidate_regions: list[QuestionRegion] = []
        number_ocr_was_run = False
        for index, question_box in enumerate(sorted_boxes, start=1):
            bounds = self._crop_bounds(question_box, image.width, image.height)
            if bounds is None:
                continue
            region_id = f"region-{index:04d}"
            normalized_box = (
                max(0.0, question_box.x1 / image.width),
                max(0.0, question_box.y1 / image.height),
                min(1.0, question_box.x2 / image.width),
                min(1.0, question_box.y2 / image.height),
            )
            crop = image.crop(bounds)
            number_crop = self._question_number_crop(crop)
            recognition = self.letter_recognizer.recognize(number_crop) if number_crop else None
            number_ocr_was_run = number_ocr_was_run or number_crop is not None
            number_match = (
                re.search(r"\d{1,4}", recognition.text)
                if recognition is not None
                and recognition.confidence >= QUESTION_NUMBER_OCR_THRESHOLD
                else None
            )
            printed_number = int(number_match.group()) if number_match is not None else None
            candidate_regions.append(
                QuestionRegion(region_id, printed_number, normalized_box)
            )
            if printed_number is None:
                continue
            question = expected_by_printed.get(printed_number)
            if question is None:
                continue
            matches.setdefault(question.question_number, []).append(
                (question_box, printed_number, bounds, region_id)
            )
        return (
            {
                question_number: candidates[0]
                for question_number, candidates in matches.items()
                if len(candidates) == 1
            },
            tuple(candidate_regions),
            number_ocr_was_run,
        )

    @staticmethod
    def _question_number_crop(question_crop: Image.Image) -> Image.Image | None:
        width, height = question_crop.size
        right = min(width, max(48, int(width * 0.36)))
        bottom = min(height, max(42, int(height * 0.18)))
        if right <= 0 or bottom <= 0:
            return None
        number_crop = question_crop.crop((0, 0, right, bottom))
        return number_crop.resize((number_crop.width * 2, number_crop.height * 2))

    @staticmethod
    def _attach_question_region(
        suggestion: AnswerSuggestion,
        question_box: Box,
        detected_number: int,
        region_id: str,
        image_size: tuple[int, int],
        *,
        ocr_was_run: bool,
    ) -> AnswerSuggestion:
        width, height = image_size
        normalized_box = (
            max(0.0, question_box.x1 / width),
            max(0.0, question_box.y1 / height),
            min(1.0, question_box.x2 / width),
            min(1.0, question_box.y2 / height),
        )
        return replace(
            suggestion,
            question_located=True,
            detected_printed_number=detected_number,
            question_region=normalized_box,
            question_region_id=region_id,
            ocr_was_run=suggestion.ocr_was_run or ocr_was_run,
        )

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

        marked_index = options.index(matched[0])
        labels: list[str | None] = []
        confidences: list[float] = []
        ocr_was_run = False
        for option in options:
            label_crop_bounds = cls._label_crop_bounds(option, question_crop.size)
            if label_crop_bounds is None:
                labels.append(None)
                continue
            recognition: Recognition | None = recognize(question_crop.crop(label_crop_bounds))
            ocr_was_run = True
            if recognition is None or recognition.confidence < OCR_CONFIDENCE_THRESHOLD:
                labels.append(None)
                continue
            label = cls._extract_letter(recognition.text)
            labels.append(label)
            if label is not None:
                confidences.append(recognition.confidence)

        sequence = validate_option_labels(tuple(labels), question.options_count)
        if not sequence.is_valid:
            return cls._uncertain(
                question.question_number,
                "Os rótulos não formam uma sequência legível. Confira as alternativas na foto.",
                source="yolo_boxes",
                ocr_was_run=ocr_was_run,
            )
        if sequence.missing_index is not None and sequence.missing_index != marked_index:
            return cls._uncertain(
                question.question_number,
                "Um rótulo está ilegível e não corresponde à linha marcada. Confira a alternativa na foto.",
                source="yolo_boxes",
                ocr_was_run=ocr_was_run,
            )

        letter = chr(ord("A") + marked_index)
        confidence = min(option.confidence, response.confidence, min(confidences))
        return AnswerSuggestion(
            question.question_number,
            letter,
            confidence,
            True,
            "Sugestão pela posição YOLO e sequência OCR. Confirme a letra na foto antes de fechar a nota.",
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
            box_width,
            max(OCR_LABEL_MIN_WIDTH, min(80, int(box_width * OCR_LABEL_WIDTH_RATIO))),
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
        question_located: bool = True,
    ) -> AnswerSuggestion:
        return AnswerSuggestion(
            question_number,
            None,
            None,
            True,
            reason,
            source,
            ocr_was_run,
            question_located=question_located,
        )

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

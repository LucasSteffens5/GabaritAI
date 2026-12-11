from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from types import SimpleNamespace
from time import perf_counter

import pytest
from gabaritai_ml.inference import (
    OPTION_IMAGE_SIZE,
    Box,
    QuestionToRead,
    YoloAnswerReader,
    apply_suggestion_release_gate,
)
from gabaritai_ml.image_fallback import (
    RowBand,
    detect_marked_rows,
    find_option_row_sequences,
    validate_option_labels,
)
from gabaritai_ml.ocr import OCR_MODEL_VERSION, Recognition
from PIL import Image


@dataclass
class FakeTensor:
    values: list[object]

    def tolist(self) -> list[object]:
        return self.values


@dataclass
class FakeBoxes:
    xyxy: FakeTensor
    cls: FakeTensor
    conf: FakeTensor


@dataclass
class FakeResult:
    boxes: FakeBoxes


class FakeModel:
    def __init__(self, names: dict[int, str], detections: list[tuple[int, list[float], float]]):
        self.names = names
        self.detections = detections
        self.predict_count = 0

    def predict(self, **_options: object) -> list[FakeResult]:
        self.predict_count += 1
        return [
            FakeResult(
                FakeBoxes(
                    FakeTensor([box for _class_id, box, _confidence in self.detections]),
                    FakeTensor(
                        [float(class_id) for class_id, _box, _confidence in self.detections]
                    ),
                    FakeTensor([confidence for _class_id, _box, confidence in self.detections]),
                )
            )
        ]


class FakeFactory:
    def __init__(self, question_model: FakeModel, answer_model: FakeModel):
        self.models = iter((question_model, answer_model))

    def __call__(self, _checkpoint: str) -> FakeModel:
        return next(self.models)


class FakeLetterRecognizer:
    model_version = OCR_MODEL_VERSION

    def __init__(
        self,
        text: str | None = None,
        confidence: float = 0.95,
        printed_numbers: tuple[str, ...] = ("1",),
        labels: tuple[str, ...] = ("A)", "B)", "C)", "D)"),
    ):
        self.text = text
        self.confidence = confidence
        self.printed_numbers = printed_numbers
        self.labels = labels
        self.number_index = 0
        self.label_index = 0
        self.received_sizes: list[tuple[int, int]] = []

    def recognize(self, image: Image.Image) -> Recognition:
        self.received_sizes.append(image.size)
        if image.width >= 150 or image.height >= 90:
            text = self.printed_numbers[min(self.number_index, len(self.printed_numbers) - 1)]
            self.number_index += 1
            return Recognition(text, self.confidence)
        text = self.text or self.labels[self.label_index % len(self.labels)]
        self.label_index += 1
        return Recognition(text, self.confidence)


def reader(
    tmp_path,
    answer_detections: list[tuple[int, list[float], float]],
    *,
    ocr_text: str = "B)",
    ocr_confidence: float = 0.95,
) -> YoloAnswerReader:
    question_path = tmp_path / "stage1.pt"
    answer_path = tmp_path / "stage2.pt"
    question_path.write_bytes(b"stage one")
    answer_path.write_bytes(b"stage two")
    factory = FakeFactory(
        FakeModel({0: "question"}, [(0, [25, 25, 475, 475], 0.99)]),
        FakeModel({0: "option", 1: "response"}, answer_detections),
    )
    letter_recognizer = FakeLetterRecognizer(
        None if ocr_text == "B)" else ocr_text,
        ocr_confidence,
    )
    return YoloAnswerReader(
        question_path,
        answer_path,
        model_factory=factory,
        letter_recognizer=letter_recognizer,
    )


def reader_with_question_regions(
    tmp_path,
    question_detections: list[tuple[int, list[float], float]],
    printed_numbers: tuple[str, ...],
) -> tuple[YoloAnswerReader, FakeModel]:
    question_path = tmp_path / "stage1-regions.pt"
    answer_path = tmp_path / "stage2-regions.pt"
    question_path.write_bytes(b"stage one regions")
    answer_path.write_bytes(b"stage two regions")
    question_model = FakeModel({0: "question"}, question_detections)
    answer_model = FakeModel({0: "option", 1: "response"}, [])
    answer_reader = YoloAnswerReader(
        question_path,
        answer_path,
        model_factory=FakeFactory(question_model, answer_model),
        letter_recognizer=FakeLetterRecognizer(printed_numbers=printed_numbers),
    )
    return answer_reader, answer_model


def image_bytes() -> bytes:
    from io import BytesIO

    buffer = BytesIO()
    Image.new("RGB", (500, 500), "white").save(buffer, format="PNG")
    return buffer.getvalue()


def four_options() -> list[tuple[int, list[float], float]]:
    return [(0, [50, 20 + index * 80, 450, 65 + index * 80], 0.9) for index in range(4)]


def test_yolo_option_suggestion_always_requires_human_confirmation(tmp_path) -> None:
    detections = [*four_options(), (1, [100, 105, 150, 125], 0.88)]
    answer_reader = reader(tmp_path, detections)

    answers = answer_reader.read(_image_with_marked_options((1,)), (QuestionToRead(1, 4),))

    assert answers[0].read_option == "B"
    assert answers[0].confidence == 0.88
    assert answers[0].is_uncertain is True
    assert "Confirme" in answers[0].uncertainty_reason


def test_release_gate_suppresses_unqualified_suggestions_without_losing_read_metadata(
    tmp_path,
) -> None:
    answer_reader = reader(
        tmp_path,
        [*four_options(), (1, [100, 100, 150, 120], 0.99)],
    )
    answer = answer_reader.read(
        _image_with_marked_options((1,), option_count=4), (QuestionToRead(1, 4),)
    )

    gated = apply_suggestion_release_gate(answer, enabled=False)[0]
    enabled = apply_suggestion_release_gate(answer, enabled=True)[0]

    assert gated.read_option is None
    assert gated.confidence is None
    assert "desativada" in gated.uncertainty_reason
    assert gated.suggestion_source == "yolo_boxes"
    assert gated.ocr_was_run is True
    assert gated.question_located is True
    assert enabled.read_option == answer[0].read_option


def test_ocr_label_sequence_must_match_option_positions(tmp_path) -> None:
    detections = [*four_options(), (1, [100, 105, 150, 125], 0.88)]
    answer_reader = reader(tmp_path, detections, ocr_text="D) texto da alternativa")

    answers = answer_reader.read(_image_with_marked_options((1,)), (QuestionToRead(1, 4),))

    assert answers[0].read_option is None
    assert answers[0].is_uncertain is True
    assert "sequência" in answers[0].uncertainty_reason


def test_ocr_receives_only_the_printed_letter_region(tmp_path) -> None:
    detections = [*four_options(), (1, [100, 105, 150, 125], 0.88)]
    answer_reader = reader(tmp_path, detections)

    answer_reader.read(image_bytes(), (QuestionToRead(1, 4),))

    recognizer = answer_reader.letter_recognizer
    assert isinstance(recognizer, FakeLetterRecognizer)
    assert len(recognizer.received_sizes) == 5
    number_width, _ = recognizer.received_sizes[0]
    assert number_width >= 200
    for crop_width, crop_height in recognizer.received_sizes[1:]:
        assert 20 < crop_width < 100
        assert crop_height < 70


def test_low_confidence_or_invalid_ocr_letter_needs_manual_review(tmp_path) -> None:
    detections = [*four_options(), (1, [100, 105, 150, 125], 0.98)]

    low_confidence = reader(tmp_path, detections, ocr_text="B", ocr_confidence=0.84)
    low_confidence_result = low_confidence.read(image_bytes(), (QuestionToRead(1, 4),))[0]

    invalid_letter = reader(tmp_path, detections, ocr_text="Q", ocr_confidence=0.99)
    invalid_letter_result = invalid_letter.read(image_bytes(), (QuestionToRead(1, 4),))[0]

    assert low_confidence_result.read_option is None
    assert invalid_letter_result.read_option is None


def test_paddle_recognizer_selects_latin_model_and_cpu(monkeypatch, tmp_path) -> None:
    from gabaritai_ml.ocr import PaddleLetterRecognizer

    settings: dict[str, object] = {}

    def make_text_recognition(**options: object) -> object:
        settings.update(options)
        return object()

    monkeypatch.setitem(
        sys.modules,
        "paddle",
        SimpleNamespace(set_device=lambda device: settings.update(device=device)),
    )
    monkeypatch.setitem(
        sys.modules,
        "paddleocr",
        SimpleNamespace(TextRecognition=make_text_recognition),
    )

    PaddleLetterRecognizer(tmp_path)

    assert settings["model_name"] == "latin_PP-OCRv5_mobile_rec"
    assert settings["model_dir"] == str(tmp_path)
    assert settings["device"] == "cpu"
    assert settings["cpu_threads"] == 2


def test_missing_mark_is_not_recorded_as_an_automatic_blank(tmp_path) -> None:
    answer_reader = reader(tmp_path, four_options())

    answers = answer_reader.read(image_bytes(), (QuestionToRead(1, 4),))

    assert answers[0].read_option is None
    assert answers[0].is_uncertain is True
    assert answers[0].suggestion_source == "image_analysis"
    assert answers[0].ocr_was_run is True
    assert "marca" in answers[0].uncertainty_reason


def test_multiple_marked_options_need_manual_resolution(tmp_path) -> None:
    detections = [
        *four_options(),
        (1, [100, 30, 150, 50], 0.95),
        (1, [100, 105, 150, 125], 0.93),
    ]
    answer_reader = reader(tmp_path, detections)

    answers = answer_reader.read(image_bytes(), (QuestionToRead(1, 4),))

    assert answers[0].read_option is None
    assert answers[0].is_uncertain is True
    assert answers[0].suggestion_source == "image_analysis"


def test_layout_with_missing_question_never_shifts_answers_between_students_questions(
    tmp_path,
) -> None:
    question_path = tmp_path / "stage1.pt"
    answer_path = tmp_path / "stage2.pt"
    question_path.write_bytes(b"stage one")
    answer_path.write_bytes(b"stage two")
    factory = FakeFactory(
        FakeModel({0: "question"}, [(0, [25, 25, 475, 475], 0.99)]),
        FakeModel({0: "option", 1: "response"}, [*four_options(), (1, [100, 90, 150, 110], 0.88)]),
    )
    answer_reader = YoloAnswerReader(
        question_path,
        answer_path,
        model_factory=factory,
        letter_recognizer=FakeLetterRecognizer(),
    )

    answers = answer_reader.read(
        _image_with_marked_options((1,), option_count=4),
        (QuestionToRead(1, 4), QuestionToRead(2, 4)),
    )

    assert [answer.read_option for answer in answers] == ["B", None]
    assert [answer.question_located for answer in answers] == [True, False]
    assert all(answer.is_uncertain for answer in answers)


def test_two_overlapping_columns_are_linked_by_printed_number_not_vertical_order(tmp_path) -> None:
    answer_reader, answer_model = reader_with_question_regions(
        tmp_path,
        [
            (0, [260, 80, 480, 360], 0.98),
            (0, [20, 10, 235, 250], 0.97),
        ],
        ("27", "28"),
    )

    answers = answer_reader.read(
        image_bytes(),
        (
            QuestionToRead(1, 4, printed_number=27),
            QuestionToRead(2, 4, printed_number=28),
        ),
    )

    assert [answer.question_located for answer in answers] == [True, True]
    assert [answer.detected_printed_number for answer in answers] == [27, 28]
    assert answers[0].question_region is not None and answers[0].question_region[0] < 0.1
    assert answers[1].question_region is not None and answers[1].question_region[0] > 0.5
    assert [region.detected_printed_number for region in answers[0].detected_question_regions] == [
        27,
        28,
    ]
    assert answers[1].detected_question_regions == ()
    assert all(answer.ocr_was_run for answer in answers)
    assert answer_model.predict_count == 2


def test_partial_page_does_not_shift_a_detected_question_to_the_first_internal_id(tmp_path) -> None:
    answer_reader, answer_model = reader_with_question_regions(
        tmp_path,
        [(0, [260, 80, 480, 360], 0.98)],
        ("28",),
    )

    answers = answer_reader.read(
        image_bytes(),
        (
            QuestionToRead(1, 4, printed_number=27),
            QuestionToRead(2, 4, printed_number=28),
        ),
    )

    assert answers[0].question_located is False
    assert answers[0].read_option is None
    assert answers[1].question_located is True
    assert answers[1].detected_printed_number == 28
    assert answers[0].ocr_was_run is True
    assert [region.id for region in answers[0].detected_question_regions] == ["region-0001"]
    assert answer_model.predict_count == 1


def test_duplicate_detected_question_number_stays_unlinked(tmp_path) -> None:
    answer_reader, answer_model = reader_with_question_regions(
        tmp_path,
        [
            (0, [20, 10, 235, 250], 0.98),
            (0, [260, 80, 480, 360], 0.97),
        ],
        ("28", "28"),
    )

    answers = answer_reader.read(
        image_bytes(),
        (
            QuestionToRead(1, 4, printed_number=27),
            QuestionToRead(2, 4, printed_number=28),
        ),
    )

    assert [answer.question_located for answer in answers] == [False, False]
    assert [answer.read_option for answer in answers] == [None, None]
    assert answer_model.predict_count == 0


def test_wrong_class_contract_rejects_checkpoint(tmp_path) -> None:
    question_path = tmp_path / "stage1.pt"
    answer_path = tmp_path / "stage2.pt"
    question_path.write_bytes(b"stage one")
    answer_path.write_bytes(b"stage two")
    factory = FakeFactory(
        FakeModel({0: "option"}, []),
        FakeModel({0: "option", 1: "response"}, []),
    )

    try:
        YoloAnswerReader(
            question_path,
            answer_path,
            model_factory=factory,
            letter_recognizer=FakeLetterRecognizer(),
        )
    except ValueError as error:
        assert "contrato de classes esperado" in str(error)
    else:
        raise AssertionError("um detector de alternativa não pode carregar como stage1")


def _synthetic_option_rows(*marked_rows: int, option_count: int = 5) -> Image.Image:
    import cv2
    import numpy as np

    pixels = np.full((220, 400), 245, dtype=np.uint8)
    row_tops = (30, 65, 100, 135, 170)
    for index, (letter, top) in enumerate(
        zip("ABCDE"[:option_count], row_tops[:option_count], strict=True)
    ):
        cv2.putText(pixels, f"{letter})", (24, top + 10), cv2.FONT_HERSHEY_SIMPLEX, 0.35, 20, 1)
        if index in marked_rows:
            cv2.line(pixels, (14, top + 2), (30, top + 14), 0, 2)
            cv2.line(pixels, (30, top + 2), (14, top + 14), 0, 2)
    return Image.fromarray(pixels)


def test_image_fallback_finds_complete_vertical_answer_rows() -> None:
    image = _synthetic_option_rows()

    sequences = find_option_row_sequences(image, 5)

    assert len(sequences) == 1
    assert len(sequences[0]) == 5
    assert list(detect_marked_rows(image, sequences[0])) == []


def test_image_fallback_rejects_cropped_answer_rows() -> None:
    image = _synthetic_option_rows().crop((0, 0, 400, 155))

    assert find_option_row_sequences(image, 5) == ()


def test_image_fallback_identifies_unique_and_multiple_ink_marks() -> None:
    rows = find_option_row_sequences(_synthetic_option_rows(), 5)[0]

    single_mark = detect_marked_rows(_synthetic_option_rows(1), rows)
    multiple_marks = detect_marked_rows(_synthetic_option_rows(1, 4), rows)

    assert single_mark == (1,)
    assert multiple_marks == (1, 4)


def test_option_labels_allow_only_one_missing_label_at_its_expected_position() -> None:
    recovered = validate_option_labels(("A", None, "C", "D", "E"), 5)
    incomplete = validate_option_labels(("A", None, "C", None, "E"), 5)
    out_of_order = validate_option_labels(("A", "C", "B", "D", "E"), 5)

    assert recovered.is_valid is True
    assert recovered.missing_index == 1
    assert incomplete.is_valid is False
    assert out_of_order.is_valid is False


def test_evaluation_maps_mark_boxes_to_their_vertical_answer_row() -> None:
    options = [Box(200, 100 + index * 60, 400, 140 + index * 60, 1.0) for index in range(5)]
    responses = [Box(5, 295, 25, 315, 1.0), Box(8, 298, 28, 318, 1.0)]
    multiple_rows = [responses[0], Box(5, 175, 25, 195, 1.0)]

    assert _ground_truth_response_row(options, responses) == 3
    assert _ground_truth_response_row(options, multiple_rows) is None


def _ground_truth_response_row(options: list[Box], responses: list[Box]) -> int | None:
    if len(options) < 2 or not responses:
        return None
    ordered = sorted(options, key=lambda box: box.center_y)
    gaps = [
        current.center_y - previous.center_y
        for previous, current in zip(ordered, ordered[1:], strict=False)
    ]
    if not gaps or min(gaps) <= 0:
        return None
    typical_gap = median(gaps)
    matched_rows: list[int] = []
    for response in responses:
        distances = sorted(
            (abs(response.center_y - option.center_y), index)
            for index, option in enumerate(ordered)
        )
        distance, nearest_index = distances[0]
        tolerance = min(
            (ordered[nearest_index].y2 - ordered[nearest_index].y1) / 2,
            typical_gap * 0.45,
        )
        if distance > tolerance or distances[1][0] - distance < typical_gap * 0.15:
            return None
        matched_rows.append(nearest_index)
    return matched_rows[0] if len(set(matched_rows)) == 1 else None


def test_image_rows_are_anchored_to_matching_yolo_option_boxes() -> None:
    option_boxes = tuple(
        Box(10, center - 5, 80, center + 5, 0.9)
        for center in (40, 80, 120, 160, 200)
    )
    matching_rows = tuple(RowBand(center - 8, center + 8) for center in (40, 80, 120, 160, 200))
    shifted_rows = tuple(RowBand(center - 18, center - 2) for center in (40, 80, 120, 160, 200))

    aligned = YoloAnswerReader._align_option_row_sequences(
        (shifted_rows, matching_rows), option_boxes
    )

    assert aligned == (matching_rows,)


class SequenceLetterRecognizer:
    model_version = OCR_MODEL_VERSION

    def __init__(self) -> None:
        self.calls = 0

    def recognize(self, image: Image.Image) -> Recognition:
        del image
        letter = "ABCDE"[self.calls]
        self.calls += 1
        return Recognition(f"{letter})", 0.99)


class RasuredSecondLabelRecognizer(SequenceLetterRecognizer):
    def recognize(self, image: Image.Image) -> Recognition | None:
        del image
        call = self.calls
        self.calls += 1
        if 1 <= call <= 4:
            return None
        letter = {0: "A", 5: "C", 6: "D", 7: "E"}[call]
        return Recognition(f"{letter})", 0.99)


class QuestionNumberAwareRecognizer:
    model_version = OCR_MODEL_VERSION

    def __init__(self, recognizer: SequenceLetterRecognizer, printed_number: int = 34) -> None:
        self.recognizer = recognizer
        self.printed_number = printed_number

    def recognize(self, image: Image.Image) -> Recognition:
        if image.width >= 150:
            return Recognition(str(self.printed_number), 0.99)
        return self.recognizer.recognize(image)


def _reader_with_image_fallback(tmp_path, recognizer: SequenceLetterRecognizer) -> YoloAnswerReader:
    question_path = tmp_path / "stage1.pt"
    answer_path = tmp_path / "stage2.pt"
    question_path.write_bytes(b"stage one")
    answer_path.write_bytes(b"stage two")
    return YoloAnswerReader(
        question_path,
        answer_path,
        model_factory=FakeFactory(
            FakeModel({0: "question"}, [(0, [50, 50, 450, 270], 0.99)]),
            FakeModel({0: "option", 1: "response"}, []),
        ),
        letter_recognizer=QuestionNumberAwareRecognizer(recognizer),
    )


def _image_with_marked_options(
    marked_rows: tuple[int, ...], option_count: int = 5
) -> bytes:
    from io import BytesIO

    image = Image.new("RGB", (500, 320), "white")
    image.paste(
        _synthetic_option_rows(*marked_rows, option_count=option_count).convert("RGB"),
        (50, 50),
    )
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def test_yolo_miss_uses_image_rows_and_preserves_human_confirmation(tmp_path) -> None:
    recognizer = SequenceLetterRecognizer()
    answer_reader = _reader_with_image_fallback(tmp_path, recognizer)

    answer = answer_reader.read(_image_with_marked_options((1,)), (QuestionToRead(34, 5),))[0]

    assert answer.read_option == "B"
    assert answer.is_uncertain is True
    assert answer.suggestion_source == "image_analysis"
    assert answer.ocr_was_run is True
    assert recognizer.calls == 5


def test_ambiguous_yolo_marks_use_its_separated_option_rows_as_image_anchors(tmp_path) -> None:
    from io import BytesIO

    from PIL import ImageDraw

    option_detections = [
        (0, [10, 55 + index * 35, 100, 75 + index * 35], 0.92)
        for index in range(5)
    ]
    response_detections = [
        (1, [15, 95, 35, 105], 0.91),
        (1, [20, 94, 40, 106], 0.89),
    ]
    answer_reader = reader(
        tmp_path,
        [*option_detections, *response_detections],
    )
    recognizer = SequenceLetterRecognizer()
    answer_reader.letter_recognizer = QuestionNumberAwareRecognizer(recognizer)
    page = Image.new("RGB", (500, 500), "white")
    draw = ImageDraw.Draw(page)
    draw.line((40, 115, 55, 135), fill="black", width=3)
    draw.line((55, 115, 40, 135), fill="black", width=3)
    output = BytesIO()
    page.save(output, format="PNG")

    answer = answer_reader.read(output.getvalue(), (QuestionToRead(34, 5),))[0]

    assert answer.read_option == "B"
    assert answer.suggestion_source == "image_analysis"
    assert answer.ocr_was_run is True
    assert recognizer.calls == 5


def test_yolo_miss_with_no_mark_stays_in_manual_review(tmp_path) -> None:
    answer_reader = _reader_with_image_fallback(tmp_path, SequenceLetterRecognizer())

    answer = answer_reader.read(_image_with_marked_options(()), (QuestionToRead(34, 5),))[0]

    assert answer.read_option is None
    assert answer.is_uncertain is True
    assert answer.suggestion_source == "image_analysis"
    assert answer.ocr_was_run is True
    assert "marca" in answer.uncertainty_reason.lower()


def test_yolo_miss_with_multiple_marks_stays_in_manual_review(tmp_path) -> None:
    answer_reader = _reader_with_image_fallback(tmp_path, SequenceLetterRecognizer())

    answer = answer_reader.read(_image_with_marked_options((1, 4)), (QuestionToRead(34, 5),))[0]

    assert answer.read_option is None
    assert answer.is_uncertain is True
    assert answer.suggestion_source == "image_analysis"
    assert "mais de uma" in answer.uncertainty_reason.lower()


def test_yolo_miss_can_recover_a_single_rasured_label_from_its_sequence_slot(tmp_path) -> None:
    recognizer = RasuredSecondLabelRecognizer()
    answer_reader = _reader_with_image_fallback(tmp_path, recognizer)

    answer = answer_reader.read(_image_with_marked_options((1,)), (QuestionToRead(34, 5),))[0]

    assert answer.read_option == "B"
    assert answer.is_uncertain is True
    assert answer.suggestion_source == "image_analysis"
    assert answer.ocr_was_run is True


def test_yolo_miss_with_cropped_alternatives_stays_in_manual_review(tmp_path) -> None:
    from io import BytesIO

    cropped_page = Image.open(BytesIO(_image_with_marked_options((1,)))).crop((0, 0, 500, 195))
    output = BytesIO()
    cropped_page.save(output, format="PNG")
    answer_reader = _reader_with_image_fallback(tmp_path, SequenceLetterRecognizer())

    answer = answer_reader.read(output.getvalue(), (QuestionToRead(34, 5),))[0]

    assert answer.read_option is None
    assert answer.is_uncertain is True
    assert answer.suggestion_source == "image_analysis"
    assert "alternativas" in answer.uncertainty_reason.lower()


def test_real_photo_yolo_and_ocr_cpu_regression() -> None:
    import os

    from gabaritai_ml.ocr import PaddleLetterRecognizer

    image_path = Path(os.environ.get("GABARITAI_REAL_REGRESSION_IMAGE", "/regression/reference.png"))
    question_weights = Path(os.environ.get("YOLO_STAGE1_WEIGHTS", "/models/stage1/weights/best.pt"))
    answer_weights = Path(os.environ.get("YOLO_STAGE2_WEIGHTS", "/models/stage2/weights/best.pt"))
    ocr_model_dir = Path(os.environ.get("OCR_MODEL_DIR", "/opt/models/latin-pp-ocrv5-mobile-rec"))
    if not all(path.is_file() for path in (image_path, question_weights, answer_weights)):
        pytest.skip("A foto e os pesos reais só existem no ambiente local de regressão.")

    answer_reader = YoloAnswerReader(
        question_weights,
        answer_weights,
        letter_recognizer=PaddleLetterRecognizer(ocr_model_dir),
        device="cpu",
    )
    start = perf_counter()
    answers = answer_reader.read(
        image_path.read_bytes(),
        (QuestionToRead(34, 5), QuestionToRead(35, 5)),
    )
    latency = perf_counter() - start

    assert [answer.read_option for answer in answers] == ["B", "E"]
    assert all(answer.suggestion_source == "image_analysis" for answer in answers)
    assert all(answer.ocr_was_run for answer in answers)
    assert all(answer.is_uncertain for answer in answers)
    print(f"CPU real-photo regression: 2/2 expected suggestions in {latency:.3f}s")


def test_real_holdout_labels_report_cpu_answer_reading_quality() -> None:
    import os
    from pathlib import Path
    from statistics import mean

    import numpy as np

    from gabaritai_ml.ocr import PaddleLetterRecognizer

    split = os.environ.get("GABARITAI_HOLDOUT_SPLIT", "test")
    holdout = Path(os.environ.get("GABARITAI_HOLDOUT_DIR", "/evaluation/stage2")) / split
    image_dir = holdout / "images"
    label_dir = holdout / "labels"
    question_weights = Path(os.environ.get("YOLO_STAGE1_WEIGHTS", "/models/stage1/weights/best.pt"))
    answer_weights = Path(os.environ.get("YOLO_STAGE2_WEIGHTS", "/models/stage2/weights/best.pt"))
    ocr_model_dir = Path(os.environ.get("OCR_MODEL_DIR", "/opt/models/latin-pp-ocrv5-mobile-rec"))
    if not image_dir.is_dir() or not label_dir.is_dir():
        pytest.skip("O split de teste rotulado só está montado no Compose local.")

    answer_reader = YoloAnswerReader(
        question_weights,
        answer_weights,
        letter_recognizer=PaddleLetterRecognizer(ocr_model_dir),
        device="cpu",
    )
    latencies: list[float] = []
    correct_suggestions = 0
    wrong_suggestions = 0
    wrong_answerable_suggestions = 0
    false_positive_suggestions = 0
    reviewed = 0
    answerable = 0
    review_reasons: dict[str, int] = {}
    skipped_unusable_labels = 0
    false_positive_unanswerable: list[tuple[str, str]] = []
    labeled_images = sorted(label_dir.glob("*.txt"))
    assert labeled_images, "O split independente precisa conter rótulos YOLO."

    for label_path in labeled_images:
        matches = list(image_dir.glob(f"{label_path.stem}.*"))
        assert len(matches) == 1, "Cada rótulo do split precisa ter exatamente uma imagem."
        image = Image.open(matches[0]).convert("RGB")
        width, height = image.size
        options: list[Box] = []
        responses: list[Box] = []
        for line in label_path.read_text(encoding="utf-8").splitlines():
            values = line.split()
            assert len(values) == 5, "Rótulos de avaliação devem seguir o formato YOLO XYWH."
            class_id, center_x, center_y, box_width, box_height = map(float, values)
            box = Box(
                (center_x - box_width / 2) * width,
                (center_y - box_height / 2) * height,
                (center_x + box_width / 2) * width,
                (center_y + box_height / 2) * height,
                1.0,
            )
            (options if int(class_id) == 0 else responses).append(box)
        options.sort(key=lambda box: box.center_y)
        if len(options) < 2:
            skipped_unusable_labels += 1
            continue
        expected_index = _ground_truth_response_row(options, responses)
        expected = chr(ord("A") + expected_index) if expected_index is not None else None

        question = QuestionToRead(1, len(options))
        start = perf_counter()
        detections = answer_reader._predict(answer_reader.answer_model, image, OPTION_IMAGE_SIZE)
        predicted_options = sorted(detections.get("option", ()), key=lambda box: box.center_y)
        if answer_reader._has_separated_vertical_options(predicted_options, len(options)):
            yolo_suggestion = answer_reader._suggest_option(
                question,
                predicted_options,
                detections.get("response", ()),
                image,
                answer_reader.letter_recognizer.recognize,
            )
            suggestion = (
                yolo_suggestion
                if yolo_suggestion.read_option is not None
                else answer_reader._suggest_from_image(question, image, tuple(predicted_options))
            )
        else:
            suggestion = answer_reader._suggest_from_image(question, image)
        latencies.append(perf_counter() - start)
        if expected is None:
            if suggestion.read_option is None:
                reviewed += 1
                reason = suggestion.uncertainty_reason or "Sem motivo informado"
                review_reasons[reason] = review_reasons.get(reason, 0) + 1
            else:
                wrong_suggestions += 1
                false_positive_suggestions += 1
                false_positive_unanswerable.append((label_path.name, suggestion.read_option))
        else:
            answerable += 1
            if suggestion.read_option == expected:
                correct_suggestions += 1
            elif suggestion.read_option is None:
                reviewed += 1
                reason = suggestion.uncertainty_reason or "Sem motivo informado"
                review_reasons[reason] = review_reasons.get(reason, 0) + 1
            else:
                wrong_suggestions += 1
                wrong_answerable_suggestions += 1

    total = len(labeled_images)
    coverage_rate = (correct_suggestions + wrong_answerable_suggestions) / max(1, answerable)
    suggestion_precision = correct_suggestions / max(
        1, correct_suggestions + wrong_suggestions
    )
    report = {
        "labeled_questions": total,
        "evaluated_questions": total - skipped_unusable_labels,
        "skipped_unusable_labels": skipped_unusable_labels,
        "answerable_questions": answerable,
        "suggested_questions": correct_suggestions + wrong_suggestions,
        "correct_suggestions": correct_suggestions,
        "wrong_suggestions": wrong_suggestions,
        "false_positive_suggestions": false_positive_suggestions,
        "coverage_of_legible_marks": round(coverage_rate, 4),
        "suggestion_precision": round(suggestion_precision, 4),
        "manual_read_rate": round(reviewed / max(1, total - skipped_unusable_labels), 4),
        "review_reasons": review_reasons,
        "false_positive_unanswerable": false_positive_unanswerable[:10],
        "mean_latency_seconds": round(mean(latencies), 3),
        "p95_latency_seconds": round(float(np.percentile(latencies, 95)), 3),
    }
    print(f"Independent CPU full answer reading {split} split: {report}")
    assert coverage_rate >= 0.85, "A cobertura de marcações legíveis deve ser de pelo menos 85%."
    assert suggestion_precision >= 0.98, "A precisão de todas as sugestões deve ser de pelo menos 98%."

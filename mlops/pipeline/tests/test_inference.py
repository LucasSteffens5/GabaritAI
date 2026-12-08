from __future__ import annotations

import sys
from dataclasses import dataclass
from types import SimpleNamespace

from gabaritai_ml.inference import QuestionToRead, YoloAnswerReader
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

    def predict(self, **_options: object) -> list[FakeResult]:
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

    def __init__(self, text: str = "B)", confidence: float = 0.95):
        self.text = text
        self.confidence = confidence
        self.received_sizes: list[tuple[int, int]] = []

    def recognize(self, image: Image.Image) -> Recognition:
        self.received_sizes.append(image.size)
        return Recognition(self.text, self.confidence)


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
    letter_recognizer = FakeLetterRecognizer(ocr_text, ocr_confidence)
    return YoloAnswerReader(
        question_path,
        answer_path,
        model_factory=factory,
        letter_recognizer=letter_recognizer,
    )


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

    answers = answer_reader.read(image_bytes(), (QuestionToRead(1, 4),))

    assert answers[0].read_option == "B"
    assert answers[0].confidence == 0.88
    assert answers[0].is_uncertain is True
    assert "Confirme" in answers[0].uncertainty_reason


def test_ocr_letter_is_used_instead_of_the_vertical_option_index(tmp_path) -> None:
    detections = [*four_options(), (1, [100, 105, 150, 125], 0.88)]
    answer_reader = reader(tmp_path, detections, ocr_text="D) texto da alternativa")

    answers = answer_reader.read(image_bytes(), (QuestionToRead(1, 4),))

    assert answers[0].read_option == "D"
    assert answers[0].confidence == 0.88
    assert "OCR" in answers[0].uncertainty_reason


def test_ocr_receives_only_the_printed_letter_region(tmp_path) -> None:
    detections = [*four_options(), (1, [100, 105, 150, 125], 0.88)]
    answer_reader = reader(tmp_path, detections)

    answer_reader.read(image_bytes(), (QuestionToRead(1, 4),))

    recognizer = answer_reader.letter_recognizer
    assert isinstance(recognizer, FakeLetterRecognizer)
    assert len(recognizer.received_sizes) == 1
    crop_width, crop_height = recognizer.received_sizes[0]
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
    assert "branco" in answers[0].uncertainty_reason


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
    assert "mais de uma" in answers[0].uncertainty_reason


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

    answers = answer_reader.read(image_bytes(), (QuestionToRead(1, 4), QuestionToRead(2, 4)))

    assert [answer.read_option for answer in answers] == [None, None]
    assert all(answer.is_uncertain for answer in answers)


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

from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from gabaritai.config import Settings
from gabaritai.schemas import ApiError
from gabaritai.services import (
    AnswerReadResult,
    InvalidInferenceResult,
    LocalImageStorage,
    QualityGateResult,
    QuestionInputContract,
    ReadAnswer,
    validate_answer_result,
    validate_image,
    validate_quality_result,
)


def test_quality_gate_concurrency_defaults_to_one_and_requires_positive_value() -> None:
    assert Settings().quality_gate_max_concurrency == 1
    with pytest.raises(ValueError):
        Settings(quality_gate_max_concurrency=0)


def test_image_validation_uses_decoded_content_and_limits() -> None:
    buffer = BytesIO()
    Image.new("RGB", (32, 32), "white").save(buffer, format="PNG")
    content = buffer.getvalue()
    settings = Settings(max_upload_bytes=10_000, max_image_pixels=1024)
    assert validate_image(content, "image/png", settings) == "image/png"
    with pytest.raises(ApiError) as error:
        validate_image(content, "image/jpeg", settings)
    assert error.value.status_code == 415
    with pytest.raises(ApiError) as error:
        validate_image(content, "image/png", Settings(max_upload_bytes=4, max_image_pixels=1024))
    assert error.value.status_code == 413
    with pytest.raises(ApiError) as error:
        validate_image(
            content, "image/png", Settings(max_upload_bytes=10_000, max_image_pixels=1023)
        )
    assert error.value.status_code == 422

    padded = content + bytes(20)
    assert (
        validate_image(
            padded,
            "image/png",
            Settings(max_upload_bytes=len(padded), max_image_pixels=1024),
        )
        == "image/png"
    )
    with pytest.raises(ApiError) as error:
        validate_image(
            padded,
            "image/png",
            Settings(max_upload_bytes=len(padded) - 1, max_image_pixels=1024),
        )
    assert error.value.status_code == 413

    jpeg_buffer = BytesIO()
    Image.new("RGB", (32, 32), "white").save(jpeg_buffer, format="JPEG")
    assert validate_image(jpeg_buffer.getvalue(), "image/jpeg", settings) == "image/jpeg"
    with pytest.raises(ApiError) as error:
        validate_image(b"not an image", "image/png", settings)
    assert error.value.status_code == 422


def test_image_validation_rejects_animated_png() -> None:
    buffer = BytesIO()
    frame = Image.new("RGB", (8, 8), "white")
    frame.save(
        buffer, format="PNG", save_all=True, append_images=[Image.new("RGB", (8, 8), "black")]
    )
    with pytest.raises(ApiError) as error:
        validate_image(
            buffer.getvalue(),
            "image/png",
            Settings(max_upload_bytes=10_000, max_image_pixels=1024),
        )
    assert error.value.status_code == 422


def test_local_storage_rejects_path_traversal(tmp_path: Path) -> None:
    storage = LocalImageStorage(tmp_path / "images")
    with pytest.raises(ApiError) as error:
        storage.open("../secret.png")
    assert error.value.status_code == 404


def test_local_storage_rejects_symlink_escape(tmp_path: Path) -> None:
    root = tmp_path / "images"
    storage = LocalImageStorage(root)
    outside = tmp_path / "secret.png"
    outside.write_bytes(b"private")
    (root / "link.png").symlink_to(outside)

    with pytest.raises(ApiError) as error:
        storage.open("link.png")
    assert error.value.status_code == 404


def test_local_storage_removes_temporary_file_after_write_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "images"
    storage = LocalImageStorage(root)

    def fail_temporary_write(path: Path, _content: bytes) -> int:
        if path.suffix == ".tmp":
            raise OSError("synthetic disk failure")
        return original_write_bytes(path, _content)

    original_write_bytes = Path.write_bytes
    monkeypatch.setattr(Path, "write_bytes", fail_temporary_write)
    with pytest.raises(OSError, match="synthetic disk failure"):
        storage.save(b"image", "image/png")

    assert list(root.iterdir()) == []


def test_inference_contract_validates_reasons_options_and_confidence() -> None:
    approved = QualityGateResult("1", "stub", "APPROVED", (), {})
    assert validate_quality_result(approved) is approved
    with pytest.raises(InvalidInferenceResult):
        validate_quality_result(QualityGateResult("1", "stub", "REJECTED", (), {}))

    questions = [QuestionInputContract(question_number=1, options_count=4)]
    valid = AnswerReadResult("1", "stub", {}, (ReadAnswer(1, "A", 0.8, False, None),))
    assert validate_answer_result(valid, questions) is valid
    invalid = AnswerReadResult(
        "1", "stub", {}, (ReadAnswer(1, "Z", float("nan"), True, "ambiguous"),)
    )
    with pytest.raises(InvalidInferenceResult):
        validate_answer_result(invalid, questions)

    for confidence in (-0.01, 1.01, float("inf")):
        out_of_range = AnswerReadResult(
            "1", "stub", {}, (ReadAnswer(1, "A", confidence, False, None),)
        )
        with pytest.raises(InvalidInferenceResult):
            validate_answer_result(out_of_range, questions)

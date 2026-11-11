import pytest

from gabaritai.services import (
    ImageInput,
    InvalidInferenceResult,
    QualityGateResult,
    StubImageQualityGate,
    validate_quality_result,
)


@pytest.mark.parametrize(
    ("filename", "expected_status", "expected_reasons"),
    [
        ("foto.jpg", "APPROVED", ()),
        ("[bad_angle].jpg", "REJECTED", ("BAD_ANGLE",)),
        ("[too_dark].png", "REJECTED", ("TOO_DARK",)),
        ("[cropped].png", "REJECTED", ("CROPPED",)),
        ("[damaged_or_blurry].png", "REJECTED", ("DAMAGED_OR_BLURRY",)),
        (
            "[cropped][too_dark][bad_angle][bad_angle].png",
            "REJECTED",
            ("BAD_ANGLE", "TOO_DARK", "CROPPED"),
        ),
        ("folder/[too_dark].jpg", "REJECTED", ("TOO_DARK",)),
    ],
)
def test_stub_quality_gate_uses_base_filename_markers(
    filename: str, expected_status: str, expected_reasons: tuple[str, ...]
) -> None:
    result = StubImageQualityGate().evaluate(ImageInput(b"image", "image/png", "1", filename))

    assert result.status == expected_status
    assert result.failure_reasons == expected_reasons
    assert result.model_version == "stub-1"


def test_stub_quality_gate_approves_when_filename_is_missing() -> None:
    result = StubImageQualityGate().evaluate(ImageInput(b"image", "image/png", "1"))

    assert result.status == "APPROVED"
    assert result.failure_reasons == ()


def test_quality_gate_contract_rejects_duplicate_failure_reasons() -> None:
    result = QualityGateResult(
        contract_version="1",
        model_version="stub-1",
        status="REJECTED",
        failure_reasons=("TOO_DARK", "TOO_DARK"),
        parameters={},
    )

    with pytest.raises(InvalidInferenceResult):
        validate_quality_result(result)

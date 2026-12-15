import pytest

from app.domain.quality import can_approve_photo, clean_approval_details, validate_image_version


def test_only_a_refused_photo_without_prior_approval_can_be_approved():
    assert can_approve_photo(status="recusado", approval=None)
    assert not can_approve_photo(status="na_fila", approval=None)
    assert not can_approve_photo(status="recusado", approval={"responsible": "Ana"})


def test_approval_details_are_trimmed_and_require_minimum_lengths():
    assert clean_approval_details(" Ana ", " Foto conferida ") == ("Ana", "Foto conferida")
    with pytest.raises(ValueError, match="responsável"):
        clean_approval_details(" ", "Foto conferida")
    with pytest.raises(ValueError, match="justificativa"):
        clean_approval_details("Ana", "  curta  ")


def test_old_photo_version_cannot_be_approved():
    validate_image_version(current=2, requested=2)
    with pytest.raises(ValueError, match="substituída"):
        validate_image_version(current=2, requested=1)

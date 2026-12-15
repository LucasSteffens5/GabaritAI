import pytest

from app.domain.exams import validate_unique_printed_numbers


def test_duplicate_printed_question_numbers_are_rejected():
    with pytest.raises(ValueError, match="únicos"):
        validate_unique_printed_numbers([1, 2, 1])

from decimal import Decimal

import pytest

from app.domain.grading import AUTOMATION_THRESHOLD, calculate_grade, is_automatic_answer
from app.domain.results import finalize_answers


@pytest.mark.parametrize(
    ("correct", "total", "expected"),
    [
        (2, 3, Decimal("6.67")),
        (1, 16, Decimal("0.63")),
        (1, 4, Decimal("2.50")),
        (0, 10, Decimal("0.00")),
        (10, 10, Decimal("10.00")),
    ],
)
def test_grade_uses_two_decimal_half_up_rounding(correct, total, expected):
    assert calculate_grade(correct, total) == expected


def test_automatic_answer_requires_every_independent_condition():
    assert AUTOMATION_THRESHOLD == 0.70
    assert is_automatic_answer(
        confidence=0.85,
        question_linked=True,
        options_complete=True,
        exactly_one_mark=True,
        has_doubt=False,
    )
    assert not is_automatic_answer(
        confidence=0.95,
        question_linked=True,
        options_complete=True,
        exactly_one_mark=True,
        has_doubt=True,
    )


@pytest.mark.parametrize(
    ("threshold", "confidence", "expected"),
    [
        (0.60, 0.70, True),
        (0.75, 0.70, False),
        (0.75, 0.75, True),
        (0.85, 0.84, False),
        (0.85, 0.85, True),
    ],
)
def test_automatic_answer_uses_the_configured_threshold(threshold, confidence, expected):
    assert is_automatic_answer(
        confidence=confidence,
        question_linked=True,
        options_complete=True,
        exactly_one_mark=True,
        has_doubt=False,
        automation_threshold=threshold,
    ) is expected


def test_finalized_answers_include_per_question_result_without_mutating_reader_data():
    reader_answers = [
        {"expected_number": 70, "final_answer": "D", "status": "automatic"},
        {"expected_number": 71, "final_answer": "A", "status": "human"},
    ]
    questions = [
        {"printed_number": 70, "correct_answer": "D"},
        {"printed_number": 71, "correct_answer": "B"},
    ]

    finalized, correct_count = finalize_answers(reader_answers, questions)

    assert correct_count == 1
    assert finalized[0]["result"] == "correct"
    assert finalized[1]["result"] == "incorrect"
    assert reader_answers[0].get("correct_answer") is None

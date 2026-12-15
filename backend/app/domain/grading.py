from decimal import Decimal, ROUND_HALF_UP

from app.settings import AUTOMATION_THRESHOLD


def calculate_grade(correct_answers: int, total_questions: int) -> Decimal:
    if total_questions <= 0:
        raise ValueError("A prova precisa ter ao menos uma questão.")
    if correct_answers < 0 or correct_answers > total_questions:
        raise ValueError("A quantidade de acertos não é válida.")
    grade = Decimal(10) * Decimal(correct_answers) / Decimal(total_questions)
    return grade.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def is_automatic_answer(
    *,
    confidence: float,
    question_linked: bool,
    options_complete: bool,
    exactly_one_mark: bool,
    has_doubt: bool,
    automation_threshold: float = AUTOMATION_THRESHOLD,
) -> bool:
    return (
        confidence >= automation_threshold
        and question_linked
        and options_complete
        and exactly_one_mark
        and not has_doubt
    )

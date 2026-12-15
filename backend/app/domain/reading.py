from app.domain.grading import is_automatic_answer
from app.settings import AUTOMATION_THRESHOLD

LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def assess_question(
    *,
    expected_number: int,
    detected_number: int | None,
    expected_option_count: int,
    option_confidences: list[float],
    marked_positions: list[int],
    link_confidence: float,
) -> dict:
    base = {
        "expected_number": expected_number,
        "detected_number": detected_number,
        "option_count": len(option_confidences),
        "marked_positions": marked_positions,
        "candidate": None,
        "confidence": 0.0,
        "status": "answer_review",
        "reason": None,
    }
    if detected_number != expected_number:
        base["status"] = "link_review"
        base["reason"] = "Não foi possível confirmar o número impresso da questão."
        return base
    if len(option_confidences) != expected_option_count:
        base["reason"] = "A quantidade de alternativas detectada não corresponde ao cadastro."
        return base
    if any(position < 1 or position > expected_option_count for position in marked_positions):
        base["reason"] = "Foi detectada uma marca fora das alternativas cadastradas."
        return base
    if len(marked_positions) != 1:
        base["reason"] = (
            "Nenhuma marca detectada. Confirme se a resposta está em branco."
            if not marked_positions
            else "Mais de uma marca detectada."
        )
        return base

    position = marked_positions[0]
    confidence = min(option_confidences[position - 1], link_confidence)
    base["candidate"] = LETTERS[position - 1]
    base["confidence"] = confidence
    if is_automatic_answer(
        confidence=confidence,
        question_linked=True,
        options_complete=True,
        exactly_one_mark=True,
        has_doubt=False,
    ):
        base["status"] = "automatic"
        base["reason"] = None
    else:
        threshold_percent = f"{AUTOMATION_THRESHOLD * 100:.2f}".rstrip("0").rstrip(".").replace(".", ",")
        base["reason"] = f"A confiança está abaixo do limite experimental de {threshold_percent}%."
    return base

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

import gabaritai.main as main
from gabaritai.database import get_session
from gabaritai.grading import GradingEngineService, GradingQuestion, StubGradingEngine, _final_grade
from gabaritai.models import Submission
from gabaritai.schemas import GradingResult


def published_exam(client: TestClient, total_questions: int = 10) -> str:
    exam = client.post(
        "/api/v1/exams",
        json={"title": "Prova de correção", "total_questions": total_questions},
    ).json()
    exam_id = exam["id"]
    questions = [
        {"question_number": number, "answer_key": "B"} for number in range(1, total_questions + 1)
    ]
    assert (
        client.put(f"/api/v1/exams/{exam_id}/questions", json={"questions": questions}).status_code
        == 200
    )
    assert client.post(f"/api/v1/exams/{exam_id}/publish").status_code == 200
    return exam_id


def upload_photo(client: TestClient, exam_id: str, png_bytes: bytes) -> str:
    response = client.post(
        f"/api/v1/exams/{exam_id}/submissions/batch",
        files=[
            ("images", ("answer.png", png_bytes, "image/png")),
            ("student_identifiers", (None, "aluno-1")),
        ],
    )
    assert response.status_code == 200
    return response.json()["items"][0]["submission"]["id"]


def test_grade_batch_builds_queue_and_resolves_submission(
    client: TestClient, png_bytes: bytes
) -> None:
    exam_id = published_exam(client)
    submission_id = upload_photo(client, exam_id, png_bytes)

    graded = client.post(f"/api/v1/exams/{exam_id}/grade-batch")

    assert graded.status_code == 200
    payload = graded.json()
    assert payload["processed_count"] == 1
    assert payload["graded_count"] + payload["needs_review_count"] == 1
    queue = client.get(f"/api/v1/exams/{exam_id}/review-queue")
    assert queue.status_code == 200
    assert queue.json()["pending_question_count"] > 0
    item = next(item for item in queue.json()["items"] if item["submission_id"] == submission_id)
    question = item["questions"][0]
    assert question["confidence"] < 0.70
    assert question["uncertainty_reason"] in {
        "Dupla marcação detectada",
        "Marcação muito fraca/rasura",
    }
    assert item["image_url"] == f"/api/v1/submissions/{submission_id}/image"

    resolved = client.patch(
        f"/api/v1/submissions/{submission_id}/answers/{question['question_number']}/resolve",
        json={"decision": "B"},
    )

    assert resolved.status_code == 200
    answer = next(
        answer
        for answer in resolved.json()["answers"]
        if answer["question_number"] == question["question_number"]
    )
    assert answer["manual_override"] == "B"
    assert answer["is_correct"] is True


def test_grade_batch_rejects_a_draft_exam(client: TestClient) -> None:
    exam = client.post(
        "/api/v1/exams",
        json={"title": "Prova em rascunho", "total_questions": 1},
    ).json()

    response = client.post(f"/api/v1/exams/{exam['id']}/grade-batch")

    assert response.status_code == 409
    assert response.json()["code"] == "STATE_CONFLICT"


def test_grade_batch_retry_does_not_create_duplicate_answers(
    client: TestClient, png_bytes: bytes, dark_png_bytes: bytes
) -> None:
    exam_id = published_exam(client, 2)
    uploaded = client.post(
        f"/api/v1/exams/{exam_id}/submissions/batch",
        files=[
            ("images", ("approved.png", png_bytes, "image/png")),
            ("images", ("rejected.png", dark_png_bytes, "image/png")),
            ("student_identifiers", (None, "aluno-aprovado")),
            ("student_identifiers", (None, "aluno-reprovado")),
        ],
    )
    assert uploaded.status_code == 200
    approved, rejected = uploaded.json()["items"]
    assert approved["submission"]["quality_gate_status"] == "APPROVED"
    assert rejected["submission"]["quality_gate_status"] == "REJECTED"

    first = client.post(f"/api/v1/exams/{exam_id}/grade-batch").json()
    second = client.post(f"/api/v1/exams/{exam_id}/grade-batch").json()

    assert first["processed_count"] == 1
    assert first["graded_count"] + first["needs_review_count"] == 1
    assert second["processed_count"] == 0
    assert second["graded_count"] == 0
    assert second["needs_review_count"] == 0
    rejected_detail = client.get(f"/api/v1/submissions/{rejected['submission']['id']}").json()
    assert rejected_detail["grading_status"] == "PENDING_AI"
    assert rejected_detail["answers"] == []


def test_resolving_answer_rejects_changed_decision(client: TestClient, png_bytes: bytes) -> None:
    exam_id = published_exam(client)
    submission_id = upload_photo(client, exam_id, png_bytes)
    client.post(f"/api/v1/exams/{exam_id}/grade-batch")
    queue = client.get(f"/api/v1/exams/{exam_id}/review-queue").json()
    item = next(item for item in queue["items"] if item["submission_id"] == submission_id)
    question = item["questions"][0]

    first = client.patch(
        f"/api/v1/submissions/{submission_id}/answers/{question['question_number']}/resolve",
        json={"decision": "BLANK"},
    )
    repeated = client.patch(
        f"/api/v1/submissions/{submission_id}/answers/{question['question_number']}/resolve",
        json={"decision": "BLANK"},
    )
    changed = client.patch(
        f"/api/v1/submissions/{submission_id}/answers/{question['question_number']}/resolve",
        json={"decision": "ANNULLED"},
    )

    assert first.status_code == 200
    assert repeated.status_code == 200
    assert changed.status_code == 409
    assert repeated.json()["grading_status"] == "NEEDS_REVIEW"

    for pending_item in queue["items"]:
        for pending_question in pending_item["questions"]:
            if pending_item["submission_id"] == submission_id and pending_question == question:
                continue
            client.patch(
                f"/api/v1/submissions/{pending_item['submission_id']}/answers/"
                f"{pending_question['question_number']}/resolve",
                json={"decision": "ANNULLED"},
            )
    final_detail = client.get(f"/api/v1/submissions/{submission_id}").json()
    assert final_detail["grading_status"] == "GRADED"
    assert final_detail["final_grade"] == 7
    assert {answer["manual_override"] for answer in final_detail["answers"]} >= {
        "BLANK",
        "ANNULLED",
    }


def test_stub_is_deterministic_and_wraps_to_first_option() -> None:
    questions = [
        GradingQuestion(question_number=1, options_count=2, answer_key="B"),
        GradingQuestion(question_number=2, options_count=26, answer_key="Z"),
    ]

    first = StubGradingEngine().grade("00000000-0000-4000-8000-000000000000", questions)
    second = StubGradingEngine().grade("00000000-0000-4000-8000-000000000000", questions)

    assert first == second
    assert [(item.read_option, item.confidence) for item in first] == [("A", 0.60), ("A", 0.90)]


def test_final_grade_uses_half_up_decimal_rounding() -> None:
    assert _final_grade([True, *([False] * 15)], 16) == Decimal("0.63")


@pytest.mark.parametrize(("confidence", "needs_review"), [(0.69, True), (0.70, False)])
def test_confidence_threshold_boundary(
    client: TestClient, png_bytes: bytes, confidence: float, needs_review: bool
) -> None:
    exam_id = published_exam(client, 2)
    upload_photo(client, exam_id, png_bytes)

    class ThresholdEngine:
        def grade(
            self, submission_id: str, questions: list[GradingQuestion]
        ) -> list[GradingResult]:
            del submission_id
            return [
                GradingResult(
                    question_number=question.question_number,
                    read_option="B",
                    confidence=confidence,
                    uncertainty_reason="Leitura ambígua" if needs_review else None,
                )
                for question in questions
            ]

    client.app.dependency_overrides[main.get_grading_service] = lambda: GradingEngineService(
        ThresholdEngine()
    )

    response = client.post(f"/api/v1/exams/{exam_id}/grade-batch")

    assert response.status_code == 200
    assert response.json()["graded_count"] == (0 if needs_review else 1)
    assert response.json()["needs_review_count"] == (1 if needs_review else 0)
    assert response.json()["pending_question_count"] == (2 if needs_review else 0)


def test_review_queue_priority_ties_and_custom_options(
    client: TestClient, png_bytes: bytes
) -> None:
    exam = client.post(
        "/api/v1/exams",
        json={"title": "Fila prioritária", "total_questions": 4},
    ).json()
    exam_id = exam["id"]
    questions = [
        {
            "question_number": number,
            "options_count": 2 if number == 1 else 4,
            "answer_key": "B",
        }
        for number in range(1, 5)
    ]
    assert (
        client.put(f"/api/v1/exams/{exam_id}/questions", json={"questions": questions}).status_code
        == 200
    )
    assert client.post(f"/api/v1/exams/{exam_id}/publish").status_code == 200
    uploaded = client.post(
        f"/api/v1/exams/{exam_id}/submissions/batch",
        files=[
            ("images", (f"answer-{number}.png", png_bytes, "image/png")) for number in range(1, 4)
        ]
        + [("student_identifiers", (None, f"aluno-{number}")) for number in range(1, 4)],
    )
    assert uploaded.status_code == 200
    submission_ids = [item["submission"]["id"] for item in uploaded.json()["items"]]
    confidence_by_submission = {
        submission_ids[0]: {1: 0.60},
        submission_ids[1]: {1: 0.40, 2: 0.60},
        submission_ids[2]: {1: 0.40, 2: 0.40},
    }

    class QueueEngine:
        def grade(
            self, submission_id: str, grading_questions: list[GradingQuestion]
        ) -> list[GradingResult]:
            return [
                GradingResult(
                    question_number=question.question_number,
                    read_option=question.answer_key,
                    confidence=confidence_by_submission[submission_id].get(
                        question.question_number, 0.95
                    ),
                    uncertainty_reason=(
                        "Leitura ambígua"
                        if confidence_by_submission[submission_id].get(
                            question.question_number, 0.95
                        )
                        < 0.70
                        else None
                    ),
                )
                for question in grading_questions
            ]

    client.app.dependency_overrides[main.get_grading_service] = lambda: GradingEngineService(
        QueueEngine()
    )
    assert client.post(f"/api/v1/exams/{exam_id}/grade-batch").status_code == 200

    session_generator = client.app.dependency_overrides[get_session]()
    session = next(session_generator)
    try:
        for submission in session.scalars(select(Submission).where(Submission.exam_id == exam_id)):
            submission.created_at = datetime(2026, 1, 1, tzinfo=UTC)
        session.commit()
    finally:
        session_generator.close()

    queue = client.get(f"/api/v1/exams/{exam_id}/review-queue").json()
    expected_order = sorted(
        submission_ids,
        key=lambda submission_id: (
            min(confidence_by_submission[submission_id].values()),
            submission_id,
        ),
    )

    assert queue["pending_submission_count"] == 3
    assert queue["pending_question_count"] == 5
    assert [item["submission_id"] for item in queue["items"]] == expected_order
    assert [question["question_number"] for question in queue["items"][0]["questions"]] == [1, 2]
    assert queue["items"][0]["questions"][0]["valid_options"] == ["A", "B"]
    assert queue["items"][0]["image_url"] == (f"/api/v1/submissions/{expected_order[0]}/image")


def test_invalid_stub_result_rolls_back_entire_submission(
    client: TestClient, png_bytes: bytes
) -> None:
    exam_id = published_exam(client, 2)
    uploaded = client.post(
        f"/api/v1/exams/{exam_id}/submissions/batch",
        files=[
            ("images", ("answer-1.png", png_bytes, "image/png")),
            ("images", ("answer-2.png", png_bytes, "image/png")),
            ("student_identifiers", (None, "aluno-1")),
            ("student_identifiers", (None, "aluno-2")),
        ],
    )
    assert uploaded.status_code == 200

    class IncompleteEngine:
        calls = 0

        def grade(
            self, submission_id: str, questions: list[GradingQuestion]
        ) -> list[GradingResult]:
            del submission_id
            self.calls += 1
            if self.calls == 2:
                return []
            return [
                GradingResult(
                    question_number=question.question_number,
                    read_option="B",
                    confidence=0.9,
                    uncertainty_reason=None,
                )
                for question in questions
            ]

    client.app.dependency_overrides[main.get_grading_service] = lambda: GradingEngineService(
        IncompleteEngine()
    )

    response = client.post(f"/api/v1/exams/{exam_id}/grade-batch")
    submissions = client.get(f"/api/v1/exams/{exam_id}/submissions").json()["items"]

    assert response.status_code == 503
    assert len(submissions) == 2
    for summary in submissions:
        submission = client.get(f"/api/v1/submissions/{summary['id']}").json()
        assert submission["answers"] == []
        assert submission["grading_status"] == "PENDING_AI"

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import gabaritai.main as main
from gabaritai.database import get_session
from gabaritai.grading import GradingEngineService, GradingQuestion, _final_grade
from gabaritai.models import GradingJob, Submission
from gabaritai.schemas import GradingResult
from gabaritai.worker import recover_interrupted_jobs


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


def finish_job(client: TestClient, exam_id: str, response, process_grading_jobs) -> dict:
    assert response.status_code == 202
    process_grading_jobs()
    job_id = response.json()["id"]
    return client.get(f"/api/v1/exams/{exam_id}/grading-jobs/{job_id}").json()


def test_grade_batch_builds_queue_and_resolves_submission(
    client: TestClient, png_bytes: bytes, process_grading_jobs
) -> None:
    exam_id = published_exam(client)
    submission_id = upload_photo(client, exam_id, png_bytes)

    response = client.post(f"/api/v1/exams/{exam_id}/grade-batch")
    graded = finish_job(client, exam_id, response, process_grading_jobs)

    assert graded["status"] == "COMPLETED"
    payload = graded
    assert payload["processed_count"] == 1
    assert payload["graded_count"] + payload["needs_review_count"] == 1
    queue = client.get(f"/api/v1/exams/{exam_id}/review-queue")
    assert queue.status_code == 200
    assert queue.json()["pending_question_count"] > 0
    item = next(item for item in queue.json()["items"] if item["submission_id"] == submission_id)
    question = item["questions"][0]
    assert question["confidence"] < 0.70
    assert question["uncertainty_reason"] == "Confirme a sugestão na foto."
    assert question["suggestion_source"] == "yolo_boxes"
    assert question["ocr_was_run"] is True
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


def test_grading_request_is_persistent_and_reused_while_active(
    client: TestClient, process_grading_jobs
) -> None:
    exam_id = published_exam(client, 1)

    first = client.post(f"/api/v1/exams/{exam_id}/grade-batch")
    second = client.post(f"/api/v1/exams/{exam_id}/grade-batch")

    assert first.status_code == 202
    assert first.json()["status"] == "QUEUED"
    assert second.json()["id"] == first.json()["id"]
    process_grading_jobs()
    status = client.get(f"/api/v1/exams/{exam_id}/grading-jobs/{first.json()['id']}")
    assert status.status_code == 200
    assert status.json()["status"] == "COMPLETED"
    assert status.json()["processed_count"] == 0


def test_worker_restart_requeues_interrupted_job(
    client: TestClient,
    testing_sessions: sessionmaker[Session],
) -> None:
    exam_id = published_exam(client, 1)
    response = client.post(f"/api/v1/exams/{exam_id}/grade-batch")
    job_id = response.json()["id"]
    with testing_sessions.begin() as session:
        job = session.get(GradingJob, job_id)
        assert job is not None
        job.status = "RUNNING"
        job.processed_count = 2

    recover_interrupted_jobs(testing_sessions)

    with testing_sessions() as session:
        recovered = session.get(GradingJob, job_id)
        assert recovered is not None
        assert recovered.status == "QUEUED"
        assert recovered.processed_count == 2


def test_grade_batch_retry_does_not_create_duplicate_answers(
    client: TestClient, png_bytes: bytes, dark_png_bytes: bytes, process_grading_jobs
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

    first_response = client.post(f"/api/v1/exams/{exam_id}/grade-batch")
    first = finish_job(client, exam_id, first_response, process_grading_jobs)
    second_response = client.post(f"/api/v1/exams/{exam_id}/grade-batch")
    second = finish_job(client, exam_id, second_response, process_grading_jobs)

    assert first["status"] == "COMPLETED"
    assert first["processed_count"] == 1
    assert first["graded_count"] + first["needs_review_count"] == 1
    assert second["processed_count"] == 0
    assert second["graded_count"] == 0
    assert second["needs_review_count"] == 0
    rejected_detail = client.get(f"/api/v1/submissions/{rejected['submission']['id']}").json()
    assert rejected_detail["grading_status"] == "PENDING_AI"
    assert rejected_detail["answers"] == []


def test_resolving_answer_rejects_changed_decision(
    client: TestClient, png_bytes: bytes, process_grading_jobs
) -> None:
    exam_id = published_exam(client)
    submission_id = upload_photo(client, exam_id, png_bytes)
    response = client.post(f"/api/v1/exams/{exam_id}/grade-batch")
    finish_job(client, exam_id, response, process_grading_jobs)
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
    assert final_detail["final_grade"] == 0
    assert {answer["manual_override"] for answer in final_detail["answers"]} >= {
        "BLANK",
        "ANNULLED",
    }


def test_grading_records_checkpoint_provenance_and_requires_confirmation(
    client: TestClient, png_bytes: bytes, process_grading_jobs
) -> None:
    exam_id = published_exam(client, 1)
    upload_photo(client, exam_id, png_bytes)

    response = client.post(f"/api/v1/exams/{exam_id}/grade-batch")

    assert finish_job(client, exam_id, response, process_grading_jobs)["status"] == "COMPLETED"
    queue = client.get(f"/api/v1/exams/{exam_id}/review-queue").json()
    question = queue["items"][0]["questions"][0]
    assert question["read_option"] == "B"
    assert question["uncertainty_reason"] == "Confirme a sugestão na foto."
    assert question["suggestion_source"] == "yolo_boxes"
    assert question["ocr_was_run"] is True
    submission = client.get(f"/api/v1/submissions/{queue['items'][0]['submission_id']}").json()
    assert submission["answers"][0]["model_version"] == "test-checkpoints"
    assert submission["answers"][0]["suggestion_source"] == "yolo_boxes"
    assert submission["answers"][0]["ocr_was_run"] is True
    assert submission["grading_status"] == "NEEDS_REVIEW"


def test_final_grade_uses_half_up_decimal_rounding() -> None:
    assert _final_grade([True, *([False] * 15)], 16) == Decimal("0.63")


@pytest.mark.parametrize("confidence", [0.69, 0.70, 0.95])
def test_all_suggestions_require_human_confirmation_regardless_of_confidence(
    client: TestClient,
    png_bytes: bytes,
    confidence: float,
    process_grading_jobs,
) -> None:
    exam_id = published_exam(client, 2)
    upload_photo(client, exam_id, png_bytes)

    class ThresholdEngine:
        def grade(self, image_key: str, questions: list[GradingQuestion]) -> list[GradingResult]:
            del image_key
            return [
                GradingResult(
                    question_number=question.question_number,
                    read_option="B",
                    confidence=confidence,
                    is_uncertain=False,
                    uncertainty_reason=None,
                    model_version="test-checkpoints",
                )
                for question in questions
            ]

    client.app.dependency_overrides[main.get_grading_service] = lambda: GradingEngineService(
        ThresholdEngine()
    )

    response = client.post(f"/api/v1/exams/{exam_id}/grade-batch")
    job = finish_job(client, exam_id, response, process_grading_jobs)

    assert job["graded_count"] == 0
    assert job["needs_review_count"] == 1
    assert job["pending_question_count"] == 2
    submission = client.get(f"/api/v1/exams/{exam_id}/submissions").json()["items"][0]
    assert submission["grading_status"] == "NEEDS_REVIEW"
    assert submission["final_grade"] is None


def test_review_queue_priority_ties_and_custom_options(
    client: TestClient,
    png_bytes: bytes,
    process_grading_jobs,
    testing_sessions: sessionmaker[Session],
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
    with testing_sessions() as session:
        submission_by_image_key = {
            submission.image_key: submission.id
            for submission in session.scalars(
                select(Submission).where(Submission.exam_id == exam_id)
            )
        }

    class QueueEngine:
        def grade(
            self, image_key: str, grading_questions: list[GradingQuestion]
        ) -> list[GradingResult]:
            submission_id = submission_by_image_key[image_key]
            results = []
            for question in grading_questions:
                confidence = confidence_by_submission[submission_id].get(
                    question.question_number, 0.95
                )
                uncertain = confidence < 0.70
                results.append(
                    GradingResult(
                        question_number=question.question_number,
                        read_option="B",
                        confidence=confidence,
                        is_uncertain=uncertain,
                        uncertainty_reason="Leitura ambígua" if uncertain else None,
                        model_version="test-checkpoints",
                    )
                )
            return results

    client.app.dependency_overrides[main.get_grading_service] = lambda: GradingEngineService(
        QueueEngine()
    )
    response = client.post(f"/api/v1/exams/{exam_id}/grade-batch")
    assert finish_job(client, exam_id, response, process_grading_jobs)["status"] == "COMPLETED"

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
    assert queue["pending_question_count"] == 12
    assert [item["submission_id"] for item in queue["items"]] == expected_order
    assert [question["question_number"] for question in queue["items"][0]["questions"]] == [
        1,
        2,
        3,
        4,
    ]
    assert queue["items"][0]["questions"][0]["valid_options"] == ["A", "B"]
    assert queue["items"][0]["image_url"] == (f"/api/v1/submissions/{expected_order[0]}/image")


def test_invalid_inference_preserves_completed_students_and_can_be_retried(
    client: TestClient, png_bytes: bytes, process_grading_jobs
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

        def grade(self, image_key: str, questions: list[GradingQuestion]) -> list[GradingResult]:
            del image_key
            self.calls += 1
            if self.calls == 2:
                return []
            return [
                GradingResult(
                    question_number=question.question_number,
                    read_option="B",
                    confidence=0.9,
                    is_uncertain=True,
                    uncertainty_reason="Confirme na imagem.",
                    model_version="test-checkpoints",
                )
                for question in questions
            ]

    client.app.dependency_overrides[main.get_grading_service] = lambda: GradingEngineService(
        IncompleteEngine()
    )

    response = client.post(f"/api/v1/exams/{exam_id}/grade-batch")
    job = finish_job(client, exam_id, response, process_grading_jobs)
    submissions = client.get(f"/api/v1/exams/{exam_id}/submissions").json()["items"]

    assert job["status"] == "FAILED"
    assert job["processed_count"] == 1
    assert len(submissions) == 2
    states = [client.get(f"/api/v1/submissions/{summary['id']}").json() for summary in submissions]
    assert sorted(item["grading_status"] for item in states) == ["NEEDS_REVIEW", "PENDING_AI"]
    assert sorted(bool(item["answers"]) for item in states) == [False, True]

    retry = client.post(f"/api/v1/exams/{exam_id}/grade-batch")
    retried_job = finish_job(client, exam_id, retry, process_grading_jobs)
    assert retried_job["status"] == "COMPLETED"
    assert retried_job["processed_count"] == 1

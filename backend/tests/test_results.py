from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from gabaritai.models import Submission, SubmissionAnswer


def published_exam(client: TestClient) -> str:
    exam_id = client.post(
        "/api/v1/exams", json={"title": "Resultados", "total_questions": 2}
    ).json()["id"]
    assert (
        client.put(
            f"/api/v1/exams/{exam_id}/questions",
            json={
                "questions": [
                    {"question_number": 1, "answer_key": "A"},
                    {"question_number": 2, "answer_key": "B"},
                ]
            },
        ).status_code
        == 200
    )
    assert client.post(f"/api/v1/exams/{exam_id}/publish").status_code == 200
    return exam_id


def test_results_summary_for_published_exam_without_submissions(client: TestClient) -> None:
    exam_id = published_exam(client)

    response = client.get(f"/api/v1/exams/{exam_id}/results-summary")

    assert response.status_code == 200
    assert response.json() == {
        "total_submissions": 0,
        "graded_count": 0,
        "rejected_count": 0,
        "needs_review_count": 0,
        "average_grade": None,
        "highest_grade": None,
        "lowest_grade": None,
    }


def seed_submission(
    sessions: sessionmaker[Session],
    exam_id: str,
    *,
    identifier: str,
    grading_status: str,
    quality_status: str = "APPROVED",
    grade: Decimal | None = None,
    answers: list[tuple[str | None, str | None, bool | None]] | None = None,
    uncertain_question_numbers: set[int] | None = None,
    created_at: datetime | None = None,
) -> str:
    submission_id = str(uuid4())
    with sessions.begin() as session:
        submission = Submission(
            id=submission_id,
            exam_id=exam_id,
            student_identifier=identifier,
            image_key=f"synthetic/{submission_id}.png",
            quality_gate_status=quality_status,
            quality_failure_reasons=["TOO_DARK"] if quality_status == "REJECTED" else [],
            grading_status=grading_status,
            final_grade=grade,
            created_at=created_at or datetime(2026, 11, 11, tzinfo=UTC),
            updated_at=datetime(2026, 11, 11, tzinfo=UTC),
        )
        session.add(submission)
        for number, (read_option, manual_override, is_correct) in enumerate(answers or [], 1):
            is_uncertain = number in (uncertain_question_numbers or set())
            session.add(
                SubmissionAnswer(
                    id=str(uuid4()),
                    submission_id=submission_id,
                    question_number=number,
                    read_option=read_option,
                    confidence=0.95,
                    is_uncertain=is_uncertain,
                    uncertainty_reason="baixa confiança" if is_uncertain else None,
                    manual_override=manual_override,
                    is_correct=is_correct,
                )
            )
    return submission_id


def test_results_summary_aggregates_persisted_states_and_decimal_grades(
    client: TestClient, testing_sessions: sessionmaker[Session]
) -> None:
    exam_id = published_exam(client)
    seed_submission(
        testing_sessions,
        exam_id,
        identifier="graded-1",
        grading_status="GRADED",
        grade=Decimal("7.25"),
        answers=[("A", None, True), ("A", None, False)],
    )
    seed_submission(
        testing_sessions,
        exam_id,
        identifier="graded-2",
        grading_status="GRADED",
        grade=Decimal("7.26"),
        answers=[("A", None, True), ("B", None, True)],
    )
    seed_submission(
        testing_sessions,
        exam_id,
        identifier="graded-without-grade",
        grading_status="GRADED",
        answers=[("A", None, True), ("B", None, True)],
    )
    seed_submission(
        testing_sessions,
        exam_id,
        identifier="rejected",
        grading_status="PENDING_AI",
        quality_status="REJECTED",
    )
    seed_submission(testing_sessions, exam_id, identifier="review", grading_status="NEEDS_REVIEW")
    seed_submission(testing_sessions, exam_id, identifier="waiting", grading_status="PENDING_AI")

    result = client.get(f"/api/v1/exams/{exam_id}/results-summary")

    assert result.status_code == 200
    assert result.json() == {
        "total_submissions": 6,
        "graded_count": 3,
        "rejected_count": 1,
        "needs_review_count": 1,
        "average_grade": 7.26,
        "highest_grade": 7.26,
        "lowest_grade": 7.25,
    }


def test_results_filters_searches_and_pages_deterministically(
    client: TestClient, testing_sessions: sessionmaker[Session]
) -> None:
    exam_id = published_exam(client)
    later = datetime(2026, 11, 11, 12, tzinfo=UTC)
    first = seed_submission(
        testing_sessions,
        exam_id,
        identifier="École-01",
        grading_status="GRADED",
        grade=Decimal("7.50"),
        answers=[("B", None, True), ("A", None, False)],
        created_at=later,
    )
    second = seed_submission(
        testing_sessions,
        exam_id,
        identifier="éCOLE-02",
        grading_status="GRADED",
        grade=Decimal("8.00"),
        answers=[("A", None, True), ("B", None, True)],
        created_at=later,
    )
    seed_submission(testing_sessions, exam_id, identifier="Review", grading_status="NEEDS_REVIEW")
    seed_submission(
        testing_sessions,
        exam_id,
        identifier="Rejected",
        grading_status="PENDING_AI",
        quality_status="REJECTED",
    )
    seed_submission(testing_sessions, exam_id, identifier="Waiting", grading_status="PENDING_AI")

    page = client.get(f"/api/v1/exams/{exam_id}/results?q=ÉCOLE&limit=1&offset=0")
    assert page.status_code == 200
    assert (page.json()["total"], page.json()["limit"], page.json()["offset"]) == (2, 1, 0)
    assert page.json()["items"][0]["id"] == max(first, second)
    expected = {first: (1, 7.5, 50), second: (2, 8, 100)}[page.json()["items"][0]["id"]]
    assert page.json()["items"][0]["correct_count"] == expected[0]
    assert page.json()["items"][0]["final_grade"] == expected[1]
    assert page.json()["items"][0]["percentage"] == expected[2]

    filtered = client.get(f"/api/v1/exams/{exam_id}/results?status=REJECTED&q=jected")
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["status"] == "REJECTED"


def test_submission_result_detail_combines_manual_decisions_and_answer_key(
    client: TestClient, testing_sessions: sessionmaker[Session]
) -> None:
    exam_id = published_exam(client)
    submission_id = seed_submission(
        testing_sessions,
        exam_id,
        identifier="auditável",
        grading_status="GRADED",
        grade=Decimal("5.00"),
        answers=[("B", "A", True), ("A", "ANNULLED", False)],
    )

    response = client.get(f"/api/v1/submissions/{submission_id}/detail")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "GRADED"
    assert payload["image_url"] == f"/api/v1/submissions/{submission_id}/image"
    assert payload["final_grade"] == 5
    assert payload["questions"] == [
        {
            "question_number": 1,
            "printed_number": 1,
            "read_option": "B",
            "manual_override": "A",
            "effective_option": "A",
            "correct_option": "A",
            "is_correct": True,
            "confidence": 0.95,
            "uncertainty_reason": None,
            "model_version": None,
            "ocr_model_version": None,
            "suggestion_source": None,
            "ocr_was_run": None,
        },
        {
            "question_number": 2,
            "printed_number": 2,
            "read_option": "A",
            "manual_override": "ANNULLED",
            "effective_option": "ANNULLED",
            "correct_option": "B",
            "is_correct": False,
            "confidence": 0.95,
            "uncertainty_reason": None,
            "model_version": None,
            "ocr_model_version": None,
            "suggestion_source": None,
            "ocr_was_run": None,
        },
    ]


def test_result_endpoints_enforce_published_state_and_query_validation(client: TestClient) -> None:
    exam_id = client.post("/api/v1/exams", json={"title": "Rascunho", "total_questions": 1}).json()[
        "id"
    ]
    assert client.get(f"/api/v1/exams/{exam_id}/results-summary").status_code == 409
    assert client.get(f"/api/v1/exams/{exam_id}/results?status=unknown").status_code == 422
    assert client.get(f"/api/v1/exams/{exam_id}/results?q={'x' * 201}").status_code == 422
    assert client.get(f"/api/v1/exams/{uuid4()}/results-summary").status_code == 404


def test_rejected_submission_detail_exposes_key_without_response_data(
    client: TestClient, testing_sessions: sessionmaker[Session]
) -> None:
    exam_id = published_exam(client)
    submission_id = seed_submission(
        testing_sessions,
        exam_id,
        identifier="rejected",
        grading_status="PENDING_AI",
        quality_status="REJECTED",
    )

    response = client.get(f"/api/v1/submissions/{submission_id}/detail")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "REJECTED"
    assert payload["quality_failure_reasons"] == ["TOO_DARK"]
    assert payload["questions"] == [
        {
            "question_number": 1,
            "printed_number": 1,
            "read_option": None,
            "manual_override": None,
            "effective_option": None,
            "correct_option": "A",
            "is_correct": None,
            "confidence": None,
            "uncertainty_reason": None,
            "model_version": None,
            "ocr_model_version": None,
            "suggestion_source": None,
            "ocr_was_run": None,
        },
        {
            "question_number": 2,
            "printed_number": 2,
            "read_option": None,
            "manual_override": None,
            "effective_option": None,
            "correct_option": "B",
            "is_correct": None,
            "confidence": None,
            "uncertainty_reason": None,
            "model_version": None,
            "ocr_model_version": None,
            "suggestion_source": None,
            "ocr_was_run": None,
        },
    ]


def test_result_list_keeps_zero_grade_and_excludes_unprocessed_submission(
    client: TestClient, testing_sessions: sessionmaker[Session]
) -> None:
    exam_id = published_exam(client)
    zero_grade = seed_submission(
        testing_sessions,
        exam_id,
        identifier="zero",
        grading_status="GRADED",
        grade=Decimal("0.00"),
        answers=[("D", None, False), ("D", None, False)],
    )
    seed_submission(
        testing_sessions, exam_id, identifier="unprocessed", grading_status="PENDING_AI"
    )

    response = client.get(f"/api/v1/exams/{exam_id}/results")

    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["id"] == zero_grade
    assert response.json()["items"][0]["final_grade"] == 0
    assert response.json()["items"][0]["correct_count"] == 0
    assert response.json()["items"][0]["percentage"] == 0


def test_review_detail_marks_uncertain_answers_and_keeps_exam_data_isolated(
    client: TestClient, testing_sessions: sessionmaker[Session]
) -> None:
    exam_id = published_exam(client)
    submission_id = seed_submission(
        testing_sessions,
        exam_id,
        identifier="aguardando",
        grading_status="NEEDS_REVIEW",
        answers=[("A", None, None)],
        uncertain_question_numbers={1},
    )
    other_exam_id = published_exam(client)
    seed_submission(
        testing_sessions,
        other_exam_id,
        identifier="outra prova",
        grading_status="GRADED",
        grade=Decimal("4.00"),
    )

    detail = client.get(f"/api/v1/submissions/{submission_id}/detail")
    first_summary = client.get(f"/api/v1/exams/{exam_id}/results-summary").json()
    other_summary = client.get(f"/api/v1/exams/{other_exam_id}/results-summary").json()

    assert detail.status_code == 200
    assert detail.json()["questions"][0] == {
        "question_number": 1,
        "printed_number": 1,
        "read_option": "A",
        "manual_override": None,
        "effective_option": None,
        "correct_option": "A",
        "is_correct": None,
        "confidence": 0.95,
        "uncertainty_reason": "baixa confiança",
        "model_version": None,
        "ocr_model_version": None,
        "suggestion_source": None,
        "ocr_was_run": None,
    }
    assert first_summary["total_submissions"] == 1
    assert first_summary["average_grade"] is None
    assert other_summary["total_submissions"] == 1
    assert other_summary["average_grade"] == 4

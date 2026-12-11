from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier, Lock
from time import sleep

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

import gabaritai.main as main
from gabaritai.config import Settings, get_settings
from gabaritai.database import Base, get_session
from gabaritai.models import Exam, Submission
from gabaritai.schemas import ExamCreate
from gabaritai.services import ImageInput, QualityGateResult
from gabaritai.services import create_exam as create_exam_record


def create_exam(client: TestClient) -> str:
    response = client.post("/api/v1/exams", json={"title": "Prova sintética", "total_questions": 2})
    assert response.status_code == 201
    assert response.json()["created_at"].endswith("Z")
    return response.json()["id"]


def publish_exam(client: TestClient) -> str:
    exam_id = create_exam(client)
    client.put(
        f"/api/v1/exams/{exam_id}/questions",
        json={
            "questions": [
                {"question_number": 1, "answer_key": "A"},
                {"question_number": 2, "answer_key": "B"},
            ]
        },
    )
    assert client.post(f"/api/v1/exams/{exam_id}/publish").status_code == 200
    return exam_id


def test_exam_draft_questions_publish_and_immutability(client: TestClient) -> None:
    exam_id = create_exam(client)
    partial = client.put(
        f"/api/v1/exams/{exam_id}/questions",
        json={"questions": [{"question_number": 1, "answer_key": "A"}]},
    )
    assert partial.status_code == 200
    assert client.post(f"/api/v1/exams/{exam_id}/publish").status_code == 422

    ready = client.put(
        f"/api/v1/exams/{exam_id}/questions",
        json={
            "questions": [
                {"question_number": 1, "options_count": 2, "answer_key": "B"},
                {"question_number": 2, "options_count": 26, "answer_key": "Z"},
            ]
        },
    )
    assert ready.status_code == 200
    assert [question["is_custom_options"] for question in ready.json()["questions"]] == [
        True,
        True,
    ]
    published = client.post(f"/api/v1/exams/{exam_id}/publish")
    assert published.status_code == 200
    assert published.json()["status"] == "PUBLISHED"
    published_timestamp = published.json()["updated_at"]
    republished = client.post(f"/api/v1/exams/{exam_id}/publish").json()
    assert republished["status"] == "PUBLISHED"
    assert republished["updated_at"] == published_timestamp
    assert (
        client.put(f"/api/v1/exams/{exam_id}/questions", json={"questions": []}).status_code == 409
    )


def test_exam_creation_persists_complete_default_matrix(client: TestClient) -> None:
    response = client.post(
        "/api/v1/exams",
        json={"title": "Prova completa", "total_questions": 3, "default_options_count": 5},
    )

    assert response.status_code == 201
    assert response.headers["location"].endswith(f"/exams/{response.json()['id']}")
    assert [
        (
            question["question_number"],
            question["printed_number"],
            question["options_count"],
            question["answer_key"],
        )
        for question in response.json()["questions"]
    ] == [(1, 1, 5, None), (2, 2, 5, None), (3, 3, 5, None)]

    page = client.get("/api/v1/exams").json()
    assert page["items"][0]["questions"] == response.json()["questions"]


def test_exam_pages_preserve_ordering_and_include_each_matrix(client: TestClient) -> None:
    for index in range(3):
        response = client.post(
            "/api/v1/exams",
            json={"title": f"Prova paginada {index}", "total_questions": index + 1},
        )
        assert response.status_code == 201

    full_page = client.get("/api/v1/exams?limit=100&offset=0").json()
    first_page = client.get("/api/v1/exams?limit=2&offset=0").json()
    second_page = client.get("/api/v1/exams?limit=2&offset=2").json()

    assert (first_page["total"], first_page["limit"], first_page["offset"]) == (3, 2, 0)
    assert (second_page["total"], second_page["limit"], second_page["offset"]) == (3, 2, 2)
    assert [item["id"] for item in first_page["items"] + second_page["items"]] == [
        item["id"] for item in full_page["items"]
    ]
    assert [(item["created_at"], item["id"]) for item in full_page["items"]] == sorted(
        ((item["created_at"], item["id"]) for item in full_page["items"]), reverse=True
    )
    assert all(len(item["questions"]) == item["total_questions"] for item in full_page["items"])


def test_printed_question_numbers_are_editable_unique_and_keep_internal_ids(
    client: TestClient,
) -> None:
    exam_id = create_exam(client)
    original = client.get(f"/api/v1/exams/{exam_id}").json()
    original_ids = [question["id"] for question in original["questions"]]
    payload = {
        "questions": [
            {"question_number": 1, "printed_number": 27, "options_count": 4, "answer_key": "A"},
            {"question_number": 2, "printed_number": 30, "options_count": 4, "answer_key": "B"},
        ]
    }

    saved = client.put(f"/api/v1/exams/{exam_id}/answer-key", json=payload)

    assert saved.status_code == 200
    assert [question["id"] for question in saved.json()["questions"]] == original_ids
    assert [question["printed_number"] for question in saved.json()["questions"]] == [27, 30]
    duplicate = client.put(
        f"/api/v1/exams/{exam_id}/answer-key",
        json={
            "questions": [
                {"question_number": 1, "printed_number": 30, "options_count": 4, "answer_key": "A"},
                {"question_number": 2, "printed_number": 30, "options_count": 4, "answer_key": "B"},
            ]
        },
    )
    assert duplicate.status_code == 422
    assert [
        question["printed_number"]
        for question in client.get(f"/api/v1/exams/{exam_id}").json()["questions"]
    ] == [27, 30]


def test_manual_quality_override_is_audited_idempotent_and_uses_regular_review_flow(
    client: TestClient,
    cropped_png_bytes: bytes,
    process_grading_jobs,
) -> None:
    exam_id = publish_exam(client)
    uploaded = client.post(
        f"/api/v1/exams/{exam_id}/submissions/batch",
        files=[
            ("images", ("cropped.png", cropped_png_bytes, "image/png")),
            ("student_identifiers", (None, "A")),
        ],
    ).json()["items"][0]["submission"]
    assert uploaded["quality_gate_status"] == "REJECTED"
    request = {
        "justification": "A foto mostra as questões com nitidez.",
        "responsible_name": "Professora Ana",
        "expected_image_revision": 1,
    }

    approved = client.post(f"/api/v1/submissions/{uploaded['id']}/quality-override", json=request)
    assert approved.status_code == 200
    assert approved.json()["quality_gate_status"] == "REJECTED"
    assert approved.json()["quality_failure_reasons"] == ["CROPPED"]
    assert approved.json()["quality_override_by"] == "Professora Ana"
    assert approved.json()["quality_override_reason"] == request["justification"]
    first_approval_time = approved.json()["quality_override_at"]

    repeated = client.post(
        f"/api/v1/submissions/{uploaded['id']}/quality-override",
        json={
            **request,
            "responsible_name": "Outro professor",
            "justification": "Outra justificativa válida.",
        },
    )
    assert repeated.status_code == 200
    assert repeated.json()["quality_override_at"] == first_approval_time
    assert repeated.json()["quality_override_by"] == "Professora Ana"
    assert repeated.json()["quality_override_reason"] == request["justification"]

    job = client.post(f"/api/v1/exams/{exam_id}/grade-batch")
    assert job.status_code == 202
    process_grading_jobs()
    queue = client.get(f"/api/v1/exams/{exam_id}/review-queue").json()
    assert queue["pending_submission_count"] == 1
    detail = client.get(f"/api/v1/submissions/{uploaded['id']}/detail").json()
    assert detail["status"] == "NEEDS_REVIEW"
    assert detail["final_grade"] is None
    assert detail["quality_failure_reasons"] == ["CROPPED"]
    summary = client.get(f"/api/v1/exams/{exam_id}/results-summary").json()
    assert summary["rejected_count"] == 0
    assert summary["needs_review_count"] == 1
    results = client.get(f"/api/v1/exams/{exam_id}/results").json()
    assert results["items"][0]["status"] == "NEEDS_REVIEW"


def test_quality_override_rejects_an_image_revision_changed_after_review(
    client: TestClient, cropped_png_bytes: bytes, png_bytes: bytes
) -> None:
    exam_id = publish_exam(client)
    uploaded = client.post(
        f"/api/v1/exams/{exam_id}/submissions/batch",
        files=[
            ("images", ("cropped.png", cropped_png_bytes, "image/png")),
            ("student_identifiers", (None, "A")),
        ],
    ).json()["items"][0]["submission"]
    replaced = client.patch(
        f"/api/v1/submissions/{uploaded['id']}/replace-image?expected_image_revision=1",
        files={"image": ("full.png", png_bytes, "image/png")},
    )
    assert replaced.status_code == 200
    assert replaced.json()["image_revision"] == 2

    stale_approval = client.post(
        f"/api/v1/submissions/{uploaded['id']}/quality-override",
        json={
            "justification": "A foto original estava legível.",
            "responsible_name": "Professora Ana",
            "expected_image_revision": 1,
        },
    )
    assert stale_approval.status_code == 409
    assert (
        client.get(f"/api/v1/submissions/{uploaded['id']}").json()["quality_gate_status"]
        == "APPROVED"
    )


def test_partial_photo_blocks_decisions_and_replacement_discards_previous_reads(
    client: TestClient, png_bytes: bytes, process_grading_jobs
) -> None:
    from gabaritai.grading import GradingEngineService
    from gabaritai.schemas import GradingResult

    class PartialPageReader:
        def grade(self, image_key, questions):
            del image_key
            return [
                GradingResult(
                    question_number=question.question_number,
                    read_option="B" if question.question_number == 1 else None,
                    confidence=0.8 if question.question_number == 1 else None,
                    is_uncertain=True,
                    uncertainty_reason=(
                        "Confirme a sugestão na foto."
                        if question.question_number == 1
                        else "Não localizamos a questão impressa 28 na foto."
                    ),
                    model_version="test-checkpoints",
                    question_located=question.question_number == 1,
                    detected_printed_number=27 if question.question_number == 1 else None,
                    question_region=[0.0, 0.0, 0.5, 0.5] if question.question_number == 1 else None,
                )
                for question in questions
            ]

    exam_id = create_exam(client)
    saved = client.put(
        f"/api/v1/exams/{exam_id}/answer-key",
        json={
            "questions": [
                {"question_number": 1, "printed_number": 27, "options_count": 4, "answer_key": "A"},
                {"question_number": 2, "printed_number": 28, "options_count": 4, "answer_key": "B"},
            ]
        },
    )
    assert saved.status_code == 200
    assert client.post(f"/api/v1/exams/{exam_id}/publish").status_code == 200
    uploaded = client.post(
        f"/api/v1/exams/{exam_id}/submissions/batch",
        files=[
            ("images", ("page.png", png_bytes, "image/png")),
            ("student_identifiers", (None, "A")),
        ],
    ).json()["items"][0]["submission"]
    client.app.dependency_overrides[main.get_grading_service] = lambda: GradingEngineService(
        PartialPageReader()
    )
    assert client.post(f"/api/v1/exams/{exam_id}/grade-batch").status_code == 202
    process_grading_jobs()
    queue = client.get(f"/api/v1/exams/{exam_id}/review-queue").json()
    assert queue["pending_question_count"] == 2
    item = queue["items"][0]
    assert item["coverage_complete"] is False
    assert item["missing_printed_numbers"] == [28]
    assert [question["printed_number"] for question in item["questions"]] == [27, 28]
    assert item["questions"][0]["detected_printed_number"] == 27
    detail = client.get(f"/api/v1/submissions/{uploaded['id']}/detail").json()
    assert detail["final_grade"] is None
    assert detail["coverage_complete"] is False
    blocked_decision = client.patch(
        f"/api/v1/submissions/{uploaded['id']}/answers/1/resolve", json={"decision": "B"}
    )
    assert blocked_decision.status_code == 409

    replaced = client.patch(
        f"/api/v1/submissions/{uploaded['id']}/replace-image?expected_image_revision=1",
        files={"image": ("complete.png", png_bytes, "image/png")},
    )
    assert replaced.status_code == 200
    assert replaced.json()["image_revision"] == 2
    assert replaced.json()["coverage_complete"] is True
    assert replaced.json()["grading_status"] == "PENDING_AI"
    assert replaced.json()["answers"] == []


def test_teacher_can_link_an_unreadable_question_region_before_confirming_answers(
    client: TestClient, png_bytes: bytes, process_grading_jobs
) -> None:
    from gabaritai.grading import GradingEngineService
    from gabaritai.schemas import DetectedQuestionRegion, GradingResult

    class ReaderWithUnreadableQuestionNumber:
        def grade(self, image_key, questions):
            del image_key
            regions = [
                DetectedQuestionRegion(
                    id="region-0001", detected_printed_number=27, region=[0.0, 0.0, 0.5, 0.5]
                ),
                DetectedQuestionRegion(
                    id="region-0002", detected_printed_number=None, region=[0.5, 0.25, 1.0, 0.75]
                ),
            ]
            return [
                GradingResult(
                    question_number=question.question_number,
                    read_option="B" if question.question_number == 1 else None,
                    confidence=0.8 if question.question_number == 1 else None,
                    is_uncertain=True,
                    uncertainty_reason="Confira a resposta na foto.",
                    model_version="test-checkpoints",
                    question_located=question.question_number == 1,
                    detected_printed_number=27 if question.question_number == 1 else None,
                    question_region=[0.0, 0.0, 0.5, 0.5] if question.question_number == 1 else None,
                    question_region_id="region-0001" if question.question_number == 1 else None,
                    detected_question_regions=regions,
                )
                for question in questions
            ]

    exam_id = create_exam(client)
    configured = client.put(
        f"/api/v1/exams/{exam_id}/answer-key",
        json={
            "questions": [
                {"question_number": 1, "printed_number": 27, "options_count": 4, "answer_key": "A"},
                {"question_number": 2, "printed_number": 28, "options_count": 4, "answer_key": "B"},
            ]
        },
    )
    assert configured.status_code == 200
    assert client.post(f"/api/v1/exams/{exam_id}/publish").status_code == 200
    uploaded = client.post(
        f"/api/v1/exams/{exam_id}/submissions/batch",
        files=[
            ("images", ("page.png", png_bytes, "image/png")),
            ("student_identifiers", (None, "A")),
        ],
    ).json()["items"][0]["submission"]
    client.app.dependency_overrides[main.get_grading_service] = lambda: GradingEngineService(
        ReaderWithUnreadableQuestionNumber()
    )
    assert client.post(f"/api/v1/exams/{exam_id}/grade-batch").status_code == 202
    process_grading_jobs()

    queue = client.get(f"/api/v1/exams/{exam_id}/review-queue").json()
    assert [region["id"] for region in queue["items"][0]["question_regions"]] == [
        "region-0001",
        "region-0002",
    ]
    link_url = f"/api/v1/submissions/{uploaded['id']}/question-links/2"
    link = client.patch(link_url, json={"region_id": "region-0001", "expected_image_revision": 1})
    assert link.status_code == 200
    assert link.json()["coverage_complete"] is False
    linked = next(answer for answer in link.json()["answers"] if answer["question_number"] == 2)
    assert linked["question_region_id"] == "region-0001"
    assert linked["read_option"] is None
    moved = next(answer for answer in link.json()["answers"] if answer["question_number"] == 1)
    assert moved["question_region_id"] is None
    assert moved["read_option"] is None

    first_question_link = client.patch(
        f"/api/v1/submissions/{uploaded['id']}/question-links/1",
        json={"region_id": "region-0002", "expected_image_revision": 1},
    )
    assert first_question_link.status_code == 200
    assert first_question_link.json()["coverage_complete"] is True
    assigned_regions = [
        answer["question_region_id"] for answer in first_question_link.json()["answers"]
    ]
    assert len(assigned_regions) == len(set(assigned_regions))

    assert (
        client.patch(
            link_url, json={"region_id": "region-0001", "expected_image_revision": 1}
        ).status_code
        == 200
    )
    assert (
        client.patch(
            link_url, json={"region_id": "region-0001", "expected_image_revision": 2}
        ).status_code
        == 409
    )

    assert (
        client.patch(
            f"/api/v1/submissions/{uploaded['id']}/answers/1/resolve", json={"decision": "B"}
        ).status_code
        == 200
    )
    resolved = client.patch(
        f"/api/v1/submissions/{uploaded['id']}/answers/2/resolve", json={"decision": "B"}
    )
    assert resolved.status_code == 200
    assert resolved.json()["grading_status"] == "GRADED"
    assert resolved.json()["final_grade"] == 5.0


def test_exam_creation_rolls_back_when_question_insert_fails(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'exam-create-rollback.db'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)

    @event.listens_for(engine, "before_cursor_execute")
    def fail_question_insert(_connection, _cursor, statement, _parameters, _context, _many) -> None:
        if statement.lstrip().upper().startswith("INSERT INTO EXAM_QUESTIONS"):
            raise SQLAlchemyError("simulated question insert failure")

    try:
        with sessions() as session:
            with pytest.raises(SQLAlchemyError, match="simulated question insert failure"):
                create_exam_record(
                    session,
                    ExamCreate(title="Prova transacional", total_questions=2),
                )

        with sessions() as session:
            assert session.scalar(select(Exam.id)) is None
    finally:
        engine.dispose()


def test_answer_key_is_replaced_atomically_and_publication_locks_edits(
    client: TestClient,
) -> None:
    exam_id = create_exam(client)
    original = client.get(f"/api/v1/exams/{exam_id}").json()
    original_ids = {
        question["question_number"]: question["id"] for question in original["questions"]
    }
    payload = {
        "questions": [
            {"question_number": 2, "options_count": 26, "answer_key": "Z"},
            {"question_number": 1, "options_count": 2, "answer_key": "B"},
        ]
    }

    saved = client.put(f"/api/v1/exams/{exam_id}/answer-key", json=payload)
    assert saved.status_code == 200
    assert [question["question_number"] for question in saved.json()["questions"]] == [1, 2]
    assert {
        question["question_number"]: question["id"] for question in saved.json()["questions"]
    } == original_ids
    assert [
        (question["options_count"], question["answer_key"])
        for question in saved.json()["questions"]
    ] == [(2, "B"), (26, "Z")]

    incomplete = client.put(
        f"/api/v1/exams/{exam_id}/answer-key",
        json={"questions": [{"question_number": 1, "options_count": 4, "answer_key": "A"}]},
    )
    assert incomplete.status_code == 422
    assert incomplete.json()["details"][0]["field"] == "questions"

    invalid_option = client.put(
        f"/api/v1/exams/{exam_id}/answer-key",
        json={
            "questions": [
                {"question_number": 1, "options_count": 4, "answer_key": "E"},
                {"question_number": 2, "options_count": 4, "answer_key": None},
            ]
        },
    )
    assert invalid_option.status_code == 422
    assert invalid_option.json()["details"][0]["field"] == "questions.0.answer_key"

    for invalid_questions in (
        [
            {"question_number": 1, "options_count": 4, "answer_key": "A"},
            {"question_number": 1, "options_count": 4, "answer_key": "B"},
        ],
        [
            {"question_number": 1, "options_count": 4, "answer_key": "A"},
            {"question_number": 3, "options_count": 4, "answer_key": "B"},
        ],
    ):
        invalid_numbers = client.put(
            f"/api/v1/exams/{exam_id}/answer-key",
            json={"questions": invalid_questions},
        )
        assert invalid_numbers.status_code == 422
        assert invalid_numbers.json()["details"][0]["field"] == "questions"

    assert client.get(f"/api/v1/exams/{exam_id}").json()["questions"] == saved.json()["questions"]

    pending = client.put(
        f"/api/v1/exams/{exam_id}/answer-key",
        json={
            "questions": [
                {"question_number": 1, "options_count": 2, "answer_key": "B"},
                {"question_number": 2, "options_count": 26, "answer_key": None},
            ]
        },
    )
    assert pending.status_code == 200
    assert pending.json()["questions"][1]["answer_key"] is None
    assert client.post(f"/api/v1/exams/{exam_id}/publish").status_code == 422

    returned_to_default = client.put(
        f"/api/v1/exams/{exam_id}/answer-key",
        json={
            "questions": [
                {"question_number": 1, "options_count": 4, "answer_key": "A"},
                {"question_number": 2, "options_count": 4, "answer_key": "B"},
            ]
        },
    )
    assert returned_to_default.status_code == 200
    assert [
        question["is_custom_options"] for question in returned_to_default.json()["questions"]
    ] == [
        False,
        False,
    ]

    restored = client.put(f"/api/v1/exams/{exam_id}/answer-key", json=payload)
    assert restored.status_code == 200

    published = client.post(f"/api/v1/exams/{exam_id}/publish")
    assert published.status_code == 200
    assert (
        client.post(f"/api/v1/exams/{exam_id}/publish").json()["updated_at"]
        == published.json()["updated_at"]
    )
    assert client.put(f"/api/v1/exams/{exam_id}/answer-key", json=payload).status_code == 409


def test_legacy_question_replacement_keeps_full_matrix_and_resets_omitted_questions(
    client: TestClient,
) -> None:
    exam_id = create_exam(client)
    initial_exam = client.get(f"/api/v1/exams/{exam_id}").json()
    original = initial_exam["questions"]
    changed = client.put(
        f"/api/v1/exams/{exam_id}/questions",
        json={"questions": [{"question_number": 1, "options_count": 2, "answer_key": "B"}]},
    )

    assert changed.status_code == 200
    questions = changed.json()["questions"]
    assert len(questions) == 2
    assert questions[0]["id"] == original[0]["id"]
    assert (questions[0]["options_count"], questions[0]["answer_key"]) == (2, "B")
    assert questions[1]["id"] == original[1]["id"]
    assert (questions[1]["options_count"], questions[1]["answer_key"]) == (4, None)
    assert changed.json()["updated_at"] != initial_exam["updated_at"]


def test_concurrent_save_and_publish_never_changes_a_published_answer_key(tmp_path: Path) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'concurrent-publish.db'}",
        connect_args={"check_same_thread": False, "timeout": 10},
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record) -> None:
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    testing_sessions = sessionmaker(bind=engine, expire_on_commit=False)

    def override_session() -> Generator[Session, None, None]:
        with testing_sessions() as session:
            yield session

    main.app.dependency_overrides[get_session] = override_session
    try:
        with TestClient(main.app, raise_server_exceptions=False) as client:
            exam_id = create_exam(client)
            complete = {
                "questions": [
                    {"question_number": 1, "options_count": 4, "answer_key": "A"},
                    {"question_number": 2, "options_count": 4, "answer_key": "B"},
                ]
            }
            assert (
                client.put(f"/api/v1/exams/{exam_id}/answer-key", json=complete).status_code == 200
            )
            changed = {
                "questions": [
                    {"question_number": 1, "options_count": 4, "answer_key": "C"},
                    {"question_number": 2, "options_count": 4, "answer_key": "D"},
                ]
            }
            start_requests = Barrier(2)

            def save_answer_key():
                start_requests.wait()
                return client.put(f"/api/v1/exams/{exam_id}/answer-key", json=changed)

            def publish_exam():
                start_requests.wait()
                return client.post(f"/api/v1/exams/{exam_id}/publish")

            with ThreadPoolExecutor(max_workers=2) as executor:
                save_future = executor.submit(save_answer_key)
                publish_future = executor.submit(publish_exam)
                save_response = save_future.result(timeout=10)
                publish_response = publish_future.result(timeout=10)

            assert publish_response.status_code == 200
            assert save_response.status_code in {200, 409}
            final_exam = client.get(f"/api/v1/exams/{exam_id}").json()
            assert final_exam["status"] == "PUBLISHED"
            assert [question["answer_key"] for question in final_exam["questions"]] in (
                ["A", "B"],
                ["C", "D"],
            )
    finally:
        main.app.dependency_overrides.clear()
        engine.dispose()


def test_exam_invalid_question_replacement_is_atomic(client: TestClient) -> None:
    exam_id = create_exam(client)
    original = client.put(
        f"/api/v1/exams/{exam_id}/questions",
        json={"questions": [{"question_number": 1, "answer_key": "A"}]},
    ).json()["questions"]
    response = client.put(
        f"/api/v1/exams/{exam_id}/questions",
        json={
            "questions": [
                {"question_number": 1, "answer_key": "A"},
                {"question_number": 1, "answer_key": "B"},
            ]
        },
    )
    assert response.status_code == 422
    persisted = client.get(f"/api/v1/exams/{exam_id}").json()["questions"]
    assert persisted == original


def test_upload_returns_quality_decision_and_serves_image(
    client: TestClient, png_bytes: bytes
) -> None:
    exam_id = create_exam(client)
    client.put(
        f"/api/v1/exams/{exam_id}/questions",
        json={
            "questions": [
                {"question_number": 1, "answer_key": "A"},
                {"question_number": 2, "answer_key": "B"},
            ]
        },
    )
    client.post(f"/api/v1/exams/{exam_id}/publish")
    response = client.post(
        f"/api/v1/exams/{exam_id}/submissions",
        data={"student_identifier": "SINTETICO-1"},
        files={"image": ("scan.png", png_bytes, "image/png")},
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["quality_gate_status"] == "APPROVED"
    assert payload["quality_failure_reasons"] == []
    assert payload["grading_status"] == "PENDING_AI"
    assert payload["answers"] == []
    detail = client.get(f"/api/v1/submissions/{payload['id']}")
    assert detail.status_code == 200
    assert detail.json()["answers"] == []
    submissions = client.get(f"/api/v1/exams/{exam_id}/submissions?limit=1&offset=0")
    assert submissions.json()["total"] == 1
    image = client.get(payload["image_url"])
    assert image.status_code == 200
    assert image.content == png_bytes
    assert image.headers["x-content-type-options"] == "nosniff"


def test_single_upload_persists_a_dark_photo_as_rejected(
    client: TestClient, dark_png_bytes: bytes
) -> None:
    exam_id = publish_exam(client)
    response = client.post(
        f"/api/v1/exams/{exam_id}/submissions",
        data={"student_identifier": "SINTETICO-ESCURO"},
        files={"image": ("normal-name.png", dark_png_bytes, "image/png")},
    )

    assert response.status_code == 201
    assert response.json()["quality_gate_status"] == "REJECTED"
    assert response.json()["quality_failure_reasons"] == ["TOO_DARK"]
    assert client.get(response.json()["image_url"]).content == dark_png_bytes


def test_upload_rejects_content_mismatch_without_creating_submission(
    client: TestClient, png_bytes: bytes
) -> None:
    exam_id = create_exam(client)
    client.put(
        f"/api/v1/exams/{exam_id}/questions",
        json={
            "questions": [
                {"question_number": 1, "answer_key": "A"},
                {"question_number": 2, "answer_key": "B"},
            ]
        },
    )
    client.post(f"/api/v1/exams/{exam_id}/publish")
    response = client.post(
        f"/api/v1/exams/{exam_id}/submissions",
        data={"student_identifier": "SINTETICO-2"},
        files={"image": ("scan.png", png_bytes, "image/jpeg")},
    )
    assert response.status_code == 415
    assert response.json()["code"] == "UNSUPPORTED_IMAGE_TYPE"
    assert client.get(f"/api/v1/exams/{exam_id}/submissions").json()["total"] == 0


def test_upload_requires_publication_and_nonblank_student_identifier(
    client: TestClient, png_bytes: bytes
) -> None:
    exam_id = create_exam(client)
    response = client.post(
        f"/api/v1/exams/{exam_id}/submissions",
        data={"student_identifier": "Aluno"},
        files={"image": ("scan.png", png_bytes, "image/png")},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "STATE_CONFLICT"

    client.put(
        f"/api/v1/exams/{exam_id}/questions",
        json={
            "questions": [
                {"question_number": 1, "answer_key": "A"},
                {"question_number": 2, "answer_key": "B"},
            ]
        },
    )
    assert client.post(f"/api/v1/exams/{exam_id}/publish").status_code == 200
    blank_id = client.post(
        f"/api/v1/exams/{exam_id}/submissions",
        data={"student_identifier": "   "},
        files={"image": ("scan.png", png_bytes, "image/png")},
    )
    assert blank_id.status_code == 422
    assert client.get(f"/api/v1/exams/{exam_id}/submissions").json()["total"] == 0


def test_upload_compensates_storage_after_database_commit_failure(
    client: TestClient,
    png_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    exam_id = publish_exam(client)
    original_commit = Session.commit

    def fail_submission_commit(session: Session) -> None:
        if any(isinstance(item, Submission) for item in session.new):
            raise SQLAlchemyError("synthetic database failure")
        original_commit(session)

    monkeypatch.setattr(Session, "commit", fail_submission_commit)
    response = client.post(
        f"/api/v1/exams/{exam_id}/submissions",
        data={"student_identifier": "SINTETICO-3"},
        files={"image": ("scan.png", png_bytes, "image/png")},
    )

    assert response.status_code == 500
    assert response.json()["code"] == "INTERNAL_ERROR"
    assert "synthetic database failure" not in response.text
    assert response.json()["request_id"]
    assert client.get(f"/api/v1/exams/{exam_id}/submissions").json()["total"] == 0
    assert list((tmp_path / "images").iterdir()) == []


def test_upload_storage_failure_does_not_create_a_submission(
    client: TestClient, png_bytes: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    exam_id = publish_exam(client)

    def fail_save(_content: bytes, _media_type: str):
        raise OSError("synthetic disk failure")

    monkeypatch.setattr(main.storage, "save", fail_save)
    response = client.post(
        f"/api/v1/exams/{exam_id}/submissions",
        data={"student_identifier": "SINTETICO-5"},
        files={"image": ("scan.png", png_bytes, "image/png")},
    )

    assert response.status_code == 500
    assert response.json()["code"] == "INTERNAL_ERROR"
    assert "synthetic disk failure" not in response.text
    assert client.get(f"/api/v1/exams/{exam_id}/submissions").json()["total"] == 0


def test_upload_limit_returns_uniform_413_error(
    client: TestClient,
    png_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    exam_id = publish_exam(client)
    monkeypatch.setitem(
        main.app.dependency_overrides,
        get_settings,
        lambda: Settings(max_upload_bytes=10, max_image_pixels=25_000_000),
    )
    response = client.post(
        f"/api/v1/exams/{exam_id}/submissions",
        data={"student_identifier": "SINTETICO-4"},
        files={"image": ("scan.png", png_bytes, "image/png")},
    )

    assert response.status_code == 413
    assert response.json()["code"] == "UPLOAD_TOO_LARGE"
    assert set(response.json()) == {"code", "message", "details", "request_id"}
    assert client.get(f"/api/v1/exams/{exam_id}/submissions").json()["total"] == 0


def test_readiness_does_not_expose_storage_paths(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    class InferenceStatus:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

    monkeypatch.setattr(main.urllib.request, "urlopen", lambda *_args, **_kwargs: InferenceStatus())
    response = client.get("/api/v1/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}
    assert "/data" not in response.text


def test_health_is_independent_and_readiness_returns_uniform_database_error(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_database():
        raise OSError("synthetic database outage")

    monkeypatch.setattr(main, "SessionLocal", fail_database)
    assert client.get("/api/v1/health").status_code == 200

    response = client.get("/api/v1/ready")
    assert response.status_code == 503
    assert response.json()["code"] == "DEPENDENCY_UNAVAILABLE"
    assert "/data" not in response.text


def test_readiness_returns_503_when_storage_check_fails(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_storage_check() -> None:
        raise OSError("synthetic storage outage")

    monkeypatch.setattr(main.storage, "check", fail_storage_check)
    response = client.get("/api/v1/ready")

    assert response.status_code == 503
    assert response.json()["code"] == "DEPENDENCY_UNAVAILABLE"
    assert "/data" not in response.text


def test_readiness_returns_503_when_yolo_inference_is_unavailable(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_inference(*_args, **_kwargs):
        raise OSError("internal inference endpoint path")

    monkeypatch.setattr(main.urllib.request, "urlopen", fail_inference)

    response = client.get("/api/v1/ready")

    assert response.status_code == 503
    assert response.json()["code"] == "DEPENDENCY_UNAVAILABLE"
    assert "internal inference endpoint path" not in response.text


def test_pagination_and_invalid_uuid_use_error_envelope(client: TestClient) -> None:
    create_exam(client)
    result = client.get("/api/v1/exams?limit=1&offset=0")
    assert result.status_code == 200
    assert result.json()["total"] == 1
    assert client.get("/api/v1/exams/not-a-uuid").json()["code"] == "VALIDATION_ERROR"
    missing = client.get("/api/v1/exams/00000000-0000-4000-8000-000000000099")
    assert missing.status_code == 404
    assert set(missing.json()) == {"code", "message", "details", "request_id"}


def test_batch_upload_persists_approved_and_rejected_and_returns_invalid_items(
    client: TestClient, png_bytes: bytes, dark_png_bytes: bytes
) -> None:
    exam_id = publish_exam(client)
    base = f"/api/v1/exams/{exam_id}/submissions"
    response = client.post(
        f"{base}/batch",
        files=[
            ("images", ("normal.png", png_bytes, "image/png")),
            ("images", ("dark.png", dark_png_bytes, "image/png")),
            ("images", ("broken.png", b"bad", "image/png")),
            ("student_identifiers", (None, "  A  ")),
            ("student_identifiers", (None, "B")),
            ("student_identifiers", (None, "C")),
        ],
    )
    assert response.status_code == 200
    body = response.json()
    assert [item["index"] for item in body["items"]] == [0, 1]
    approved, rejected = [item["submission"] for item in body["items"]]
    assert approved["student_identifier"] == "A"
    assert approved["quality_gate_status"] == "APPROVED"
    assert approved["grading_status"] == "PENDING_AI"
    assert rejected["quality_gate_status"] == "REJECTED"
    assert rejected["quality_failure_reasons"] == ["TOO_DARK"]
    assert body["errors"][0]["index"] == 2
    assert client.get(base).json()["total"] == 2
    assert client.get(rejected["image_url"]).content == dark_png_bytes


def test_batch_upload_rejects_mismatched_parts_without_writing(
    client: TestClient, png_bytes: bytes
) -> None:
    exam_id = publish_exam(client)
    response = client.post(
        f"/api/v1/exams/{exam_id}/submissions/batch",
        files=[("images", ("photo.png", png_bytes, "image/png"))],
    )
    assert response.status_code == 422
    assert client.get(f"/api/v1/exams/{exam_id}/submissions").json()["total"] == 0


def test_batch_upload_keeps_valid_entries_when_an_individual_file_exceeds_its_limit(
    client: TestClient, png_bytes: bytes
) -> None:
    from gabaritai.config import Settings, get_settings

    exam_id = publish_exam(client)
    client.app.dependency_overrides[get_settings] = lambda: Settings(
        max_upload_bytes=len(png_bytes) + 10
    )
    oversized = png_bytes + b"x" * 11
    response = client.post(
        f"/api/v1/exams/{exam_id}/submissions/batch",
        files=[
            ("images", ("large.png", oversized, "image/png")),
            ("images", ("good.png", png_bytes, "image/png")),
            ("student_identifiers", (None, "A")),
            ("student_identifiers", (None, "B")),
        ],
    )
    assert response.status_code == 200
    assert response.json()["errors"][0]["index"] == 0
    assert response.json()["items"][0]["index"] == 1
    assert client.get(f"/api/v1/exams/{exam_id}/submissions").json()["total"] == 1
    client.app.dependency_overrides.pop(get_settings)


def test_batch_commit_failure_removes_new_files_and_submission_rows(
    client: TestClient, png_bytes: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sqlalchemy.orm import Session

    from gabaritai.main import storage

    exam_id = publish_exam(client)
    removed_keys: list[str] = []
    original_delete = storage.delete

    def capture_delete(key: str) -> None:
        removed_keys.append(key)
        original_delete(key)

    monkeypatch.setattr("gabaritai.main.storage.delete", capture_delete)

    def fail_commit(_session: Session) -> None:
        raise RuntimeError("synthetic commit failure")

    monkeypatch.setattr(Session, "commit", fail_commit)
    response = client.post(
        f"/api/v1/exams/{exam_id}/submissions/batch",
        files=[
            ("images", ("good.png", png_bytes, "image/png")),
            ("student_identifiers", (None, "A")),
        ],
    )
    assert response.status_code == 500
    assert client.get(f"/api/v1/exams/{exam_id}/submissions").json()["total"] == 0
    assert removed_keys


def test_batch_quality_gate_failure_compensates_previously_saved_images(
    client: TestClient,
    png_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    exam_id = publish_exam(client)

    class FailingGate:
        def evaluate(self, _image: ImageInput) -> QualityGateResult:
            raise RuntimeError("synthetic quality gate failure")

    monkeypatch.setitem(
        client.app.dependency_overrides,
        main.get_image_quality_gate,
        FailingGate,
    )
    response = client.post(
        f"/api/v1/exams/{exam_id}/submissions/batch",
        files=[
            ("images", ("first.png", png_bytes, "image/png")),
            ("images", ("second.png", png_bytes, "image/png")),
            ("student_identifiers", (None, "A")),
            ("student_identifiers", (None, "B")),
        ],
    )

    assert response.status_code == 503
    assert response.json()["code"] == "DEPENDENCY_UNAVAILABLE"
    assert client.get(f"/api/v1/exams/{exam_id}/submissions").json()["total"] == 0
    assert not list(main.storage.root.iterdir())


def test_cors_preflight_allows_replacement_and_deletion(client: TestClient) -> None:
    from gabaritai.main import settings

    response = client.options(
        "/api/v1/submissions/00000000-0000-4000-8000-000000000001/replace-image",
        headers={
            "Origin": settings.allowed_origins[0],
            "Access-Control-Request-Method": "PATCH",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert response.status_code == 200
    assert "PATCH" in response.headers["access-control-allow-methods"]
    assert "DELETE" in response.headers["access-control-allow-methods"]


def test_rejected_submission_can_be_replaced_or_deleted(
    client: TestClient, png_bytes: bytes, cropped_png_bytes: bytes
) -> None:
    exam_id = publish_exam(client)
    response = client.post(
        f"/api/v1/exams/{exam_id}/submissions/batch",
        files=[
            ("images", ("one.png", cropped_png_bytes, "image/png")),
            ("images", ("two.png", cropped_png_bytes, "image/png")),
            ("student_identifiers", (None, "A")),
            ("student_identifiers", (None, "B")),
        ],
    )
    assert response.status_code == 200
    first, second = [item["submission"] for item in response.json()["items"]]
    first_path = f"/api/v1/submissions/{first['id']}"
    invalid = client.patch(
        f"{first_path}/replace-image",
        files={"image": ("broken.png", b"bad", "image/png")},
    )
    assert invalid.status_code == 422
    assert client.get(first["image_url"]).content == cropped_png_bytes

    replaced = client.patch(
        f"{first_path}/replace-image",
        files={"image": ("good.png", png_bytes, "image/png")},
    )
    assert replaced.status_code == 200
    assert replaced.json()["id"] == first["id"]
    assert replaced.json()["student_identifier"] == "A"
    assert replaced.json()["quality_gate_status"] == "APPROVED"
    assert client.get(first["image_url"]).content == png_bytes

    assert client.delete(first_path).status_code == 409
    second_path = f"/api/v1/submissions/{second['id']}"
    assert client.delete(second_path).status_code == 204
    assert client.get(second["image_url"]).status_code == 404


def test_rejected_submission_can_be_replaced_with_another_rejection(
    client: TestClient, png_bytes: bytes, cropped_png_bytes: bytes, dark_png_bytes: bytes
) -> None:
    exam_id = publish_exam(client)
    response = client.post(
        f"/api/v1/exams/{exam_id}/submissions/batch",
        files=[
            ("images", ("cropped.png", cropped_png_bytes, "image/png")),
            ("student_identifiers", (None, "A")),
        ],
    )
    submission = response.json()["items"][0]["submission"]
    replaced = client.patch(
        f"/api/v1/submissions/{submission['id']}/replace-image",
        files={"image": ("dark.png", dark_png_bytes, "image/png")},
    )
    assert replaced.status_code == 200
    assert replaced.json()["quality_failure_reasons"] == ["TOO_DARK"]
    assert client.delete(f"/api/v1/submissions/{submission['id']}").status_code == 204


def test_replacement_gate_failure_preserves_the_existing_submission(
    client: TestClient,
    cropped_png_bytes: bytes,
    png_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    exam_id = publish_exam(client)
    batch = client.post(
        f"/api/v1/exams/{exam_id}/submissions/batch",
        files=[
            ("images", ("cropped.png", cropped_png_bytes, "image/png")),
            ("student_identifiers", (None, "A")),
        ],
    )
    submission = batch.json()["items"][0]["submission"]

    class FailingGate:
        def evaluate(self, _image: ImageInput) -> QualityGateResult:
            raise RuntimeError("gate unavailable")

    monkeypatch.setitem(
        client.app.dependency_overrides,
        main.get_image_quality_gate,
        lambda: FailingGate(),
    )
    replaced = client.patch(
        f"/api/v1/submissions/{submission['id']}/replace-image",
        files={"image": ("valid.png", png_bytes, "image/png")},
    )

    assert replaced.status_code == 503
    assert replaced.json()["code"] == "DEPENDENCY_UNAVAILABLE"
    current = client.get(f"/api/v1/submissions/{submission['id']}").json()
    assert current["quality_gate_status"] == "REJECTED"
    assert current["quality_failure_reasons"] == ["CROPPED"]
    assert client.get(submission["image_url"]).content == cropped_png_bytes


def test_concurrent_replacements_commit_only_one_new_image(
    tmp_path: Path, png_bytes: bytes, cropped_png_bytes: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    database_engine = create_engine(
        f"sqlite:///{tmp_path / 'replace-race.db'}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(database_engine, "connect")
    def enable_foreign_keys(connection, _record) -> None:
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(database_engine)
    test_sessions = sessionmaker(bind=database_engine, expire_on_commit=False)

    def override_session() -> Generator[Session, None, None]:
        with test_sessions() as session:
            yield session

    settings = Settings(storage_root=tmp_path / "storage")
    storage = main.LocalImageStorage(settings.storage_root)
    monkeypatch.setattr(main, "storage", storage)
    monkeypatch.setitem(main.app.dependency_overrides, get_session, override_session)
    monkeypatch.setitem(main.app.dependency_overrides, get_settings, lambda: settings)

    class BarrierGate:
        def evaluate(self, image: ImageInput) -> QualityGateResult:
            return QualityGateResult("1", "race-test", "APPROVED", (), {})

    with TestClient(main.app, raise_server_exceptions=False) as test_client:
        exam_id = publish_exam(test_client)
        batch = test_client.post(
            f"/api/v1/exams/{exam_id}/submissions/batch",
            files=[
                ("images", ("cropped.png", cropped_png_bytes, "image/png")),
                ("student_identifiers", (None, "A")),
            ],
        )
        assert batch.status_code == 200
        submission = batch.json()["items"][0]["submission"]
        gate = BarrierGate()
        monkeypatch.setitem(
            main.app.dependency_overrides,
            main.get_image_quality_gate,
            lambda: gate,
        )

        def replace_image() -> int:
            with TestClient(main.app, raise_server_exceptions=False) as request_client:
                response = request_client.patch(
                    f"/api/v1/submissions/{submission['id']}/replace-image",
                    files={"image": ("replacement.png", png_bytes, "image/png")},
                )
            return response.status_code

        with ThreadPoolExecutor(max_workers=2) as executor:
            statuses = sorted(executor.map(lambda _index: replace_image(), range(2)))

        assert statuses == [200, 409]
        current = test_client.get(f"/api/v1/submissions/{submission['id']}").json()
        assert current["quality_gate_status"] == "APPROVED"
        assert len(list(settings.storage_root.iterdir())) == 1

    database_engine.dispose()


def test_upload_quality_evaluation_is_limited_to_one_per_process(
    tmp_path: Path, png_bytes: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    database_engine = create_engine(
        f"sqlite:///{tmp_path / 'quality-gate-concurrency.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(database_engine)
    test_sessions = sessionmaker(bind=database_engine, expire_on_commit=False)

    def override_session() -> Generator[Session, None, None]:
        with test_sessions() as session:
            yield session

    settings = Settings(storage_root=tmp_path / "storage")
    monkeypatch.setattr(main, "storage", main.LocalImageStorage(settings.storage_root))
    monkeypatch.setitem(main.app.dependency_overrides, get_session, override_session)
    monkeypatch.setitem(main.app.dependency_overrides, get_settings, lambda: settings)
    lock = Lock()
    active_evaluations = 0
    peak_evaluations = 0

    class CountingGate:
        def evaluate(self, _image: ImageInput) -> QualityGateResult:
            nonlocal active_evaluations, peak_evaluations
            with lock:
                active_evaluations += 1
                peak_evaluations = max(peak_evaluations, active_evaluations)
            sleep(0.05)
            with lock:
                active_evaluations -= 1
            return QualityGateResult("1", "concurrency-test", "APPROVED", (), {})

    gate = CountingGate()
    monkeypatch.setitem(main.app.dependency_overrides, main.get_image_quality_gate, lambda: gate)
    start_requests = Barrier(2)

    with TestClient(main.app, raise_server_exceptions=False) as setup_client:
        exam_id = publish_exam(setup_client)

        def upload(index: int) -> int:
            with TestClient(main.app, raise_server_exceptions=False) as request_client:
                start_requests.wait()
                response = request_client.post(
                    f"/api/v1/exams/{exam_id}/submissions",
                    data={"student_identifier": f"SINTETICO-{index}"},
                    files={"image": (f"scan-{index}.png", png_bytes, "image/png")},
                )
            return response.status_code

        with ThreadPoolExecutor(max_workers=2) as executor:
            statuses = list(executor.map(upload, range(2)))

    assert statuses == [201, 201]
    assert peak_evaluations == 1
    database_engine.dispose()


def test_replace_image_rejects_non_multipart_requests(client: TestClient) -> None:
    response = client.patch(
        "/api/v1/submissions/00000000-0000-4000-8000-000000000001/replace-image",
        json={"image": "not multipart"},
    )
    assert response.status_code == 415
    assert response.json()["code"] == "UNSUPPORTED_MEDIA_TYPE"


def test_batch_rejects_declared_body_above_global_limit(client: TestClient) -> None:
    response = client.post(
        "/api/v1/exams/00000000-0000-4000-8000-000000000001/submissions/batch",
        content=b"",
        headers={
            "Content-Type": "multipart/form-data; boundary=synthetic",
            "Content-Length": str(51 * 1024 * 1024 + 1),
        },
    )
    assert response.status_code == 413
    assert response.json()["code"] == "UPLOAD_TOO_LARGE"


def test_replace_image_rejects_body_above_individual_limit(client: TestClient) -> None:
    response = client.patch(
        "/api/v1/submissions/00000000-0000-4000-8000-000000000001/replace-image",
        content=b"",
        headers={
            "Content-Type": "multipart/form-data; boundary=synthetic",
            "Content-Length": str(11 * 1024 * 1024 + 1),
        },
    )
    assert response.status_code == 413
    assert response.json()["code"] == "UPLOAD_TOO_LARGE"


def test_batch_rejects_more_than_twenty_files_without_creating_submissions(
    client: TestClient, png_bytes: bytes
) -> None:
    exam_id = publish_exam(client)
    files = [("images", (f"photo-{index}.png", png_bytes, "image/png")) for index in range(21)]
    files.extend(("student_identifiers", (None, f"student-{index}")) for index in range(21))
    response = client.post(
        f"/api/v1/exams/{exam_id}/submissions/batch",
        files=files,
    )
    assert response.status_code == 422
    assert client.get(f"/api/v1/exams/{exam_id}/submissions").json()["total"] == 0

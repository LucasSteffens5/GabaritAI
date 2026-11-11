from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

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
        (question["question_number"], question["options_count"], question["answer_key"])
        for question in response.json()["questions"]
    ] == [(1, 5, None), (2, 5, None), (3, 5, None)]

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


def test_upload_returns_pending_submission_and_serves_image(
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
    assert payload["quality_gate_status"] == "PENDING"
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


def test_readiness_does_not_expose_storage_paths(client: TestClient) -> None:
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


def test_pagination_and_invalid_uuid_use_error_envelope(client: TestClient) -> None:
    create_exam(client)
    result = client.get("/api/v1/exams?limit=1&offset=0")
    assert result.status_code == 200
    assert result.json()["total"] == 1
    assert client.get("/api/v1/exams/not-a-uuid").json()["code"] == "VALIDATION_ERROR"
    missing = client.get("/api/v1/exams/00000000-0000-4000-8000-000000000099")
    assert missing.status_code == 404
    assert set(missing.json()) == {"code", "message", "details", "request_id"}

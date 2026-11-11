from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

import gabaritai.main as main
from gabaritai.config import Settings, get_settings
from gabaritai.models import Submission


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


def test_exam_invalid_question_replacement_is_atomic(client: TestClient) -> None:
    exam_id = create_exam(client)
    original = client.put(
        f"/api/v1/exams/{exam_id}/questions",
        json={"questions": [{"question_number": 1, "answer_key": "A"}]},
    ).json()["questions"][0]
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
    assert persisted == [original]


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

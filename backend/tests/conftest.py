from collections.abc import Callable, Generator
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import gabaritai.main as main
from gabaritai.database import Base, get_session, register_sqlite_casefold
from gabaritai.grading import GradingEngineService, GradingQuestion
from gabaritai.schemas import GradingResult
from gabaritai.services import LocalImageStorage
from gabaritai.worker import claim_next_job, process_job


class FixedTestAnswerReader:
    def grade(self, image_key: str, questions: list[GradingQuestion]) -> list[GradingResult]:
        del image_key
        return [
            GradingResult(
                question_number=question.question_number,
                read_option="B",
                confidence=0.6,
                is_uncertain=True,
                uncertainty_reason="Confirme a sugestão na foto.",
                model_version="test-checkpoints",
                suggestion_source="yolo_boxes",
                ocr_was_run=True,
            )
            for question in questions
        ]


@pytest.fixture(autouse=True)
def fixed_test_answer_reader() -> Generator[None, None, None]:
    main.app.dependency_overrides[main.get_grading_service] = lambda: GradingEngineService(
        FixedTestAnswerReader()
    )
    yield


@pytest.fixture
def testing_sessions(tmp_path: Path) -> Generator[sessionmaker[Session], None, None]:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    register_sqlite_casefold(engine)

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record) -> None:
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)

    yield sessions
    engine.dispose()


@pytest.fixture
def client(
    testing_sessions: sessionmaker[Session], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient, None, None]:
    def override_session() -> Generator[Session, None, None]:
        with testing_sessions() as session:
            yield session

    main.app.dependency_overrides[get_session] = override_session
    monkeypatch.setattr("gabaritai.main.storage", LocalImageStorage(tmp_path / "images"))
    with TestClient(main.app, raise_server_exceptions=False) as test_client:
        yield test_client
    main.app.dependency_overrides.clear()


@pytest.fixture
def process_grading_jobs(
    client: TestClient, testing_sessions: sessionmaker[Session]
) -> Generator[Callable[[], None], None, None]:
    def process_queued_jobs() -> None:
        while (job := claim_next_job(testing_sessions)) is not None:
            grading = client.app.dependency_overrides[main.get_grading_service]()
            process_job(*job, grading, sessions=testing_sessions)

    yield process_queued_jobs


@pytest.fixture
def png_bytes() -> bytes:
    buffer = BytesIO()
    photo = Image.new("RGB", (800, 1000), (65, 78, 63))
    draw = ImageDraw.Draw(photo)
    draw.rectangle((120, 70, 680, 930), fill=(245, 245, 240))
    for line in range(7):
        y = 135 + line * 95
        draw.line((170, y, 630, y), fill=(35, 38, 42), width=7)
        draw.line((170, y + 17, 540, y + 17), fill=(70, 75, 78), width=3)
    for question in range(4):
        for option in range(4):
            x = 170 + option * 45
            y = 175 + question * 155
            draw.ellipse((x, y, x + 18, y + 18), outline=(20, 20, 20), width=2)
    photo.save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.fixture
def dark_png_bytes() -> bytes:
    buffer = BytesIO()
    photo = Image.new("RGB", (800, 1000), (210, 210, 210))
    draw = ImageDraw.Draw(photo)
    draw.rectangle((120, 70, 680, 930), fill=(60, 60, 60))
    for line in range(7):
        y = 135 + line * 95
        draw.line((170, y, 630, y), fill=(20, 20, 20), width=7)
        draw.line((170, y + 17, 540, y + 17), fill=(30, 30, 30), width=3)
    photo.save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.fixture
def cropped_png_bytes() -> bytes:
    buffer = BytesIO()
    photo = Image.new("RGB", (800, 1000), (65, 78, 63))
    draw = ImageDraw.Draw(photo)
    draw.rectangle((0, 70, 680, 930), fill=(245, 245, 240))
    draw.line((70, 135, 630, 135), fill=(35, 38, 42), width=7)
    photo.save(buffer, format="PNG")
    return buffer.getvalue()

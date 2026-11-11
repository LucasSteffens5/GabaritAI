import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, File, Form, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from sqlalchemy import select, text
from sqlalchemy.orm import Session, selectinload
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import RequestResponseEndpoint

from gabaritai.config import Settings, get_settings
from gabaritai.database import SessionLocal, engine, get_session
from gabaritai.models import Exam, Submission
from gabaritai.schemas import (
    AnswerKeyReplace,
    ApiError,
    ErrorDetail,
    ErrorResponse,
    ExamCreate,
    ExamDetail,
    ExamPage,
    QuestionsReplace,
    SubmissionDetail,
    SubmissionPage,
    SubmissionSummary,
)
from gabaritai.services import (
    LocalImageStorage,
    list_exams,
    list_submissions,
    publish_exam,
    replace_answer_key,
    replace_questions,
)
from gabaritai.services import (
    create_exam as create_exam_record,
)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    yield
    engine.dispose()


ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    status: {"model": ErrorResponse, "description": description}
    for status, description in {
        404: "Recurso inexistente.",
        409: "Conflito com o estado atual.",
        413: "Upload acima do limite.",
        415: "Tipo de conteúdo não aceito.",
        422: "Dados inválidos.",
        503: "Banco ou storage indisponível.",
        500: "Falha interna sem detalhes sensíveis.",
    }.items()
}
app = FastAPI(
    title="GabaritAI API",
    version="1.0.0",
    lifespan=lifespan,
    responses=ERROR_RESPONSES,
)
settings = get_settings()
logger = logging.getLogger(__name__)
storage = LocalImageStorage(settings.storage_root)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT"],
    allow_headers=["Content-Type", "X-Request-ID"],
)


@app.middleware("http")
async def request_id_middleware(request: Request, call_next: RequestResponseEndpoint) -> Response:
    request_id = str(uuid4())
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


@app.exception_handler(ApiError)
async def api_error_handler(request: Request, error: ApiError) -> Response:
    payload = ErrorResponse(
        code=error.code,
        message=error.message,
        details=[ErrorDetail(**detail) for detail in error.details],
        request_id=request.state.request_id,
    )
    return Response(
        payload.model_dump_json(), status_code=error.status_code, media_type="application/json"
    )


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, _error: Exception) -> Response:
    payload = ErrorResponse(
        code="INTERNAL_ERROR",
        message="Ocorreu um erro interno.",
        details=[],
        request_id=request.state.request_id,
    )
    return Response(payload.model_dump_json(), status_code=500, media_type="application/json")


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(request: Request, error: StarletteHTTPException) -> Response:
    status = error.status_code
    code = {
        404: "NOT_FOUND",
        409: "STATE_CONFLICT",
        413: "UPLOAD_TOO_LARGE",
        415: "UNSUPPORTED_MEDIA_TYPE",
    }.get(status, "HTTP_ERROR")
    message = (
        "O recurso não foi encontrado."
        if status == 404
        else "Não foi possível concluir a requisição."
    )
    payload = ErrorResponse(
        code=code, message=message, details=[], request_id=request.state.request_id
    )
    return Response(payload.model_dump_json(), status_code=status, media_type="application/json")


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, error: RequestValidationError) -> Response:
    errors = error.errors()
    details = [
        ErrorDetail(
            field=".".join(str(part) for part in item.get("loc", ())[1:]) or None,
            code=str(item.get("type", "invalid")),
            message="Valor inválido.",
        )
        for item in errors
    ]
    payload = ErrorResponse(
        code="VALIDATION_ERROR",
        message="Revise os dados enviados.",
        details=details,
        request_id=request.state.request_id,
    )
    return Response(payload.model_dump_json(), status_code=422, media_type="application/json")


@app.get("/api/v1/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/v1/ready")
def ready() -> dict[str, str]:
    try:
        with SessionLocal() as session:
            session.execute(text("SELECT 1"))
        storage.check()
    except Exception as error:
        raise ApiError(503, "DEPENDENCY_UNAVAILABLE", "Banco ou storage indisponível.") from error
    return {"status": "ready"}


def exam_detail(exam: Exam) -> ExamDetail:
    exam.questions.sort(key=lambda question: question.question_number)
    return ExamDetail.model_validate(exam)


@app.post("/api/v1/exams", response_model=ExamDetail, status_code=201)
def create_exam(
    payload: ExamCreate, response: Response, session: Session = Depends(get_session)
) -> ExamDetail:
    exam = create_exam_record(session, payload)
    response.headers["Location"] = f"/api/v1/exams/{exam.id}"
    return exam_detail(exam)


@app.get("/api/v1/exams", response_model=ExamPage)
def exams(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
) -> ExamPage:
    items, total = list_exams(session, limit, offset)
    return ExamPage(
        items=[exam_detail(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@app.get("/api/v1/exams/{exam_id}", response_model=ExamDetail)
def exam_by_id(exam_id: UUID, session: Session = Depends(get_session)) -> ExamDetail:
    exam = session.scalar(
        select(Exam).where(Exam.id == str(exam_id)).options(selectinload(Exam.questions))
    )
    if exam is None:
        raise ApiError(404, "NOT_FOUND", "Prova não encontrada.")
    return exam_detail(exam)


@app.put("/api/v1/exams/{exam_id}/questions", response_model=ExamDetail)
def questions_replace(
    exam_id: UUID, payload: QuestionsReplace, session: Session = Depends(get_session)
) -> ExamDetail:
    return exam_detail(replace_questions(session, str(exam_id), payload.questions))


@app.put("/api/v1/exams/{exam_id}/answer-key", response_model=ExamDetail)
def answer_key_replace(
    exam_id: UUID, payload: AnswerKeyReplace, session: Session = Depends(get_session)
) -> ExamDetail:
    return exam_detail(replace_answer_key(session, str(exam_id), payload.questions))


@app.post("/api/v1/exams/{exam_id}/publish", response_model=ExamDetail)
def exam_publish(exam_id: UUID, session: Session = Depends(get_session)) -> ExamDetail:
    return exam_detail(publish_exam(session, str(exam_id)))


@app.post("/api/v1/exams/{exam_id}/submissions", response_model=SubmissionDetail, status_code=201)
async def submission_create(
    exam_id: UUID,
    student_identifier: str = Form(min_length=1, max_length=200),
    image: UploadFile = File(...),
    session: Session = Depends(get_session),
    app_settings: Settings = Depends(get_settings),
) -> SubmissionDetail:
    exam = session.get(Exam, str(exam_id))
    if exam is None:
        raise ApiError(404, "NOT_FOUND", "Prova não encontrada.")
    if exam.status != "PUBLISHED":
        raise ApiError(
            409, "STATE_CONFLICT", "A prova precisa estar publicada para receber envios."
        )
    try:
        content = await image.read(app_settings.max_upload_bytes + 1)
    finally:
        await image.close()
    from gabaritai.services import validate_image

    media_type = validate_image(content, image.content_type, app_settings)
    student_identifier = student_identifier.strip()
    if not student_identifier:
        raise ApiError(422, "VALIDATION_ERROR", "Informe o nome ou identificador do aluno.")
    saved = storage.save(content, media_type)
    submission = Submission(
        exam_id=exam.id,
        student_identifier=student_identifier,
        image_key=saved.key,
        quality_gate_status="PENDING",
        quality_failure_reasons=[],
        grading_status="PENDING_AI",
    )
    session.add(submission)
    try:
        session.commit()
        session.refresh(submission)
    except Exception:
        session.rollback()
        try:
            storage.delete(saved.key)
        except Exception:
            logger.exception(
                "Failed to clean up stored image key %s after database failure", saved.key
            )
        raise
    return SubmissionDetail(
        id=submission.id,
        exam_id=submission.exam_id,
        student_identifier=submission.student_identifier,
        image_url=f"/api/v1/submissions/{submission.id}/image",
        quality_gate_status=submission.quality_gate_status,
        quality_failure_reasons=submission.quality_failure_reasons,
        grading_status=submission.grading_status,
        created_at=submission.created_at,
        updated_at=submission.updated_at,
        answers=[],
    )


@app.get("/api/v1/exams/{exam_id}/submissions", response_model=SubmissionPage)
def submissions(
    exam_id: UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
) -> SubmissionPage:
    items, total = list_submissions(session, str(exam_id), limit, offset)
    summaries = [
        SubmissionSummary(
            id=item.id,
            exam_id=item.exam_id,
            student_identifier=item.student_identifier,
            image_url=f"/api/v1/submissions/{item.id}/image",
            quality_gate_status=item.quality_gate_status,
            quality_failure_reasons=item.quality_failure_reasons,
            grading_status=item.grading_status,
            created_at=item.created_at,
            updated_at=item.updated_at,
        )
        for item in items
    ]
    return SubmissionPage(items=summaries, total=total, limit=limit, offset=offset)


@app.get("/api/v1/submissions/{submission_id}", response_model=SubmissionDetail)
def submission_by_id(
    submission_id: UUID, session: Session = Depends(get_session)
) -> SubmissionDetail:
    item = session.scalar(
        select(Submission)
        .where(Submission.id == str(submission_id))
        .options(selectinload(Submission.answers))
    )
    if item is None:
        raise ApiError(404, "NOT_FOUND", "Envio não encontrado.")
    return SubmissionDetail(
        id=item.id,
        exam_id=item.exam_id,
        student_identifier=item.student_identifier,
        image_url=f"/api/v1/submissions/{item.id}/image",
        quality_gate_status=item.quality_gate_status,
        quality_failure_reasons=item.quality_failure_reasons,
        grading_status=item.grading_status,
        created_at=item.created_at,
        updated_at=item.updated_at,
        answers=item.answers,
    )


@app.get("/api/v1/submissions/{submission_id}/image")
def submission_image(submission_id: UUID, session: Session = Depends(get_session)) -> Response:
    item = session.get(Submission, str(submission_id))
    if item is None:
        raise ApiError(404, "NOT_FOUND", "Envio não encontrado.")
    with storage.open(item.image_key) as file:
        content = file.read()
    media_type = "image/png" if item.image_key.endswith(".png") else "image/jpeg"
    return Response(
        content,
        media_type=media_type,
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"},
    )

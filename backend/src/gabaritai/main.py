import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, File, Form, Path, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from sqlalchemy import select, text
from sqlalchemy.orm import Session, selectinload
from starlette.datastructures import UploadFile as StarletteUploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import RequestResponseEndpoint

from gabaritai.config import Settings, get_settings
from gabaritai.database import SessionLocal, engine, get_session
from gabaritai.grading import GradingEngineService, StubGradingEngine
from gabaritai.models import Exam, Submission
from gabaritai.results import list_results, results_summary, submission_result_detail
from gabaritai.schemas import (
    AnswerKeyReplace,
    ApiError,
    BatchSubmissionItem,
    BatchSubmissionResult,
    ErrorDetail,
    ErrorResponse,
    ExamCreate,
    ExamDetail,
    ExamPage,
    ExamResultsPage,
    ExamResultsSummary,
    GradeBatchResult,
    QuestionsReplace,
    ResolveAnswer,
    ResultStatus,
    ReviewQueue,
    SubmissionDetail,
    SubmissionPage,
    SubmissionResultDetail,
    SubmissionSummary,
)
from gabaritai.services import (
    IImageQualityGate,
    LocalImageStorage,
    StubImageQualityGate,
    list_exams,
    list_submissions,
    publish_exam,
    replace_answer_key,
    replace_questions,
)
from gabaritai.services import (
    create_exam as create_exam_record,
)
from gabaritai.submission_uploads import SubmissionImage, SubmissionUploadService
from gabaritai.upload_limits import (
    MAX_BATCH_BYTES,
    MAX_BATCH_FILES,
    MULTIPART_MARGIN_BYTES,
    BatchBodyLimitMiddleware,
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
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "X-Request-ID"],
)
app.add_middleware(
    BatchBodyLimitMiddleware,
    single_upload_limit=settings.max_upload_bytes + MULTIPART_MARGIN_BYTES,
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


def get_grading_service() -> GradingEngineService:
    return GradingEngineService(StubGradingEngine())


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


@app.get("/api/v1/exams/{exam_id}/results-summary", response_model=ExamResultsSummary)
def exam_results_summary(
    exam_id: UUID, session: Session = Depends(get_session)
) -> ExamResultsSummary:
    return results_summary(session, str(exam_id))


@app.get("/api/v1/exams/{exam_id}/results", response_model=ExamResultsPage)
def exam_results(
    exam_id: UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status: ResultStatus | None = Query(default=None),
    q: str | None = Query(default=None),
    session: Session = Depends(get_session),
) -> ExamResultsPage:
    query = q.strip() if q is not None else None
    if query is not None and len(query) > 200:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "Revise os dados enviados.",
            [
                {
                    "field": "q",
                    "code": "string_too_long",
                    "message": "O termo deve ter até 200 caracteres.",
                }
            ],
        )
    return list_results(session, str(exam_id), limit, offset, status, query or None)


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
        final_grade=submission.final_grade,
        created_at=submission.created_at,
        updated_at=submission.updated_at,
        answers=[],
    )


def get_image_quality_gate() -> IImageQualityGate:
    return StubImageQualityGate()


def get_submission_upload_service(
    gate: IImageQualityGate = Depends(get_image_quality_gate),
    app_settings: Settings = Depends(get_settings),
) -> SubmissionUploadService:
    return SubmissionUploadService(storage, gate, app_settings)


def submission_summary(item: Submission) -> SubmissionSummary:
    return SubmissionSummary(
        id=item.id,
        exam_id=item.exam_id,
        student_identifier=item.student_identifier,
        image_url=f"/api/v1/submissions/{item.id}/image",
        quality_gate_status=item.quality_gate_status,
        quality_failure_reasons=item.quality_failure_reasons,
        grading_status=item.grading_status,
        final_grade=item.final_grade,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


@app.post(
    "/api/v1/exams/{exam_id}/submissions/batch",
    response_model=BatchSubmissionResult,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["images", "student_identifiers"],
                        "properties": {
                            "images": {
                                "type": "array",
                                "items": {"type": "string", "format": "binary"},
                            },
                            "student_identifiers": {
                                "type": "array",
                                "items": {"type": "string"},
                            },
                        },
                    }
                }
            },
        }
    },
)
async def submission_batch(
    exam_id: UUID,
    request: Request,
    session: Session = Depends(get_session),
    uploads: SubmissionUploadService = Depends(get_submission_upload_service),
) -> BatchSubmissionResult:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "multipart/form-data":
        raise ApiError(415, "UNSUPPORTED_MEDIA_TYPE", "Envie os arquivos em multipart/form-data.")
    try:
        form = await request.form(max_files=MAX_BATCH_FILES, max_fields=MAX_BATCH_FILES)
    except Exception as error:
        raise ApiError(422, "VALIDATION_ERROR", "O formulário multipart é inválido.") from error

    try:
        images = [
            value for value in form.getlist("images") if isinstance(value, StarletteUploadFile)
        ]
        identifiers = [
            value for value in form.getlist("student_identifiers") if isinstance(value, str)
        ]
        if (
            not images
            or len(images) > MAX_BATCH_FILES
            or len(images) != len(identifiers)
            or len(form.multi_items()) != 2 * len(images)
        ):
            raise ApiError(422, "VALIDATION_ERROR", "Informe um identificador por foto.")
        if sum(image.size or 0 for image in images) > MAX_BATCH_BYTES:
            raise ApiError(413, "UPLOAD_TOO_LARGE", "As imagens excedem o limite total de 50 MiB.")
        entries = [
            (SubmissionImage(image.file, image.content_type, image.filename), identifier)
            for image, identifier in zip(images, identifiers, strict=True)
        ]
        saved, errors = uploads.batch(session, str(exam_id), entries)
    finally:
        await form.close()

    return BatchSubmissionResult(
        items=[
            BatchSubmissionItem(index=index, submission=submission_summary(item))
            for index, item in saved
        ],
        errors=errors,
    )


@app.patch(
    "/api/v1/submissions/{submission_id}/replace-image",
    response_model=SubmissionDetail,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["image"],
                        "properties": {"image": {"type": "string", "format": "binary"}},
                    }
                }
            },
        }
    },
)
async def submission_replace_image(
    submission_id: UUID,
    request: Request,
    session: Session = Depends(get_session),
    uploads: SubmissionUploadService = Depends(get_submission_upload_service),
) -> SubmissionDetail:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "multipart/form-data":
        raise ApiError(415, "UNSUPPORTED_MEDIA_TYPE", "Envie a foto em multipart/form-data.")
    try:
        form = await request.form(max_files=1, max_fields=0)
    except Exception as error:
        raise ApiError(422, "VALIDATION_ERROR", "O formulário multipart é inválido.") from error
    try:
        image = form.get("image")
        if not isinstance(image, StarletteUploadFile) or len(form.multi_items()) != 1:
            raise ApiError(422, "VALIDATION_ERROR", "Envie uma única foto para substituição.")
        item = uploads.replace_image(
            session,
            str(submission_id),
            SubmissionImage(image.file, image.content_type, image.filename),
        )
    finally:
        await form.close()
    return SubmissionDetail(**submission_summary(item).model_dump(), answers=[])


@app.delete("/api/v1/submissions/{submission_id}", status_code=204)
def submission_delete(
    submission_id: UUID,
    session: Session = Depends(get_session),
    uploads: SubmissionUploadService = Depends(get_submission_upload_service),
) -> Response:
    uploads.delete(session, str(submission_id))
    return Response(status_code=204)


@app.get("/api/v1/exams/{exam_id}/submissions", response_model=SubmissionPage)
def submissions(
    exam_id: UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
) -> SubmissionPage:
    items, total = list_submissions(session, str(exam_id), limit, offset)
    summaries = [submission_summary(item) for item in items]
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
        final_grade=item.final_grade,
        created_at=item.created_at,
        updated_at=item.updated_at,
        answers=item.answers,
    )


@app.get(
    "/api/v1/submissions/{submission_id}/detail",
    response_model=SubmissionResultDetail,
)
def submission_result_by_id(
    submission_id: UUID, session: Session = Depends(get_session)
) -> SubmissionResultDetail:
    return submission_result_detail(session, str(submission_id))


@app.post("/api/v1/exams/{exam_id}/grade-batch", response_model=GradeBatchResult)
def grade_batch(
    exam_id: UUID,
    session: Session = Depends(get_session),
    grading: GradingEngineService = Depends(get_grading_service),
) -> GradeBatchResult:
    counts = grading.grade_batch(session, str(exam_id))
    return GradeBatchResult(**counts.__dict__)


@app.get("/api/v1/exams/{exam_id}/review-queue", response_model=ReviewQueue)
def review_queue(
    exam_id: UUID,
    session: Session = Depends(get_session),
    grading: GradingEngineService = Depends(get_grading_service),
) -> ReviewQueue:
    return grading.review_queue(session, str(exam_id))


@app.patch(
    "/api/v1/submissions/{submission_id}/answers/{question_number}/resolve",
    response_model=SubmissionDetail,
)
def answer_resolve(
    submission_id: UUID,
    payload: ResolveAnswer,
    question_number: int = Path(ge=1),
    session: Session = Depends(get_session),
    grading: GradingEngineService = Depends(get_grading_service),
) -> SubmissionDetail:
    item = grading.resolve(session, str(submission_id), question_number, payload.decision)
    return SubmissionDetail(**submission_summary(item).model_dump(), answers=item.answers)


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

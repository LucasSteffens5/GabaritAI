from __future__ import annotations

import asyncio
import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Annotated

import cv2
import numpy as np
from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.database import Base, DATA_DIR, SessionLocal, engine, get_db
from app.domain.exams import validate_unique_printed_numbers
from app.domain.grading import calculate_grade
from app.domain.quality import can_approve_photo, clean_approval_details, validate_image_version
from app.domain.results import finalize_answers
from app.domain.uploads import MAX_BATCH_BYTES, MAX_BATCH_FILES, MAX_FILE_BYTES, validate_photo
from app.inference.reader import RfDetrReader
from app.models import Batch, Exam, Question, Submission, utc_now
from app.settings import AUTOMATION_THRESHOLD

IMAGE_DIR = DATA_DIR / "images"
IMAGE_DIR.mkdir(parents=True, exist_ok=True)
WEIGHTS_PATH = Path(os.getenv("GABARITAI_WEIGHTS", "/weights/weights.pt"))
reader = RfDetrReader(WEIGHTS_PATH)


class ExamCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    question_count: int = Field(gt=0, le=200)
    option_count: int = Field(default=4, ge=2, le=26)


class QuestionInput(BaseModel):
    position: int = Field(gt=0)
    printed_number: int = Field(gt=0)
    option_count: int = Field(ge=2, le=26)
    correct_answer: str | None = Field(default=None, min_length=1, max_length=1)


class ExamUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    questions: list[QuestionInput] = Field(min_length=1, max_length=200)


class LinkDecision(BaseModel):
    question_number: int
    found: bool
    bbox: list[float] | None = None


class LinksInput(BaseModel):
    image_version: int
    decisions: list[LinkDecision]


class AnswerInput(BaseModel):
    image_version: int
    answer: str = Field(min_length=1, max_length=7)


class AnswerDecision(BaseModel):
    question_number: int = Field(gt=0)
    answer: str = Field(min_length=1, max_length=7)


class AnswersInput(BaseModel):
    image_version: int
    decisions: list[AnswerDecision] = Field(min_length=1, max_length=200)


class ApprovalInput(BaseModel):
    image_version: int
    responsible: str = Field(min_length=2, max_length=120)
    justification: str = Field(min_length=8, max_length=500)


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as session:
        session.query(Submission).filter(Submission.status == "processando").update(
            {Submission.status: "na_fila"}, synchronize_session=False
        )
        session.commit()
    worker_task = asyncio.create_task(_process_queue())
    yield
    worker_task.cancel()
    try:
        await worker_task
    except asyncio.CancelledError:
        pass


app = FastAPI(title="GabaritAI", version="0.1.0", lifespan=lifespan)


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "reader_ready": WEIGHTS_PATH.is_file(),
        "reader_loaded": reader.loaded,
        "reader_error": reader.error,
        "mode": "CPU",
        "automation_threshold": AUTOMATION_THRESHOLD,
        "threshold_is_experimental": True,
    }


@app.get("/api/exams")
def list_exams(db: Session = Depends(get_db)):
    exams = db.scalars(select(Exam).options(selectinload(Exam.questions)).order_by(Exam.created_at.desc())).all()
    return [_exam_dict(exam) for exam in exams]


@app.post("/api/exams", status_code=201)
def create_exam(payload: ExamCreate, db: Session = Depends(get_db)):
    title = payload.title.strip()
    if not title:
        raise HTTPException(422, "Informe o título da prova.")
    exam = Exam(title=title)
    exam.questions = [
        Question(position=index, printed_number=index, option_count=payload.option_count)
        for index in range(1, payload.question_count + 1)
    ]
    db.add(exam)
    db.commit()
    db.refresh(exam)
    return _exam_dict(exam)


@app.get("/api/exams/{exam_id}")
def get_exam(exam_id: int, db: Session = Depends(get_db)):
    exam = _get_exam(db, exam_id)
    return _exam_dict(exam)


@app.put("/api/exams/{exam_id}")
def update_exam(exam_id: int, payload: ExamUpdate, db: Session = Depends(get_db)):
    exam = _get_exam(db, exam_id)
    if exam.published:
        raise HTTPException(409, "O gabarito publicado está bloqueado.")
    title = payload.title.strip()
    questions = sorted(payload.questions, key=lambda item: item.position)
    if not title or [item.position for item in questions] != list(range(1, len(questions) + 1)):
        raise HTTPException(422, "Revise o título e a numeração das questões.")
    numbers = [item.printed_number for item in questions]
    try:
        validate_unique_printed_numbers(numbers)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    for item in questions:
        valid_letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"[: item.option_count]
        if item.correct_answer is not None and item.correct_answer not in valid_letters:
            raise HTTPException(422, f"A resposta da questão {item.printed_number} não é válida.")
    exam.title = title
    exam.questions.clear()
    db.flush()
    exam.questions = [
        Question(
            position=item.position,
            printed_number=item.printed_number,
            option_count=item.option_count,
            correct_answer=item.correct_answer,
        )
        for item in questions
    ]
    db.commit()
    return _exam_dict(_get_exam(db, exam_id))


@app.post("/api/exams/{exam_id}/publish")
def publish_exam(exam_id: int, db: Session = Depends(get_db)):
    exam = _get_exam(db, exam_id)
    if not exam.questions or any(question.correct_answer is None for question in exam.questions):
        raise HTTPException(422, "Preencha o gabarito de todas as questões antes de publicar.")
    exam.published = True
    db.commit()
    return _exam_dict(exam)


@app.post("/api/exams/{exam_id}/batches", status_code=201)
async def create_batch(
    exam_id: int,
    files: Annotated[list[UploadFile], File()],
    students: Annotated[list[str], Form()],
    db: Session = Depends(get_db),
):
    exam = _get_exam(db, exam_id)
    if not exam.published:
        raise HTTPException(409, "Publique o gabarito antes de enviar fotos.")
    if not 1 <= len(files) <= MAX_BATCH_FILES or len(students) != len(files):
        raise HTTPException(422, "Envie de 1 a 20 fotos com um identificador para cada aluno.")
    payloads = []
    total_bytes = 0
    for upload in files:
        data = await upload.read(MAX_FILE_BYTES + 1)
        total_bytes += len(data)
        payloads.append(data)
        if total_bytes > MAX_BATCH_BYTES:
            raise HTTPException(413, "O lote excede 50 MiB. Divida as fotos em lotes menores.")
    batch_id = str(uuid.uuid4())
    db.add(Batch(id=batch_id, exam_id=exam_id))
    created, rejected = [], []
    for upload, student_id, data in zip(files, students, payloads):
        student_id = student_id.strip()
        if not 1 <= len(student_id) <= 200:
            rejected.append({"filename": upload.filename, "reason": "Informe um identificador de 1 a 200 caracteres."})
            continue
        try:
            image_format, width, height = validate_photo(data)
        except ValueError as exc:
            rejected.append({"filename": upload.filename, "reason": str(exc)})
            continue
        submission_id = str(uuid.uuid4())
        extension = ".jpg" if image_format == "jpeg" else ".png"
        path = IMAGE_DIR / f"{submission_id}{extension}"
        path.write_bytes(data)
        quality_reasons = _quality_reasons(path)
        status = "recusado" if quality_reasons else "aguardando"
        submission = Submission(
            id=submission_id,
            exam_id=exam_id,
            batch_id=batch_id,
            student_id=student_id,
            image_path=str(path),
            image_version=1,
            status=status,
            quality_reasons=quality_reasons,
            answers=[],
            detections=[{"width": width, "height": height, "filename": upload.filename}],
            created_at=utc_now(),
        )
        db.add(submission)
        created.append(_submission_dict(submission, exam=exam))
    db.commit()
    return {"batch_id": batch_id, "created": created, "rejected": rejected}


@app.get("/api/batches/{batch_id}")
def get_batch(batch_id: str, db: Session = Depends(get_db)):
    batch = db.get(Batch, batch_id)
    if batch is None:
        raise HTTPException(404, "Lote não encontrado.")
    rows = db.scalars(select(Submission).where(Submission.batch_id == batch_id).order_by(Submission.created_at)).all()
    return {"id": batch_id, "submissions": [_submission_dict(row, db=db) for row in rows]}


@app.post("/api/batches/{batch_id}/process")
def process_batch(batch_id: str, db: Session = Depends(get_db)):
    batch = db.get(Batch, batch_id)
    if batch is None:
        raise HTTPException(404, "Lote não encontrado.")
    rows = db.scalars(select(Submission).where(Submission.batch_id == batch_id)).all()
    count = 0
    for row in rows:
        if row.status in {"aguardando", "falha"}:
            row.status = "na_fila"
            row.failure = None
            count += 1
    db.commit()
    return {"batch_id": batch_id, "queued": count}


@app.get("/api/exams/{exam_id}/reviews")
def get_reviews(exam_id: int, db: Session = Depends(get_db)):
    exam = _get_exam(db, exam_id)
    rows = db.scalars(
        select(Submission)
        .where(Submission.exam_id == exam_id, Submission.status.in_(["revisao_vinculos", "revisao_respostas", "recusado"]))
        .order_by(Submission.created_at)
    ).all()
    return [_submission_dict(row, db=db, exam=exam) for row in rows]


@app.put("/api/submissions/{submission_id}/links")
def resolve_links(submission_id: str, payload: LinksInput, db: Session = Depends(get_db)):
    row = _get_submission(db, submission_id)
    _check_image_version(row, payload.image_version)
    if row.status != "revisao_vinculos":
        raise HTTPException(409, "Este envio não está aguardando conferência dos vínculos.")
    answers = [dict(answer) for answer in row.answers]
    for answer in answers:
        if answer.get("status") != "link_review":
            continue
        decision = next((item for item in payload.decisions if item.question_number == answer["expected_number"]), None)
        if decision and decision.found:
            answer["status"] = "answer_review"
            answer["reason"] = "Vínculo confirmado pelo professor. Escolha a resposta observada na foto."
            answer["manual_link"] = True
            answer["bbox"] = decision.bbox
        else:
            answer["reason"] = "Questão não localizada com segurança. Envie uma nova foto."
    row.answers = answers
    row.status = "revisao_respostas" if all(item.get("status") != "link_review" for item in row.answers) else "revisao_vinculos"
    db.commit()
    _finalize_if_complete(db, row)
    return _submission_dict(row, db=db)


@app.put("/api/submissions/{submission_id}/answers/{question_number}")
def resolve_answer(submission_id: str, question_number: int, payload: AnswerInput, db: Session = Depends(get_db)):
    row = _get_submission(db, submission_id)
    _check_image_version(row, payload.image_version)
    if row.status != "revisao_respostas":
        raise HTTPException(409, "Este envio não está aguardando respostas.")
    answers = [dict(item) for item in row.answers]
    answer = next((item for item in answers if item["expected_number"] == question_number), None)
    if answer is None or answer.get("status") != "answer_review":
        raise HTTPException(409, "Esta resposta já foi decidida ou não está pendente.")
    exam = _get_exam(db, row.exam_id)
    question = next(question for question in exam.questions if question.printed_number == question_number)
    allowed = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"[: question.option_count]
    if payload.answer not in (*allowed, "BRANCO", "ANULADA"):
        raise HTTPException(422, "Escolha uma alternativa válida, Em branco ou Anulada.")
    answer["final_answer"] = payload.answer
    answer["status"] = "human"
    answer["decision_source"] = "human"
    answer["reason"] = None
    row.answers = answers
    db.commit()
    _finalize_if_complete(db, row)
    return _submission_dict(row, db=db)


@app.put("/api/submissions/{submission_id}/answers")
def resolve_answers(submission_id: str, payload: AnswersInput, db: Session = Depends(get_db)):
    row = _get_submission(db, submission_id)
    _check_image_version(row, payload.image_version)
    if row.status not in {"revisao_vinculos", "revisao_respostas"}:
        raise HTTPException(409, "Este envio não está aguardando respostas.")

    answers = [dict(item) for item in row.answers]
    pending = [item for item in answers if item.get("status") in {"link_review", "answer_review"}]
    decisions = {decision.question_number: decision.answer for decision in payload.decisions}
    pending_numbers = {item["expected_number"] for item in pending}
    if len(decisions) != len(payload.decisions):
        raise HTTPException(422, "Há questões repetidas nas respostas enviadas.")
    if not pending or set(decisions) != pending_numbers:
        raise HTTPException(409, "Selecione uma resposta para cada questão pendente.")

    exam = _get_exam(db, row.exam_id)
    questions = {question.printed_number: question for question in exam.questions}
    for answer in pending:
        question = questions.get(answer["expected_number"])
        if question is None:
            raise HTTPException(409, "Uma questão pendente não pertence mais a esta prova.")
        allowed = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"[: question.option_count]
        if decisions[question.printed_number] not in (*allowed, "BRANCO", "ANULADA"):
            raise HTTPException(422, f"Escolha uma alternativa válida para a questão {question.printed_number}.")

    for answer in pending:
        if answer.get("status") == "link_review":
            answer["manual_link"] = True
        answer["final_answer"] = decisions[answer["expected_number"]]
        answer["status"] = "human"
        answer["decision_source"] = "human"
        answer["reason"] = None

    row.answers = answers
    row.status = "revisao_respostas"
    _finalize_if_complete(db, row)
    return _submission_dict(row, db=db)


@app.get("/api/exams/{exam_id}/results")
def get_results(exam_id: int, search: str = "", status: str = "", page: int = 1, db: Session = Depends(get_db)):
    exam = _get_exam(db, exam_id)
    if not exam.published:
        raise HTTPException(409, "Os resultados aparecem depois da publicação.")
    rows = db.scalars(select(Submission).where(Submission.exam_id == exam_id).order_by(Submission.created_at.desc(), Submission.id)).all()
    total_rows = rows
    summary = _summary(total_rows)
    filtered = [row for row in rows if search.casefold() in row.student_id.casefold() and (not status or row.status == status)]
    page_size = 20
    return {
        "exam": _exam_dict(exam),
        "summary": summary,
        "items": [_submission_dict(row, exam=exam) for row in filtered[(max(page, 1) - 1) * page_size : page * page_size]],
        "total_filtered": len(filtered),
        "page": max(page, 1),
        "page_size": page_size,
    }


@app.get("/api/submissions/{submission_id}")
def get_submission(submission_id: str, db: Session = Depends(get_db)):
    row = _get_submission(db, submission_id)
    exam = _get_exam(db, row.exam_id)
    return _submission_dict(row, with_exam=True, db=db, exam=exam)


@app.get("/media/{submission_id}")
def get_media(submission_id: str, db: Session = Depends(get_db)):
    row = _get_submission(db, submission_id)
    if not Path(row.image_path).is_file():
        raise HTTPException(404, "Foto não encontrada.")
    return FileResponse(row.image_path)


@app.post("/api/submissions/{submission_id}/approve")
def approve_quality(submission_id: str, payload: ApprovalInput, db: Session = Depends(get_db)):
    row = _get_submission(db, submission_id)
    _check_image_version(row, payload.image_version)
    if not can_approve_photo(status=row.status, approval=row.approval):
        raise HTTPException(409, "Somente uma foto recusada pode receber aprovação manual.")
    try:
        responsible, justification = clean_approval_details(payload.responsible, payload.justification)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    row.approval = {
        "responsible": responsible,
        "justification": justification,
        "approved_at": utc_now().isoformat(),
        "original_reasons": list(row.quality_reasons),
    }
    row.status = "na_fila"
    db.commit()
    return _submission_dict(row, db=db)


@app.post("/api/submissions/{submission_id}/retry")
def retry_submission(submission_id: str, db: Session = Depends(get_db)):
    row = _get_submission(db, submission_id)
    if row.status != "falha":
        raise HTTPException(409, "Somente um envio com falha pode ser tentado novamente.")
    row.status = "na_fila"
    row.failure = None
    db.commit()
    return _submission_dict(row, db=db)


@app.put("/api/submissions/{submission_id}/photo")
async def replace_photo(submission_id: str, file: Annotated[UploadFile, File()], db: Session = Depends(get_db)):
    row = _get_submission(db, submission_id)
    if row.status not in {"recusado", "revisao_vinculos", "revisao_respostas"} or any(
        answer.get("status") == "human" for answer in row.answers
    ):
        raise HTTPException(409, "A fotografia já tem decisões que impedem sua substituição.")
    data = await file.read()
    try:
        image_format, _, _ = validate_photo(data)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    extension = ".jpg" if image_format == "jpeg" else ".png"
    new_path = IMAGE_DIR / f"{row.id}-v{row.image_version + 1}{extension}"
    new_path.write_bytes(data)
    quality_reasons = _quality_reasons(new_path)
    old_path = Path(row.image_path)
    row.image_path = str(new_path)
    row.image_version += 1
    row.status = "recusado" if quality_reasons else "aguardando"
    row.quality_reasons = quality_reasons
    row.approval = None
    row.answers = []
    row.detections = []
    row.grade = None
    row.failure = None
    db.commit()
    if old_path.exists():
        old_path.unlink()
    return _submission_dict(row, db=db)


@app.delete("/api/submissions/{submission_id}", status_code=204)
def delete_submission(submission_id: str, db: Session = Depends(get_db)):
    row = _get_submission(db, submission_id)
    if row.status not in {"recusado", "revisao_vinculos", "revisao_respostas"} or any(
        answer.get("status") == "human" for answer in row.answers
    ):
        raise HTTPException(409, "Este envio já tem decisões e não pode ser excluído.")
    path = Path(row.image_path)
    db.delete(row)
    db.commit()
    if path.exists():
        path.unlink()


def _get_exam(db: Session, exam_id: int) -> Exam:
    exam = db.scalar(select(Exam).options(selectinload(Exam.questions)).where(Exam.id == exam_id))
    if exam is None:
        raise HTTPException(404, "Prova não encontrada.")
    return exam


def _get_submission(db: Session, submission_id: str) -> Submission:
    row = db.get(Submission, submission_id)
    if row is None:
        raise HTTPException(404, "Envio não encontrado.")
    return row


def _check_image_version(row: Submission, image_version: int):
    try:
        validate_image_version(current=row.image_version, requested=image_version)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


def _exam_dict(exam: Exam):
    return {
        "id": exam.id,
        "title": exam.title,
        "published": exam.published,
        "created_at": exam.created_at.isoformat(),
        "questions": [
            {
                "position": question.position,
                "printed_number": question.printed_number,
                "option_count": question.option_count,
                "correct_answer": question.correct_answer,
            }
            for question in exam.questions
        ],
    }


def _submission_dict(row: Submission, with_exam=False, db=None, exam: Exam | None = None):
    exam = exam or (_get_exam(db, row.exam_id) if db else None)
    answers = [dict(answer) for answer in (row.answers or [])]
    if row.status == "corrigido" and exam is not None:
        answers, _ = finalize_answers(
            answers,
            [
                {"printed_number": question.printed_number, "correct_answer": question.correct_answer}
                for question in exam.questions
            ],
        )
    elif exam is not None:
        correct_answers_for_exam = {question.printed_number: question.correct_answer for question in exam.questions}
        for answer in answers:
            correct_answer = correct_answers_for_exam.get(answer.get("expected_number"))
            if correct_answer is not None:
                answer["correct_answer"] = correct_answer
            if answer.get("status") in {"automatic", "human"}:
                answer["result"] = "correct" if answer.get("final_answer") == correct_answer else "incorrect"
    confidence_answers = [
        answer for answer in answers
        if answer.get("candidate") is not None and isinstance(answer.get("confidence"), (int, float))
    ]
    answer_confidences = [
        float(answer["confidence"]) for answer in confidence_answers
    ]
    detection_data = row.detections
    detection_items = detection_data.get("items", []) if isinstance(detection_data, dict) else detection_data
    if isinstance(detection_items, list) and detection_items and isinstance(detection_items[0], list):
        detection_items = [item for group in detection_items for item in group if isinstance(item, dict)]
    detection_confidences = [
        float(item["confidence"]) for item in detection_items
        if isinstance(item, dict) and isinstance(item.get("confidence"), (int, float))
    ] if isinstance(detection_items, list) else []
    image_confidences = detection_confidences or answer_confidences
    image_confidence = (
        sum(image_confidences) / len(image_confidences)
        if image_confidences else None
    )
    identified_questions = sum(answer.get("bbox") is not None for answer in answers)
    confirmed_answers = [answer for answer in answers if answer.get("status") in {"automatic", "human"}]
    correct_answers = {question.printed_number: question.correct_answer for question in exam.questions} if exam else {}
    confirmed_correct = sum(
        answer.get("final_answer") == correct_answers.get(answer.get("expected_number"))
        for answer in confirmed_answers
    )
    provisional_grade = (
        float(calculate_grade(confirmed_correct, len(exam.questions)))
        if exam and confirmed_answers and row.status != "corrigido" else None
    )
    result = {
        "id": row.id,
        "exam_id": row.exam_id,
        "batch_id": row.batch_id,
        "student_id": row.student_id,
        "image_url": f"/media/{row.id}",
        "image_version": row.image_version,
        "status": row.status,
        "detections": row.detections,
        "answers": answers,
        "grade": float(row.grade) if row.grade is not None else None,
        "image_confidence": image_confidence,
        "identified_questions": identified_questions,
        "confirmed_correct": confirmed_correct,
        "confirmed_total": len(confirmed_answers),
        "provisional_grade": provisional_grade,
        "automation_threshold": AUTOMATION_THRESHOLD,
        "quality_reasons": row.quality_reasons,
        "approval": row.approval,
        "failure": row.failure,
        "created_at": row.created_at.isoformat(),
    }
    if with_exam:
        if exam is not None:
            result["exam"] = _exam_dict(exam)
    return result


def _quality_reasons(path: Path) -> list[str]:
    image = cv2.imread(str(path))
    if image is None:
        return ["Não foi possível abrir a imagem."]
    reasons = []
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    brightness = float(np.mean(gray))
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    if brightness < 25:
        reasons.append("A foto está muito escura.")
    elif brightness > 248:
        reasons.append("A foto parece clara demais ou com reflexo.")
    if sharpness < 18:
        reasons.append("A foto parece tremida ou fora de foco.")
    return reasons


async def _process_queue():
    while True:
        submission_id = None
        with SessionLocal() as session:
            submission_id = session.scalar(
                select(Submission.id).where(Submission.status == "na_fila").order_by(Submission.created_at).limit(1)
            )
            if submission_id:
                row = session.get(Submission, submission_id)
                row.status = "processando"
                session.commit()
        if submission_id:
            await asyncio.to_thread(_process_one, submission_id)
        else:
            await asyncio.sleep(0.5)


def _process_one(submission_id: str):
    with SessionLocal() as session:
        row = session.get(Submission, submission_id)
        if row is None:
            return
        try:
            exam = _get_exam(session, row.exam_id)
            questions = [
                {"printed_number": item.printed_number, "option_count": item.option_count}
                for item in exam.questions
            ]
            answers = reader.read(row.image_path, questions)
            image_detections = answers[0].get("image_detections", []) if answers else []
            for answer in answers:
                answer.pop("image_detections", None)
            image_info = row.detections[0] if isinstance(row.detections, list) and row.detections else {}
            row.detections = {
                **(image_info if isinstance(image_info, dict) else {}),
                "items": image_detections,
            }
            for answer in answers:
                answer["final_answer"] = answer["candidate"] if answer["status"] == "automatic" else None
                answer["decision_source"] = "automatic" if answer["status"] == "automatic" else None
            row.answers = answers
            row.status = "revisao_vinculos" if any(item["status"] == "link_review" for item in answers) else "revisao_respostas"
            session.commit()
            _finalize_if_complete(session, row)
        except Exception as exc:
            session.rollback()
            row = session.get(Submission, submission_id)
            if row:
                row.status = "falha"
                row.failure = str(exc)
                session.commit()


def _finalize_if_complete(db: Session, row: Submission):
    if not row.answers or any(item.get("status") not in {"automatic", "human"} for item in row.answers):
        return
    exam = _get_exam(db, row.exam_id)
    row.answers, correct = finalize_answers(
        row.answers,
        [
            {"printed_number": question.printed_number, "correct_answer": question.correct_answer}
            for question in exam.questions
        ],
    )
    row.grade = calculate_grade(correct, len(exam.questions))
    row.status = "corrigido"
    db.commit()


def _summary(rows: list[Submission]):
    grades = [Decimal(str(row.grade)) for row in rows if row.grade is not None]
    average = (sum(grades, Decimal(0)) / len(grades)).quantize(Decimal("0.01"), rounding="ROUND_HALF_UP") if grades else None
    return {
        "total": len(rows),
        "corrected": sum(row.status == "corrigido" for row in rows),
        "rejected": sum(row.status == "recusado" for row in rows),
        "in_review": sum(row.status in {"revisao_vinculos", "revisao_respostas"} for row in rows),
        "pending": sum(row.status in {"aguardando", "na_fila", "processando", "falha"} for row in rows),
        "average": float(average) if average is not None else None,
        "highest": float(max(grades)) if grades else None,
        "lowest": float(min(grades)) if grades else None,
    }


STATIC_DIR = Path(__file__).resolve().parents[1] / "static"
if STATIC_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")

    @app.get("/{path:path}")
    def frontend(path: str):
        if path.startswith("api/") or path.startswith("media/"):
            raise HTTPException(404)
        target = STATIC_DIR / path
        return FileResponse(target if target.is_file() else STATIC_DIR / "index.html")

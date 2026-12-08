"""Persist and report background grading work."""

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from gabaritai.models import Exam, GradingJob
from gabaritai.schemas import ApiError
from gabaritai.services import begin_write


def enqueue_grading_job(session: Session, exam_id: str) -> GradingJob:
    try:
        begin_write(session)
        exam = session.scalar(select(Exam).where(Exam.id == exam_id))
        if exam is None:
            raise ApiError(404, "NOT_FOUND", "Prova não encontrada.")
        if exam.status != "PUBLISHED":
            raise ApiError(409, "STATE_CONFLICT", "A prova precisa estar publicada.")
        existing = session.scalar(
            select(GradingJob)
            .where(GradingJob.exam_id == exam_id, GradingJob.status.in_(("QUEUED", "RUNNING")))
            .order_by(GradingJob.created_at.desc(), GradingJob.id.desc())
        )
        if existing is not None:
            session.commit()
            return existing
        job = GradingJob(exam_id=exam_id)
        session.add(job)
        session.commit()
        session.refresh(job)
        return job
    except ApiError:
        session.rollback()
        raise
    except Exception as error:
        session.rollback()
        raise ApiError(
            503, "DEPENDENCY_UNAVAILABLE", "Não foi possível iniciar a correção."
        ) from error


def get_grading_job(session: Session, exam_id: str, job_id: str) -> GradingJob:
    try:
        job = session.scalar(
            select(GradingJob).where(GradingJob.id == job_id, GradingJob.exam_id == exam_id)
        )
        if job is None:
            raise ApiError(404, "NOT_FOUND", "Processamento de correção não encontrado.")
        return job
    except ApiError:
        raise
    except SQLAlchemyError as error:
        raise ApiError(
            503, "DEPENDENCY_UNAVAILABLE", "Não foi possível consultar a correção."
        ) from error

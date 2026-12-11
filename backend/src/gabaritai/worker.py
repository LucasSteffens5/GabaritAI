"""Single-process worker for persistent, restartable grading batches."""

import logging
import signal
import threading

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from gabaritai.database import SessionLocal
from gabaritai.grading import GradingEngineService
from gabaritai.main import get_grading_service
from gabaritai.models import GradingJob, utc_now
from gabaritai.schemas import ApiError
from gabaritai.services import begin_write

logger = logging.getLogger("gabaritai.grading_worker")
stop_requested = threading.Event()
SessionFactory = sessionmaker[Session]


def recover_interrupted_jobs(sessions: SessionFactory = SessionLocal) -> None:
    with sessions() as session:
        begin_write(session)
        session.execute(
            update(GradingJob)
            .where(GradingJob.status == "RUNNING")
            .values(status="QUEUED", updated_at=utc_now())
        )
        session.commit()


def claim_next_job(sessions: SessionFactory = SessionLocal) -> tuple[str, str] | None:
    with sessions() as session:
        begin_write(session)
        job = session.scalar(
            select(GradingJob)
            .where(GradingJob.status == "QUEUED")
            .order_by(GradingJob.created_at, GradingJob.id)
            .limit(1)
        )
        if job is None:
            session.rollback()
            return None
        job.status = "RUNNING"
        job.error_message = None
        session.commit()
        return job.id, job.exam_id


def process_job(
    job_id: str,
    exam_id: str,
    grading: GradingEngineService,
    sessions: SessionFactory = SessionLocal,
) -> None:
    with sessions() as session:
        try:
            job = session.get(GradingJob, job_id)
            if job is None or job.status != "RUNNING":
                raise RuntimeError("The claimed grading job is no longer running.")
            processed_offset = job.processed_count
            graded_offset = job.graded_count
            review_offset = job.needs_review_count

            def save_progress(processed: int, graded: int, needs_review: int) -> None:
                job = session.get(GradingJob, job_id)
                if job is None or job.status != "RUNNING":
                    raise RuntimeError("The claimed grading job is no longer running.")
                job.processed_count = processed_offset + processed
                job.graded_count = graded_offset + graded
                job.needs_review_count = review_offset + needs_review
                session.commit()

            counts = grading.grade_batch(session, exam_id, save_progress)
            job = session.get(GradingJob, job_id)
            if job is None:
                raise RuntimeError("The grading job disappeared during processing.")
            job.status = "COMPLETED"
            job.processed_count = processed_offset + counts.processed_count
            job.graded_count = graded_offset + counts.graded_count
            job.needs_review_count = review_offset + counts.needs_review_count
            job.pending_submission_count = counts.pending_submission_count
            job.pending_question_count = counts.pending_question_count
            session.commit()
        except ApiError as error:
            session.rollback()
            _fail_job(session, job_id, error.message)
            logger.warning("Grading job %s failed: %s", job_id, error.code)
        except Exception:
            session.rollback()
            _fail_job(
                session, job_id, "A correção falhou. Tente novamente após verificar o serviço."
            )
            logger.exception("Grading job %s failed unexpectedly", job_id)


def _fail_job(session: Session, job_id: str, message: str) -> None:
    job = session.get(GradingJob, job_id)
    if job is None:
        return
    job.status = "FAILED"
    job.error_message = message[:300]
    session.commit()


def run() -> None:
    logging.basicConfig(level=logging.INFO)
    signal.signal(signal.SIGTERM, lambda _signal, _frame: stop_requested.set())
    signal.signal(signal.SIGINT, lambda _signal, _frame: stop_requested.set())
    recover_interrupted_jobs()
    grading = get_grading_service()
    while not stop_requested.is_set():
        job = claim_next_job()
        if job is None:
            stop_requested.wait(1)
            continue
        process_job(*job, grading)


if __name__ == "__main__":
    run()

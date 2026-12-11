import logging
from collections.abc import Sequence
from dataclasses import dataclass
from threading import BoundedSemaphore
from typing import BinaryIO

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from gabaritai.config import Settings, get_settings
from gabaritai.models import Exam, Submission, new_id, utc_now
from gabaritai.schemas import ApiError, BatchSubmissionError
from gabaritai.services import (
    IImageQualityGate,
    ImageInput,
    LocalImageStorage,
    QualityGateResult,
    begin_write,
    validate_image,
    validate_quality_result,
)

logger = logging.getLogger(__name__)
quality_gate_limiter = BoundedSemaphore(get_settings().quality_gate_max_concurrency)


@dataclass(frozen=True)
class SubmissionImage:
    file: BinaryIO
    media_type: str | None
    filename: str | None


class SubmissionUploadService:
    def __init__(self, storage: LocalImageStorage, gate: IImageQualityGate, settings: Settings):
        self.storage = storage
        self.gate = gate
        self.settings = settings

    def _evaluate(self, content: bytes, media_type: str, filename: str | None) -> QualityGateResult:
        try:
            with quality_gate_limiter:
                result = self.gate.evaluate(ImageInput(content, media_type, "1", filename))
            return validate_quality_result(result)
        except Exception as error:
            raise ApiError(
                503, "DEPENDENCY_UNAVAILABLE", "Avaliação de qualidade indisponível."
            ) from error

    def _remove_file(self, key: str) -> None:
        try:
            self.storage.delete(key)
        except Exception:
            logger.warning("Falha ao remover imagem armazenada com chave %s.", key)

    @staticmethod
    def _published_exam(session: Session, exam_id: str) -> Exam:
        exam = session.get(Exam, exam_id)
        if exam is None:
            raise ApiError(404, "NOT_FOUND", "Prova não encontrada.")
        if exam.status != "PUBLISHED":
            raise ApiError(
                409, "STATE_CONFLICT", "A prova precisa estar publicada para receber envios."
            )
        return exam

    def create(
        self, session: Session, exam_id: str, student_identifier: str, image: SubmissionImage
    ) -> Submission:
        self._published_exam(session, exam_id)
        session.rollback()
        identifier = student_identifier.strip()
        if not 1 <= len(identifier) <= 200:
            raise ApiError(422, "VALIDATION_ERROR", "Informe o identificador do aluno.")

        content = image.file.read(self.settings.max_upload_bytes + 1)
        media_type = validate_image(content, image.media_type, self.settings)
        result = self._evaluate(content, media_type, image.filename)
        stored = self.storage.save(content, media_type)
        try:
            begin_write(session)
            exam = self._published_exam(session, exam_id)
            submission = Submission(
                id=new_id(),
                exam_id=exam.id,
                student_identifier=identifier,
                image_key=stored.key,
                quality_gate_status=result.status,
                quality_failure_reasons=list(result.failure_reasons),
                grading_status="PENDING_AI",
            )
            session.add(submission)
            session.commit()
            session.refresh(submission)
        except Exception:
            session.rollback()
            self._remove_file(stored.key)
            raise
        return submission

    @staticmethod
    def _editable_submission(session: Session, submission_id: str) -> Submission:
        item = session.scalar(
            select(Submission)
            .where(Submission.id == submission_id)
            .options(selectinload(Submission.answers))
        )
        if item is None:
            raise ApiError(404, "NOT_FOUND", "Envio não encontrado.")
        rejected_before_processing = (
            item.quality_gate_status == "REJECTED" and item.grading_status == "PENDING_AI"
        )
        incomplete_without_decisions = (
            (item.quality_gate_status == "APPROVED" or item.quality_override_at is not None)
            and item.coverage_complete is False
            and item.grading_status == "NEEDS_REVIEW"
            and not any(answer.manual_override is not None for answer in item.answers)
        )
        if not (rejected_before_processing or incomplete_without_decisions):
            raise ApiError(409, "STATE_CONFLICT", "Este envio não pode ser alterado.")
        if item.answers and not incomplete_without_decisions:
            raise ApiError(409, "STATE_CONFLICT", "Este envio já possui respostas.")
        return item

    def approve_quality_override(
        self,
        session: Session,
        submission_id: str,
        *,
        expected_image_revision: int,
        responsible_name: str,
        justification: str,
    ) -> Submission:
        begin_write(session)
        item = session.scalar(
            select(Submission)
            .where(Submission.id == submission_id)
            .options(selectinload(Submission.answers))
        )
        if item is None:
            raise ApiError(404, "NOT_FOUND", "Envio não encontrado.")
        if item.image_revision != expected_image_revision:
            raise ApiError(
                409, "STATE_CONFLICT", "A foto mudou. Atualize a lista antes de aprovar."
            )
        if item.quality_override_at is not None:
            session.rollback()
            return item
        if (
            item.quality_gate_status != "REJECTED"
            or item.grading_status != "PENDING_AI"
            or item.answers
        ):
            session.rollback()
            raise ApiError(
                409,
                "STATE_CONFLICT",
                "Somente uma foto recusada e ainda não processada pode ser aprovada.",
            )
        item.quality_override_reason = justification
        item.quality_override_by = responsible_name
        item.quality_override_at = utc_now()
        item.updated_at = utc_now()
        session.commit()
        return item

    def batch(
        self,
        session: Session,
        exam_id: str,
        entries: Sequence[tuple[SubmissionImage, str]],
    ) -> tuple[list[tuple[int, Submission]], list[BatchSubmissionError]]:
        self._published_exam(session, exam_id)
        session.rollback()
        saved: list[tuple[int, Submission]] = []
        errors: list[BatchSubmissionError] = []
        try:
            for index, (image, student_identifier) in enumerate(entries):
                identifier = student_identifier.strip()
                try:
                    if not 1 <= len(identifier) <= 200:
                        raise ApiError(422, "VALIDATION_ERROR", "Informe o identificador do aluno.")
                    content = image.file.read(self.settings.max_upload_bytes + 1)
                    media_type = validate_image(content, image.media_type, self.settings)
                except ApiError as error:
                    errors.append(
                        BatchSubmissionError(index=index, code=error.code, message=error.message)
                    )
                    continue

                result = self._evaluate(content, media_type, image.filename)
                stored = self.storage.save(content, media_type)
                saved.append(
                    (
                        index,
                        Submission(
                            id=new_id(),
                            exam_id=exam_id,
                            student_identifier=identifier,
                            image_key=stored.key,
                            quality_gate_status=result.status,
                            quality_failure_reasons=list(result.failure_reasons),
                            grading_status="PENDING_AI",
                        ),
                    )
                )

            if saved:
                begin_write(session)
                self._published_exam(session, exam_id)
                session.add_all(item for _, item in saved)
                session.commit()
        except Exception:
            session.rollback()
            for _, item in saved:
                self._remove_file(item.image_key)
            raise
        return saved, errors

    def replace_image(
        self,
        session: Session,
        submission_id: str,
        image: SubmissionImage,
        expected_image_revision: int | None = None,
    ) -> Submission:
        current = self._editable_submission(session, submission_id)
        previous_key = current.image_key
        previous_revision = current.image_revision
        if expected_image_revision is not None and expected_image_revision != previous_revision:
            session.rollback()
            raise ApiError(
                409, "STATE_CONFLICT", "A foto mudou. Atualize a lista antes de reenviar."
            )
        session.rollback()

        content = image.file.read(self.settings.max_upload_bytes + 1)
        media_type = validate_image(content, image.media_type, self.settings)
        result = self._evaluate(content, media_type, image.filename)
        stored = self.storage.save(content, media_type)
        try:
            begin_write(session)
            item = self._editable_submission(session, submission_id)
            if item.image_key != previous_key or item.image_revision != previous_revision:
                raise ApiError(409, "STATE_CONFLICT", "A foto deste envio já foi substituída.")
            item.image_key = stored.key
            item.quality_gate_status = result.status
            item.quality_failure_reasons = list(result.failure_reasons)
            item.quality_override_reason = None
            item.quality_override_by = None
            item.quality_override_at = None
            item.image_revision += 1
            item.coverage_complete = True
            item.detected_question_regions = []
            item.answers.clear()
            item.grading_status = "PENDING_AI"
            item.final_grade = None
            item.updated_at = utc_now()
            session.commit()
        except Exception:
            session.rollback()
            self._remove_file(stored.key)
            raise

        self._remove_file(previous_key)
        return item

    def delete(self, session: Session, submission_id: str) -> None:
        begin_write(session)
        item = self._editable_submission(session, submission_id)
        image_key = item.image_key
        session.delete(item)
        session.commit()
        self._remove_file(image_key)

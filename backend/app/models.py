from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, JSON, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utc_now():
    return datetime.now(timezone.utc)


class Exam(Base):
    __tablename__ = "exams"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    published: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    questions: Mapped[list["Question"]] = relationship(back_populates="exam", cascade="all, delete-orphan", order_by="Question.position")


class Question(Base):
    __tablename__ = "questions"
    __table_args__ = (
        UniqueConstraint("exam_id", "position"),
        UniqueConstraint("exam_id", "printed_number"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    printed_number: Mapped[int] = mapped_column(Integer)
    option_count: Mapped[int] = mapped_column(Integer, default=4)
    correct_answer: Mapped[str | None] = mapped_column(String(1), nullable=True)
    exam: Mapped[Exam] = relationship(back_populates="questions")


class Batch(Base):
    __tablename__ = "batches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Submission(Base):
    __tablename__ = "submissions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id"))
    batch_id: Mapped[str] = mapped_column(ForeignKey("batches.id"))
    student_id: Mapped[str] = mapped_column(String(200))
    image_path: Mapped[str] = mapped_column(Text)
    image_version: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(32), default="aguardando")
    detections: Mapped[list] = mapped_column(JSON, default=list)
    answers: Mapped[list] = mapped_column(JSON, default=list)
    grade: Mapped[float | None] = mapped_column(Numeric(4, 2), nullable=True)
    quality_reasons: Mapped[list] = mapped_column(JSON, default=list)
    approval: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    failure: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

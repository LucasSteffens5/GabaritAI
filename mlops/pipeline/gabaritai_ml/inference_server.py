"""Private HTTP boundary for the two trained checkpoints used by the web application."""

from __future__ import annotations

import json
import os
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

import torch
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from gabaritai_ml.inference import (
    QuestionToRead,
    YoloAnswerReader,
    apply_suggestion_release_gate,
)
from gabaritai_ml.ocr import PaddleLetterRecognizer


class QuestionInput(BaseModel):
    question_number: int = Field(ge=1)
    printed_number: int | None = Field(default=None, ge=1)
    options_count: int = Field(ge=2, le=26)


class QuestionRegionOutput(BaseModel):
    id: str
    detected_printed_number: int | None
    region: tuple[float, float, float, float]


class AnswerOutput(BaseModel):
    question_number: int
    read_option: str | None
    confidence: float | None
    is_uncertain: bool
    uncertainty_reason: str
    suggestion_source: Literal["yolo_boxes", "image_analysis"] | None = None
    ocr_was_run: bool
    question_located: bool
    detected_printed_number: int | None
    question_region: tuple[float, float, float, float] | None
    question_region_id: str | None
    detected_question_regions: list[QuestionRegionOutput]


class InferenceOutput(BaseModel):
    model_version: str
    ocr_model_version: str
    answers: list[AnswerOutput]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    question_weights = Path(os.environ.get("YOLO_STAGE1_WEIGHTS", "/models/stage1.pt"))
    answer_weights = Path(os.environ.get("YOLO_STAGE2_WEIGHTS", "/models/stage2.pt"))
    ocr_model_dir = Path(os.environ.get("OCR_MODEL_DIR", "/opt/models/latin-pp-ocrv5-mobile-rec"))
    device = os.environ.get("YOLO_DEVICE", "auto")
    resolved_device = 0 if device == "auto" and torch.cuda.is_available() else device
    if resolved_device == "auto":
        resolved_device = "cpu"
    try:
        letter_recognizer = PaddleLetterRecognizer(ocr_model_dir)
        app.state.answer_reader = YoloAnswerReader(
            question_weights,
            answer_weights,
            letter_recognizer=letter_recognizer,
            device=resolved_device,
        )
    except Exception as error:
        raise RuntimeError("Unable to load the configured YOLO or OCR models.") from error
    app.state.inference_lock = threading.Lock()
    yield


app = FastAPI(title="GabaritAI YOLO inference", version="1.0.0", lifespan=lifespan)
AUTO_ANSWER_SUGGESTIONS_ENABLED = (
    os.environ.get("AUTO_ANSWER_SUGGESTIONS_ENABLED", "false").strip().lower() == "true"
)


@app.get("/healthz")
def health() -> dict[str, str]:
    return {"status": "ready"}


@app.post("/v1/read", response_model=InferenceOutput)
def read_answers(
    image: UploadFile = File(),  # noqa: B008
    questions: str = Form(),
) -> InferenceOutput:
    try:
        question_list = json.loads(questions)
        if not isinstance(question_list, list):
            raise ValueError("The question list must be a JSON array.")
        question_inputs = [
            QuestionToRead(
                question_number=question.question_number,
                options_count=question.options_count,
                printed_number=question.printed_number or question.question_number,
            )
            for question in map(QuestionInput.model_validate, question_list)
        ]
    except Exception as error:
        raise HTTPException(422, "The question list is invalid.") from error
    question_numbers = [question.question_number for question in question_inputs]
    if len(question_numbers) != len(set(question_numbers)):
        raise HTTPException(422, "Question numbers must be unique.")
    printed_numbers = [question.expected_printed_number for question in question_inputs]
    if len(printed_numbers) != len(set(printed_numbers)):
        raise HTTPException(422, "Printed question numbers must be unique.")
    image_bytes = image.file.read()
    if not image_bytes or len(image_bytes) > 10 * 1024 * 1024:
        raise HTTPException(422, "The image is empty or exceeds the 10 MiB limit.")
    try:
        with app.state.inference_lock:
            answers = app.state.answer_reader.read(image_bytes, tuple(question_inputs))
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    except Exception as error:
        raise HTTPException(503, "The inference models could not read this image.") from error
    answers = apply_suggestion_release_gate(
        answers, enabled=AUTO_ANSWER_SUGGESTIONS_ENABLED
    )
    return InferenceOutput(
        model_version=app.state.answer_reader.model_version,
        ocr_model_version=app.state.answer_reader.letter_recognizer.model_version,
        answers=[
            AnswerOutput(
                **{
                    **answer.__dict__,
                    "detected_question_regions": [
                        region.__dict__ for region in answer.detected_question_regions
                    ],
                }
            )
            for answer in answers
        ],
    )

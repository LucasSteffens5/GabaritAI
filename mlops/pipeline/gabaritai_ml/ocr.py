"""CPU text recognition for option-letter crops from YOLO detections."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from PIL import Image

OCR_MODEL_VERSION = (
    "PaddlePaddle/latin_PP-OCRv5_mobile_rec@ab2cd5cc5fa6309be2e5acdfe66eca2c2c127d57"
)
OCR_CONFIDENCE_THRESHOLD = 0.85


@dataclass(frozen=True)
class Recognition:
    text: str
    confidence: float


class LetterRecognizer(Protocol):
    model_version: str

    def recognize(self, image: Image.Image) -> Recognition | None: ...


class PaddleLetterRecognizer:
    """Load the pinned Hugging Face model for CPU-only text recognition."""

    model_version = OCR_MODEL_VERSION

    def __init__(self, model_dir: Path, *, cpu_threads: int = 2) -> None:
        import paddle
        from paddleocr import TextRecognition

        paddle.set_device("cpu")
        self._model: Any = TextRecognition(
            model_name="latin_PP-OCRv5_mobile_rec",
            model_dir=str(model_dir),
            device="cpu",
            cpu_threads=cpu_threads,
            enable_mkldnn=True,
        )

    def recognize(self, image: Image.Image) -> Recognition | None:
        import numpy as np

        rgb_image = np.asarray(image.convert("RGB"))
        bgr_image = np.ascontiguousarray(rgb_image[:, :, ::-1])
        predictions = self._model.predict(input=bgr_image, batch_size=1)
        if not predictions:
            return None
        result_data = predictions[0].json
        if isinstance(result_data, str):
            result_data = json.loads(result_data)
        if not isinstance(result_data, dict):
            return None
        result = result_data.get("res", result_data)
        if not isinstance(result, dict):
            return None
        text = result.get("rec_text")
        confidence = result.get("rec_score")
        if not isinstance(text, str) or not isinstance(confidence, (int, float)):
            return None
        score = float(confidence)
        if not 0 <= score <= 1:
            return None
        return Recognition(text, score)

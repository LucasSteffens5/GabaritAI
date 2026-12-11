"""HTTP client for the private MLOps inference container."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Sequence
from uuid import uuid4

from gabaritai.grading import GradingQuestion
from gabaritai.schemas import GradingResult
from gabaritai.services import ImageStorage


class YoloGradingEngine:
    def __init__(
        self,
        inference_url: str,
        storage: ImageStorage,
        *,
        timeout_seconds: float = 120.0,
    ) -> None:
        self.inference_url = inference_url.rstrip("/")
        self.storage = storage
        self.timeout_seconds = timeout_seconds

    def grade(self, image_key: str, questions: Sequence[GradingQuestion]) -> list[GradingResult]:
        boundary = uuid4().hex
        with self.storage.open(image_key) as image_file:
            image_bytes = image_file.read()
        question_payload = json.dumps(
            [
                {
                    "question_number": question.question_number,
                    "printed_number": question.printed_number or question.question_number,
                    "options_count": question.options_count,
                }
                for question in questions
            ],
            separators=(",", ":"),
        ).encode("utf-8")
        filename = "submission.png" if image_key.endswith(".png") else "submission.jpg"
        image_header = (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="image"; '
            f'filename="{filename}"\r\n'
        ).encode()
        parts = [
            f'--{boundary}\r\nContent-Disposition: form-data; name="questions"\r\n'.encode(),
            b"Content-Type: application/json\r\n\r\n",
            question_payload,
            b"\r\n",
            image_header,
            b"Content-Type: image/png\r\n\r\n"
            if filename.endswith(".png")
            else b"Content-Type: image/jpeg\r\n\r\n",
            image_bytes,
            f"\r\n--{boundary}--\r\n".encode(),
        ]
        request = urllib.request.Request(
            f"{self.inference_url}/v1/read",
            data=b"".join(parts),
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                output = json.loads(response.read())
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as error:
            raise RuntimeError("O serviço de inferência YOLO está indisponível.") from error
        model_version = output.get("model_version")
        ocr_model_version = output.get("ocr_model_version")
        answers = output.get("answers")
        if (
            not isinstance(model_version, str)
            or not model_version
            or not isinstance(ocr_model_version, str)
            or not ocr_model_version
            or not isinstance(answers, list)
        ):
            raise RuntimeError("O serviço de inferência retornou um resultado incompatível.")
        results = [
            GradingResult(
                **answer,
                model_version=model_version,
                ocr_model_version=ocr_model_version if answer.get("ocr_was_run") is True else None,
            )
            for answer in answers
        ]
        if [result.question_number for result in results] != [
            question.question_number for question in questions
        ]:
            raise RuntimeError(
                "O serviço de inferência retornou questões fora de ordem ou ausentes."
            )
        return results

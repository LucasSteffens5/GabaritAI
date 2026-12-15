from __future__ import annotations

import re
import threading
from pathlib import Path

from PIL import Image, ImageOps

from app.domain.reading import assess_question

CLASS_NAMES = {
    0: "option_marked",
    1: "option_unmarked",
    2: "question_block",
    3: "question_number",
}


class RfDetrReader:
    """Single-process, CPU-only adapter for the existing RF-DETR checkpoint."""

    def __init__(self, weights_path: str | Path):
        self.weights_path = Path(weights_path)
        self._model = None
        self._load_lock = threading.Lock()
        self._error: str | None = None

    @property
    def loaded(self) -> bool:
        return self._model is not None

    @property
    def error(self) -> str | None:
        return self._error

    def _ensure_model(self):
        if self._model is not None:
            return self._model
        with self._load_lock:
            if self._model is not None:
                return self._model
            if not self.weights_path.is_file():
                self._error = f"Peso não encontrado em {self.weights_path}."
                raise RuntimeError(self._error)
            try:
                import torch
                from rfdetr import RFDETRMedium

                torch.set_num_threads(max(1, int(__import__("os").environ.get("OMP_NUM_THREADS", "2"))))
                self._model = RFDETRMedium(
                    num_classes=4,
                    resolution=576,
                    dec_layers=4,
                    pretrain_weights=str(self.weights_path),
                    device="cpu",
                    trust_checkpoint=True,
                )
                if hasattr(self._model, "model") and hasattr(self._model.model, "to"):
                    self._model.model.to("cpu")
                if hasattr(self._model, "model") and hasattr(self._model.model, "eval"):
                    self._model.model.eval()
                self._error = None
            except Exception as exc:
                self._error = f"Não foi possível carregar o peso RF-DETR em CPU: {exc}"
                raise RuntimeError(self._error) from exc
        return self._model

    def read(self, image_path: str | Path, questions: list[dict]) -> list[dict]:
        model = self._ensure_model()
        try:
            import pytesseract

            with Image.open(image_path) as opened:
                image = ImageOps.exif_transpose(opened).convert("RGB")
            detections = model.predict(image, threshold=0.15)
            boxes = []
            for xyxy, confidence, class_id in zip(
                detections.xyxy, detections.confidence, detections.class_id
            ):
                boxes.append(
                    {
                        "label": CLASS_NAMES.get(int(class_id), "unknown"),
                        "confidence": float(confidence),
                        "bbox": [float(value) for value in xyxy],
                    }
                )
            return self._interpret(image, boxes, questions, pytesseract)
        except Exception as exc:
            self._error = str(exc)
            raise

    def _interpret(self, image, detections: list[dict], questions: list[dict], ocr) -> list[dict]:
        blocks = [d for d in detections if d["label"] == "question_block"]
        number_boxes = [d for d in detections if d["label"] == "question_number"]
        options = [d for d in detections if d["label"] in {"option_marked", "option_unmarked"}]
        results = []

        block_reads = []
        for block in blocks:
            nearby_numbers = [d for d in number_boxes if _near_question_header(block["bbox"], d["bbox"])]
            if len(nearby_numbers) == 1:
                number_box = nearby_numbers[0]
                detected_number, ocr_confidence = _read_number(image, number_box["bbox"], ocr)
            else:
                number_box = None
                crop = _question_header_crop(block["bbox"], image.width, image.height)
                detected_number, ocr_confidence = _read_number(image, crop, ocr)
                if detected_number is None:
                    detected_number, ocr_confidence = _read_number_near_header(
                        image, block["bbox"], ocr
                    )
            block_reads.append((block, number_box, detected_number, ocr_confidence))

        for question in questions:
            number = question["printed_number"]
            candidates = [item for item in block_reads if item[2] == number]
            unique_question_fallback = False
            if not candidates and len(questions) == 1 and len(block_reads) == 1 and block_reads[0][2] is None:
                candidates = block_reads
                unique_question_fallback = True
            if len(candidates) != 1:
                result = assess_question(
                    expected_number=number,
                    detected_number=None,
                    expected_option_count=question["option_count"],
                    option_confidences=[],
                    marked_positions=[],
                    link_confidence=0.0,
                )
                result["image_detections"] = detections
                results.append(result)
                continue

            block, number_box, detected_number, ocr_confidence = candidates[0]
            local_options = [d for d in options if _contains(block["bbox"], _center(d["bbox"]))]
            local_options = _deduplicate(local_options)
            local_options = _sort_options(local_options)
            if len(local_options) > question["option_count"]:
                split_at = len(local_options) - question["option_count"]
                gap = _center(local_options[split_at]["bbox"])[1] - _center(local_options[split_at - 1]["bbox"])[1]
                typical_height = sorted(item["bbox"][3] - item["bbox"][1] for item in local_options)[len(local_options) // 2]
                if gap >= max(80, typical_height * 2):
                    local_options = local_options[split_at:]
            marks = [index for index, item in enumerate(local_options, start=1) if item["label"] == "option_marked"]
            link_confidence = block["confidence"] if unique_question_fallback else min(block["confidence"], ocr_confidence)
            result = assess_question(
                expected_number=number,
                detected_number=number,
                expected_option_count=question["option_count"],
                option_confidences=[item["confidence"] for item in local_options],
                marked_positions=marks,
                link_confidence=link_confidence,
            )
            if unique_question_fallback:
                result["detected_number"] = None
                result["link_method"] = "unique_question"
                if result["status"] != "automatic" and result["candidate"] is not None:
                    result["reason"] = "Questão associada por ser a única cadastrada. " + (result["reason"] or "Confirme a resposta.")
            else:
                result["link_method"] = "printed_number"
            result["bbox"] = block["bbox"]
            result["ocr_confidence"] = ocr_confidence
            result["link_confidence"] = link_confidence
            result["number_detection"] = (
                {"confidence": number_box["confidence"], "bbox": number_box["bbox"]}
                if number_box
                else None
            )
            result["option_boxes"] = [item["bbox"] for item in local_options]
            result["detection_summary"] = [
                {"label": item["label"], "confidence": item["confidence"], "bbox": item["bbox"]}
                for item in local_options
            ]
            result["image_detections"] = detections
            results.append(result)
        return results


def _center(box):
    return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)


def _contains(parent, point):
    return parent[0] <= point[0] <= parent[2] and parent[1] <= point[1] <= parent[3]


def _near_question_header(block, number_box):
    x, y = _center(number_box)
    width = block[2] - block[0]
    return block[0] - 12 <= x <= block[0] + max(150, width * 0.14) and block[1] - 85 <= y <= block[1] + 145


def _question_header_crop(block, image_width, image_height):
    left, top, right, _ = block
    width = right - left
    return [
        max(0, left - 10),
        max(0, top - 45),
        min(image_width, left + max(125, width * 0.12)),
        min(image_height, top + 90),
    ]


def _read_number_near_header(image, block, ocr):
    left, top, right, _ = block
    width = right - left
    crops = [
        [left - 5, top - 65, left + 115, top + 35],
        [left + 30, top - 39, left + 130, top + 41],
        [left + width * 0.035, top - 32, left + width * 0.035 + 105, top + 58],
        [left + width * 0.035, top - 12, left + width * 0.035 + 105, top + 78],
    ]
    reads = [_read_number(image, crop, ocr) for crop in crops]
    recognized = [item for item in reads if item[0] is not None]
    return max(recognized, key=lambda item: item[1]) if recognized else (None, 0.0)


def _read_number(image, box, ocr):
    left, top, right, bottom = [int(value) for value in box]
    crop = image.crop((max(0, left - 4), max(0, top - 4), min(image.width, right + 4), min(image.height, bottom + 4)))
    crop = ImageOps.autocontrast(ImageOps.grayscale(crop))
    scale = max(3, min(8, 420 // max(1, max(crop.size))))
    crop = crop.resize((crop.width * scale, crop.height * scale), Image.Resampling.LANCZOS)
    data = ocr.image_to_data(crop, config="--psm 7 -c tessedit_char_whitelist=0123456789", output_type=ocr.Output.DICT)
    candidates = []
    for raw, confidence in zip(data.get("text", []), data.get("conf", [])):
        digits = re.sub(r"\D", "", raw)
        if digits:
            try:
                candidates.append((int(digits), max(0.0, float(confidence)) / 100))
            except ValueError:
                pass
    if not candidates:
        return None, 0.0
    return max(candidates, key=lambda candidate: candidate[1])


def _deduplicate(options):
    unique = []
    for item in sorted(options, key=lambda detection: detection["confidence"], reverse=True):
        x, y = _center(item["bbox"])
        if any(abs(x - _center(existing["bbox"])[0]) < 8 and abs(y - _center(existing["bbox"])[1]) < 8 for existing in unique):
            continue
        unique.append(item)
    return unique


def _sort_options(options):
    # Reading order is left-to-right within each row, then top-to-bottom.
    # This preserves a conservative review path whenever the detector misses a box.
    return sorted(options, key=lambda item: (_center(item["bbox"])[1], _center(item["bbox"])[0]))

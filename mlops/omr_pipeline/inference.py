from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import numpy as np
from PIL import Image, ImageOps

from .dataset import CLASS_NAMES


@dataclass(frozen=True)
class LetterboxTransform:
    original_width: int
    original_height: int
    scale: float
    pad_left: int
    pad_top: int


@dataclass(frozen=True)
class Detection:
    x1: float
    y1: float
    x2: float
    y2: float
    confidence: float
    class_id: int


def letterbox_image(image: Image.Image, image_size: int = 1024) -> tuple[np.ndarray, LetterboxTransform]:
    oriented_image = ImageOps.exif_transpose(image).convert("RGB")
    original_width, original_height = oriented_image.size
    scale = min(image_size / original_width, image_size / original_height)
    resized_width = max(1, round(original_width * scale))
    resized_height = max(1, round(original_height * scale))
    resized = oriented_image.resize(
        (resized_width, resized_height),
        resample=Image.Resampling.BILINEAR,
    )
    pad_left = (image_size - resized_width) // 2
    pad_top = (image_size - resized_height) // 2
    canvas = Image.new("RGB", (image_size, image_size), (114, 114, 114))
    canvas.paste(resized, (pad_left, pad_top))
    tensor = np.asarray(canvas, dtype=np.float32).transpose(2, 0, 1)[None, ...] / 255.0
    transform = LetterboxTransform(
        original_width=original_width,
        original_height=original_height,
        scale=scale,
        pad_left=pad_left,
        pad_top=pad_top,
    )
    return np.ascontiguousarray(tensor), transform


def restore_boxes(boxes: np.ndarray, transform: LetterboxTransform) -> np.ndarray:
    restored = np.asarray(boxes, dtype=np.float32).copy()
    restored[:, [0, 2]] = (restored[:, [0, 2]] - transform.pad_left) / transform.scale
    restored[:, [1, 3]] = (restored[:, [1, 3]] - transform.pad_top) / transform.scale
    restored[:, [0, 2]] = np.clip(restored[:, [0, 2]], 0, transform.original_width)
    restored[:, [1, 3]] = np.clip(restored[:, [1, 3]], 0, transform.original_height)
    return restored


def _box_iou(left: Detection, right: Detection) -> float:
    intersection_width = max(0.0, min(left.x2, right.x2) - max(left.x1, right.x1))
    intersection_height = max(0.0, min(left.y2, right.y2) - max(left.y1, right.y1))
    intersection = intersection_width * intersection_height
    left_area = max(0.0, left.x2 - left.x1) * max(0.0, left.y2 - left.y1)
    right_area = max(0.0, right.x2 - right.x1) * max(0.0, right.y2 - right.y1)
    union = left_area + right_area - intersection
    return intersection / union if union > 0 else 0.0


def class_aware_nms(
    detections: Iterable[Detection | tuple[float, float, float, float, float, int]],
    *,
    iou_threshold: float = 0.55,
    max_detections: int = 300,
) -> list[Detection]:
    if not 0 < iou_threshold <= 1:
        raise ValueError("IoU threshold must be in (0, 1]")
    if max_detections < 1:
        raise ValueError("Maximum detections must be positive")
    candidates = [
        item if isinstance(item, Detection) else Detection(*map(float, item[:5]), int(item[5]))
        for item in detections
    ]
    candidates.sort(key=lambda item: item.confidence, reverse=True)
    kept: list[Detection] = []
    for candidate in candidates:
        if candidate.class_id not in range(len(CLASS_NAMES)):
            raise ValueError(f"Unknown class ID: {candidate.class_id}")
        if all(
            previous.class_id != candidate.class_id or _box_iou(previous, candidate) <= iou_threshold
            for previous in kept
        ):
            kept.append(candidate)
            if len(kept) >= max_detections:
                break
    return kept


def _normalize_raw_output(raw_output: np.ndarray) -> np.ndarray:
    output = np.asarray(raw_output)
    if output.ndim == 3 and output.shape[0] == 1:
        output = output[0]
    if output.ndim != 2:
        raise ValueError(f"Expected a single raw detection tensor, got shape {output.shape}")
    channels = 4 + len(CLASS_NAMES)
    if output.shape[0] == channels:
        return output.T
    if output.shape[1] == channels:
        return output
    raise ValueError(f"Expected {channels} output channels for the OMR classes, got {output.shape}")


def postprocess_raw_output(
    raw_output: np.ndarray,
    transform: LetterboxTransform,
    *,
    confidence: float,
    iou_threshold: float,
    max_detections: int = 300,
) -> list[Detection]:
    if not 0 <= confidence <= 1:
        raise ValueError("Confidence threshold must be in [0, 1]")
    rows = _normalize_raw_output(raw_output)
    boxes = rows[:, :4].astype(np.float32, copy=True)
    class_scores = rows[:, 4:].astype(np.float32, copy=False)
    class_ids = class_scores.argmax(axis=1)
    scores = class_scores.max(axis=1)
    selected = scores >= confidence
    boxes = boxes[selected]
    class_ids = class_ids[selected]
    scores = scores[selected]
    if not len(boxes):
        return []

    center_x, center_y, width, height = boxes.T
    boxes_xyxy = np.column_stack(
        (
            center_x - width / 2,
            center_y - height / 2,
            center_x + width / 2,
            center_y + height / 2,
        )
    )
    boxes_xyxy = restore_boxes(boxes_xyxy, transform)
    candidates = [
        Detection(*map(float, box), float(score), int(class_id))
        for box, score, class_id in zip(boxes_xyxy, scores, class_ids, strict=True)
    ]
    return class_aware_nms(
        candidates,
        iou_threshold=iou_threshold,
        max_detections=max_detections,
    )

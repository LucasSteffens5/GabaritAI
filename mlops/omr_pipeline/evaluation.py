from __future__ import annotations

import json
import statistics
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageOps

from .checkpoints import sha256_file
from .dataset import CLASS_NAMES
from .inference import Detection, letterbox_image, postprocess_raw_output
from .release import load_frozen_candidate, score_quality_gates
from .training import runtime_versions


def _primary_output(output: Any) -> np.ndarray:
    if isinstance(output, (tuple, list)):
        output = output[0]
    if hasattr(output, "detach"):
        output = output.detach().cpu().numpy()
    return np.asarray(output)


def _load_image_tensor(image_path: Path, image_size: int) -> tuple[np.ndarray, Any]:
    with Image.open(image_path) as image:
        return letterbox_image(image, image_size=image_size)


def _torch_detections(
    model: Any,
    image_path: Path,
    *,
    image_size: int,
    confidence: float,
    iou: float,
    max_det: int,
    device: str,
) -> tuple[list[Detection], Any]:
    import torch

    torch_device = "cuda:0" if device == "0" else device
    model.model.to(torch_device).eval()
    input_tensor, transform = _load_image_tensor(image_path, image_size)
    with torch.inference_mode():
        output = model.model(torch.from_numpy(input_tensor).to(torch_device))
    detections = postprocess_raw_output(
        _primary_output(output),
        transform,
        confidence=confidence,
        iou_threshold=iou,
        max_detections=max_det,
    )
    return detections, transform


def _ground_truth_boxes(image_path: Path, data_root: Path) -> list[Detection]:
    relative_image = image_path.relative_to(data_root)
    parts = list(relative_image.parts)
    try:
        parts[parts.index("images")] = "labels"
    except ValueError as error:
        raise ValueError(f"Image must be stored under images/: {image_path}") from error
    label_path = data_root.joinpath(*parts).with_suffix(".txt")
    with Image.open(image_path) as source:
        image = ImageOps.exif_transpose(source)
        width, height = image.size
    ground_truth = []
    for line in label_path.read_text(encoding="utf-8").splitlines():
        class_id, center_x, center_y, box_width, box_height = map(float, line.split())
        ground_truth.append(
            Detection(
                x1=(center_x - box_width / 2) * width,
                y1=(center_y - box_height / 2) * height,
                x2=(center_x + box_width / 2) * width,
                y2=(center_y + box_height / 2) * height,
                confidence=1.0,
                class_id=int(class_id),
            )
        )
    return ground_truth


def _box_iou(left: Detection, right: Detection) -> float:
    intersection_width = max(0.0, min(left.x2, right.x2) - max(left.x1, right.x1))
    intersection_height = max(0.0, min(left.y2, right.y2) - max(left.y1, right.y1))
    intersection = intersection_width * intersection_height
    left_area = max(0.0, left.x2 - left.x1) * max(0.0, left.y2 - left.y1)
    right_area = max(0.0, right.x2 - right.x1) * max(0.0, right.y2 - right.y1)
    union = left_area + right_area - intersection
    return intersection / union if union else 0.0


def _match_image(
    predictions: list[Detection],
    ground_truth: list[Detection],
    statistics_by_class: dict[str, dict[str, Any]],
    *,
    matching_iou: float = 0.5,
) -> None:
    for class_id, class_name in enumerate(CLASS_NAMES):
        class_ground_truth = [box for box in ground_truth if box.class_id == class_id]
        class_predictions = sorted(
            (box for box in predictions if box.class_id == class_id),
            key=lambda box: box.confidence,
            reverse=True,
        )
        matched: set[int] = set()
        class_statistics = statistics_by_class[class_name]
        class_statistics["ground_truth_count"] += len(class_ground_truth)
        for prediction in class_predictions:
            possible_matches = [
                (_box_iou(prediction, expected), index)
                for index, expected in enumerate(class_ground_truth)
                if index not in matched
            ]
            best_iou, best_index = max(possible_matches, default=(0.0, -1))
            if best_iou >= matching_iou:
                matched.add(best_index)
                class_statistics["true_positive"] += 1
                class_statistics["matched_ious"].append(best_iou)
            else:
                class_statistics["false_positive"] += 1
        class_statistics["false_negative"] += len(class_ground_truth) - len(matched)


def _precision_recall(statistics_by_class: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    metrics = {}
    for class_name, values in statistics_by_class.items():
        true_positive = values["true_positive"]
        false_positive = values["false_positive"]
        false_negative = values["false_negative"]
        ground_truth_count = values["ground_truth_count"]
        metrics[class_name] = {
            "precision": true_positive / (true_positive + false_positive)
            if true_positive + false_positive
            else 0.0,
            "recall": true_positive / ground_truth_count if ground_truth_count else 0.0,
            "true_positive": true_positive,
            "false_positive": false_positive,
            "false_negative": false_negative,
            "ground_truth_count": ground_truth_count,
            "pair_coverage": true_positive / ground_truth_count if ground_truth_count else 0.0,
            "iou_median": statistics.median(values["matched_ious"])
            if values["matched_ious"]
            else 0.0,
        }
    return metrics


def _map_by_class(validation_metrics: Any) -> dict[int, tuple[float, float]]:
    box_metrics = validation_metrics.box
    all_ap = np.asarray(box_metrics.all_ap)
    class_indices = np.asarray(box_metrics.ap_class_index, dtype=int)
    result = {class_id: (0.0, 0.0) for class_id in range(len(CLASS_NAMES))}
    for row_index, class_id in enumerate(class_indices):
        if class_id in result:
            class_ap = all_ap[row_index]
            result[int(class_id)] = (float(class_ap[0]), float(np.mean(class_ap)))
    return result


def evaluate_model(
    *,
    checkpoint_path: str | Path,
    prepared_data_yaml: str | Path,
    audit_report_path: str | Path,
    split: str,
    output_path: str | Path,
    image_size: int,
    confidence: float,
    iou: float,
    max_det: int,
    device: str,
    frozen_candidate_path: str | Path | None = None,
) -> dict[str, Any]:
    from ultralytics import YOLO

    checkpoint = Path(checkpoint_path).resolve()
    audit_report = json.loads(Path(audit_report_path).read_text(encoding="utf-8"))
    if split not in {"val", "test"}:
        raise ValueError("Evaluation split must be val or test")
    candidate = None
    if split == "test":
        if frozen_candidate_path is None:
            raise ValueError("Test evaluation requires a frozen candidate")
        candidate = load_frozen_candidate(frozen_candidate_path)
        from .checkpoints import sha256_file

        if candidate["checkpoint_sha256"] != sha256_file(checkpoint):
            raise ValueError("Test checkpoint does not match the frozen candidate")
        if candidate["dataset_sha256"] != audit_report["dataset_sha256"]:
            raise ValueError("Test dataset does not match the frozen candidate")
        confidence = float(candidate["confidence"])
        iou = float(candidate["iou"])
        max_det = int(candidate["max_det"])

    model = YOLO(str(checkpoint))
    map_result = model.val(
        data=str(Path(prepared_data_yaml).resolve()),
        split=split,
        imgsz=image_size,
        rect=False,
        conf=0.001,
        iou=iou,
        agnostic_nms=False,
        device=device,
        plots=True,
        verbose=True,
    )
    class_map = _map_by_class(map_result)
    image_paths = [
        Path(audit_report["dataset_root"]) / image["path"]
        for image in audit_report["images"]
        if image["split"] == split
    ]
    class_statistics = {
        name: {
            "true_positive": 0,
            "false_positive": 0,
            "false_negative": 0,
            "ground_truth_count": 0,
            "matched_ious": [],
        }
        for name in CLASS_NAMES
    }
    model.model.to("cuda:0" if device == "0" else device).eval()
    for image_path in image_paths:
        predictions, _ = _torch_detections(
            model,
            image_path,
            image_size=image_size,
            confidence=confidence,
            iou=iou,
            max_det=max_det,
            device=device,
        )
        _match_image(
            predictions,
            _ground_truth_boxes(image_path, Path(audit_report["dataset_root"])),
            class_statistics,
        )
    point_metrics = _precision_recall(class_statistics)
    metrics = {
        name: {
            "ap50": class_map[class_id][0],
            "ap50_95": class_map[class_id][1],
            **point_metrics[name],
        }
        for class_id, name in enumerate(CLASS_NAMES)
    }
    report: dict[str, Any] = {
        "split": split,
        "checkpoint_sha256": sha256_file(checkpoint),
        "dataset_sha256": audit_report["dataset_sha256"],
        "image_count": len(image_paths),
        "image_size": image_size,
        "confidence": confidence,
        "iou": iou,
        "agnostic_nms": False,
        "matching_iou": 0.5,
        "metrics": metrics,
        "map50": float(np.mean([values["ap50"] for values in metrics.values()])),
        "map50_95": float(np.mean([values["ap50_95"] for values in metrics.values()])),
        "runtime": runtime_versions(),
    }
    if candidate is not None:
        accepted, failures = score_quality_gates(metrics, candidate["minimum_metrics"])
        report["accepted"] = accepted
        report["gate_failures"] = failures
        report["frozen_candidate_sha256"] = sha256_file(frozen_candidate_path)
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def _onnx_session(model_path: str | Path) -> Any:
    import onnxruntime as ort

    session = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
    input_info = session.get_inputs()[0]
    if list(input_info.shape) != [1, 3, 1024, 1024]:
        raise ValueError(f"ONNX input must be static [1, 3, 1024, 1024], got {input_info.shape}")
    return session


def _onnx_detections(
    session: Any,
    image_path: Path,
    *,
    image_size: int,
    confidence: float,
    iou: float,
    max_det: int,
) -> tuple[list[Detection], Any]:
    input_tensor, transform = _load_image_tensor(image_path, image_size)
    output_name = session.get_outputs()[0].name
    raw_output = session.run([output_name], {session.get_inputs()[0].name: input_tensor})[0]
    detections = postprocess_raw_output(
        raw_output,
        transform,
        confidence=confidence,
        iou_threshold=iou,
        max_detections=max_det,
    )
    return detections, transform


def verify_onnx_parity(
    *,
    checkpoint_path: str | Path,
    onnx_path: str | Path,
    audit_report_path: str | Path,
    output_path: str | Path,
    image_size: int,
    confidence: float,
    iou: float,
    max_det: int,
    box_tolerance: float,
    score_tolerance: float,
    sample_limit: int = 16,
) -> dict[str, Any]:
    from ultralytics import YOLO

    audit_report = json.loads(Path(audit_report_path).read_text(encoding="utf-8"))
    validation_images = [
        Path(audit_report["dataset_root"]) / image["path"]
        for image in audit_report["images"]
        if image["split"] == "val"
    ][:sample_limit]
    if not validation_images:
        raise ValueError("Validation split has no images for ONNX parity")
    model = YOLO(str(Path(checkpoint_path).resolve()))
    model.model.to("cpu").eval()
    session = _onnx_session(onnx_path)
    max_box_delta = 0.0
    max_score_delta = 0.0
    mismatched_images = []
    for image_path in validation_images:
        torch_detections, _ = _torch_detections(
            model,
            image_path,
            image_size=image_size,
            confidence=confidence,
            iou=iou,
            max_det=max_det,
            device="cpu",
        )
        onnx_detections, _ = _onnx_detections(
            session,
            image_path,
            image_size=image_size,
            confidence=confidence,
            iou=iou,
            max_det=max_det,
        )
        if len(torch_detections) != len(onnx_detections):
            mismatched_images.append(image_path.name)
            continue
        for torch_box, onnx_box in zip(torch_detections, onnx_detections, strict=True):
            if torch_box.class_id != onnx_box.class_id:
                mismatched_images.append(image_path.name)
                continue
            max_box_delta = max(
                max_box_delta,
                *(abs(left - right) for left, right in zip(
                    (torch_box.x1, torch_box.y1, torch_box.x2, torch_box.y2),
                    (onnx_box.x1, onnx_box.y1, onnx_box.x2, onnx_box.y2),
                    strict=True,
                )),
            )
            max_score_delta = max(max_score_delta, abs(torch_box.confidence - onnx_box.confidence))
    passed = (
        not mismatched_images
        and max_box_delta <= box_tolerance
        and max_score_delta <= score_tolerance
    )
    report = {
        "passed": passed,
        "image_count": len(validation_images),
        "mismatched_images": mismatched_images,
        "max_box_abs_delta": max_box_delta,
        "max_score_abs_delta": max_score_delta,
        "box_tolerance": box_tolerance,
        "score_tolerance": score_tolerance,
    }
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def benchmark_onnx_cpu(
    *,
    onnx_path: str | Path,
    audit_report_path: str | Path,
    split: str,
    output_path: str | Path,
    image_size: int,
    confidence: float,
    iou: float,
    max_det: int,
    image_limit: int = 100,
    warmup_count: int = 3,
) -> dict[str, Any]:
    import psutil

    audit_report = json.loads(Path(audit_report_path).read_text(encoding="utf-8"))
    image_paths = [
        Path(audit_report["dataset_root"]) / image["path"]
        for image in audit_report["images"]
        if image["split"] == split
    ][:image_limit]
    if not image_paths:
        raise ValueError(f"Split {split} has no images for CPU benchmark")
    session = _onnx_session(onnx_path)
    for image_path in image_paths[:warmup_count]:
        _onnx_detections(
            session,
            image_path,
            image_size=image_size,
            confidence=confidence,
            iou=iou,
            max_det=max_det,
        )
    durations = []
    process = psutil.Process()
    peak_memory = [process.memory_info().rss]
    stop_sampling = threading.Event()

    def sample_memory() -> None:
        while not stop_sampling.wait(0.01):
            peak_memory[0] = max(peak_memory[0], process.memory_info().rss)

    sampler = threading.Thread(target=sample_memory, name="omr-memory-sampler", daemon=True)
    sampler.start()
    try:
        for image_path in image_paths:
            start = time.perf_counter()
            _onnx_detections(
                session,
                image_path,
                image_size=image_size,
                confidence=confidence,
                iou=iou,
                max_det=max_det,
            )
            durations.append(time.perf_counter() - start)
            peak_memory[0] = max(peak_memory[0], process.memory_info().rss)
    finally:
        stop_sampling.set()
        sampler.join()
    report = {
        "split": split,
        "device": "cpu",
        "warmup_count": min(warmup_count, len(image_paths)),
        "measured_images": len(durations),
        "latency_ms_p95": float(np.percentile(durations, 95) * 1000),
        "latency_ms_median": float(statistics.median(durations) * 1000),
        "peak_rss_bytes": peak_memory[0],
        "memory_sampling_interval_ms": 10,
        "includes_preprocessing_and_postprocessing": True,
    }
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report

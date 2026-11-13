from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .checkpoints import sha256_file
from .dataset import CLASS_NAMES


class ReleaseError(ValueError):
    """Raised when a model does not meet its frozen release contract."""


def _validate_gates(gates: Any) -> dict[str, dict[str, float]]:
    if not isinstance(gates, dict):
        raise ReleaseError("minimum_metrics must be a mapping by class")
    required = {name: {"ap50", "ap50_95"} for name in CLASS_NAMES}
    required["response"].update({"precision", "recall"})
    required["option"].update({"iou_median", "pair_coverage"})
    normalized: dict[str, dict[str, float]] = {}
    for class_name, required_metrics in required.items():
        class_gates = gates.get(class_name)
        if not isinstance(class_gates, dict) or not required_metrics.issubset(class_gates):
            raise ReleaseError(f"Missing release gates for {class_name}: {sorted(required_metrics)}")
        normalized[class_name] = {}
        for metric_name in required_metrics:
            try:
                value = float(class_gates[metric_name])
            except (TypeError, ValueError) as error:
                raise ReleaseError(f"Gate {class_name}.{metric_name} must be numeric") from error
            if not math.isfinite(value) or not 0 <= value <= 1:
                raise ReleaseError(f"Gate {class_name}.{metric_name} must be between 0 and 1")
            normalized[class_name][metric_name] = value
    return normalized


def score_quality_gates(
    actual_metrics: dict[str, dict[str, float]], minimum_metrics: dict[str, dict[str, float]]
) -> tuple[bool, list[str]]:
    gates = _validate_gates(minimum_metrics)
    failures = []
    for class_name, class_gates in gates.items():
        actual_class = actual_metrics.get(class_name, {})
        for metric_name, minimum in class_gates.items():
            actual = actual_class.get(metric_name)
            if actual is None or not math.isfinite(float(actual)):
                failures.append(f"{class_name}.{metric_name} is missing")
            elif float(actual) < minimum:
                failures.append(f"{class_name}.{metric_name} {actual:.4f} is below {minimum:.4f}")
    return not failures, failures


def freeze_candidate(
    checkpoint_path: str | Path,
    validation_report: dict[str, Any],
    freeze_config: dict[str, Any],
    output_path: str | Path,
) -> dict[str, Any]:
    checkpoint = Path(checkpoint_path).resolve()
    if not checkpoint.is_file():
        raise ReleaseError(f"Candidate checkpoint does not exist: {checkpoint}")
    approved_by = freeze_config.get("approved_by")
    if not isinstance(approved_by, str) or not approved_by.strip():
        raise ReleaseError("approved_by must identify the person approving validation gates")
    dataset_sha256 = validation_report.get("dataset_sha256")
    if not isinstance(dataset_sha256, str) or not dataset_sha256:
        raise ReleaseError("Validation report lacks dataset_sha256")
    training_metadata = freeze_config.get("training_metadata")
    if not isinstance(training_metadata, dict):
        raise ReleaseError("training_metadata from the completed training run is required")
    if training_metadata.get("dataset_sha256") != dataset_sha256:
        raise ReleaseError("Training metadata uses a different dataset version")
    if training_metadata.get("model") != freeze_config.get("model", "unknown"):
        raise ReleaseError("Training metadata does not match the selected model")
    if not isinstance(training_metadata.get("arguments"), dict) or not isinstance(training_metadata.get("runtime"), dict):
        raise ReleaseError("Training metadata must include arguments and runtime versions")
    checkpoint_sha256 = sha256_file(checkpoint)
    if training_metadata.get("best_checkpoint_sha256") != checkpoint_sha256:
        raise ReleaseError("Training metadata does not match the selected best checkpoint")
    gates = _validate_gates(freeze_config.get("minimum_metrics"))
    passed, failures = score_quality_gates(validation_report.get("metrics", {}), gates)
    if not passed:
        raise ReleaseError(f"Validation metrics do not meet the proposed gates: {failures}")
    confidence = float(freeze_config.get("confidence", -1))
    iou = float(freeze_config.get("iou", -1))
    max_det = int(freeze_config.get("max_det", 0))
    if not 0 <= confidence <= 1 or not 0 < iou <= 1 or max_det < 1:
        raise ReleaseError("confidence, iou, and max_det are outside their valid ranges")
    parity = freeze_config.get("parity_tolerance")
    if not isinstance(parity, dict) or not parity:
        raise ReleaseError("parity_tolerance must record approved score and box tolerances")
    normalized_parity = {}
    for key in ("box_abs", "score_abs"):
        if key not in parity:
            raise ReleaseError(f"Missing parity tolerance: {key}")
        tolerance = float(parity[key])
        if not math.isfinite(tolerance) or tolerance < 0:
            raise ReleaseError(f"Parity tolerance {key} must be finite and non-negative")
        normalized_parity[key] = tolerance

    candidate = {
        "candidate_version": 1,
        "approved_by": approved_by.strip(),
        "frozen_at": datetime.now(UTC).isoformat(),
        "model": freeze_config.get("model", "unknown"),
        "checkpoint_path": str(checkpoint),
        "checkpoint_sha256": checkpoint_sha256,
        "training_metadata": training_metadata,
        "dataset_sha256": dataset_sha256,
        "validation_metrics": validation_report["metrics"],
        "minimum_metrics": gates,
        "confidence": confidence,
        "iou": iou,
        "max_det": max_det,
        "parity_tolerance": normalized_parity,
    }
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = destination.with_suffix(destination.suffix + ".tmp")
    temporary_path.write_text(json.dumps(candidate, indent=2, ensure_ascii=False), encoding="utf-8")
    temporary_path.replace(destination)
    return candidate


def load_frozen_candidate(candidate_path: str | Path) -> dict[str, Any]:
    try:
        candidate = json.loads(Path(candidate_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ReleaseError(f"Cannot read frozen candidate: {error}") from error
    if not isinstance(candidate, dict) or candidate.get("candidate_version") != 1:
        raise ReleaseError("Frozen candidate has an unsupported format")
    checkpoint = Path(candidate.get("checkpoint_path", ""))
    if not checkpoint.is_file() or sha256_file(checkpoint) != candidate.get("checkpoint_sha256"):
        raise ReleaseError("Frozen candidate checkpoint is missing or its hash changed")
    return candidate


def write_json_atomic(path: str | Path, value: dict[str, Any]) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = destination.with_suffix(destination.suffix + ".tmp")
    temporary_path.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")
    temporary_path.replace(destination)


def release_model_package(
    *,
    candidate_path: str | Path,
    onnx_path: str | Path,
    test_report_path: str | Path,
    parity_report_path: str | Path,
    benchmark_report_path: str | Path,
    release_directory: str | Path,
    run_id: str,
    license_reviewed: bool,
    license_note: str,
    runtime: dict[str, str],
) -> dict[str, Any]:
    candidate = load_frozen_candidate(candidate_path)
    test_report = json.loads(Path(test_report_path).read_text(encoding="utf-8"))
    parity_report = json.loads(Path(parity_report_path).read_text(encoding="utf-8"))
    benchmark_report = json.loads(Path(benchmark_report_path).read_text(encoding="utf-8"))
    if test_report.get("split") != "test":
        raise ReleaseError("Test report must evaluate the reserved test split")
    test_metrics_passed, test_failures = score_quality_gates(
        test_report.get("metrics", {}), candidate["minimum_metrics"]
    )
    if not test_report.get("accepted") or not test_metrics_passed:
        failure_detail = f": {test_failures}" if test_failures else ""
        raise ReleaseError(f"Test report has not passed all frozen quality gates{failure_detail}")
    if test_report.get("frozen_candidate_sha256") != sha256_file(candidate_path):
        raise ReleaseError("Test report does not match the frozen candidate")
    if test_report.get("dataset_sha256") != candidate["dataset_sha256"]:
        raise ReleaseError("Test report uses a different dataset version")
    if not parity_report.get("passed"):
        raise ReleaseError("PyTorch and ONNX parity report has not passed")
    if benchmark_report.get("device") != "cpu" or not benchmark_report.get("measured_images"):
        raise ReleaseError("A CPU benchmark report is required for release")
    onnx_file = Path(onnx_path).resolve()
    if not onnx_file.is_file():
        raise ReleaseError(f"ONNX model does not exist: {onnx_file}")
    checkpoint_file = Path(candidate["checkpoint_path"])
    training_metadata = candidate.get("training_metadata")
    if not isinstance(training_metadata, dict) or not training_metadata.get("runtime"):
        raise ReleaseError("Training runtime metadata is required for release")
    if training_metadata.get("best_checkpoint_sha256") != candidate["checkpoint_sha256"]:
        raise ReleaseError("Training metadata does not match the frozen best checkpoint")
    if not license_reviewed or not license_note.strip():
        raise ReleaseError("Review and record the applicable model license before release")

    destination = Path(release_directory)
    destination.mkdir(parents=True, exist_ok=True)
    artifact_sources = {
        "best.pt": checkpoint_file,
        "best.onnx": onnx_file,
    }
    artifact_hashes = {}
    for name, source in artifact_sources.items():
        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(dir=destination, delete=False) as temporary_file:
                temporary_path = Path(temporary_file.name)
                with source.open("rb") as source_file:
                    shutil.copyfileobj(source_file, temporary_file, length=1024 * 1024)
                temporary_file.flush()
                os.fsync(temporary_file.fileno())
            os.replace(temporary_path, destination / name)
        except OSError:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
            raise
        artifact_hashes[name] = sha256_file(destination / name)

    try:
        source_revision = subprocess.run(
            ["git", "rev-parse", "HEAD"], check=True, capture_output=True, text=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        source_revision = "unknown"
    metadata = {
        "contract_version": 1,
        "run_id": run_id,
        "source_revision": source_revision,
        "dataset_sha256": candidate["dataset_sha256"],
        "checkpoint_sha256": artifact_hashes["best.pt"],
        "onnx_sha256": artifact_hashes["best.onnx"],
        "model": candidate.get("model"),
        "training": training_metadata,
        "approved_by": candidate["approved_by"],
        "frozen_at": candidate["frozen_at"],
        "class_names": {str(index): name for index, name in enumerate(CLASS_NAMES)},
        "image_size": 1024,
        "input": {
            "shape": [1, 3, 1024, 1024],
            "dtype": "float32",
            "layout": "NCHW",
            "color": "RGB",
            "normalization": "divide by 255",
            "letterbox_value": 114,
        },
        "output": {"shape": [1, 8, "N"], "layout": "xywh plus four class scores"},
        "inference": {
            "confidence": candidate["confidence"],
            "iou": candidate["iou"],
            "agnostic_nms": False,
            "max_det": candidate["max_det"],
        },
        "quality_gates": candidate["minimum_metrics"],
        "test_metrics": test_report["metrics"],
        "cpu_benchmark": benchmark_report,
        "onnx_parity": parity_report,
        "runtime": runtime,
        "license_reviewed": True,
        "license_note": license_note.strip(),
    }
    write_json_atomic(destination / "model_metadata.json", metadata)
    return metadata

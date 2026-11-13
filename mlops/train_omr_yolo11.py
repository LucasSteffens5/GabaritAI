from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any

from omr_pipeline.checkpoints import sha256_file
from omr_pipeline.dataset import audit_dataset
from omr_pipeline.evaluation import benchmark_onnx_cpu, evaluate_model, verify_onnx_parity
from omr_pipeline.release import (
    freeze_candidate,
    load_frozen_candidate,
    release_model_package,
)
from omr_pipeline.training import runtime_versions, train_model


def _read_json(path: str | Path) -> dict[str, Any]:
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return value


def _write_json(path: str | Path, value: dict[str, Any]) -> None:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = output_path.with_suffix(output_path.suffix + ".tmp")
    temporary_path.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")
    temporary_path.replace(output_path)


def _validate_run_id(run_id: str) -> None:
    if not run_id or Path(run_id).name != run_id or run_id in {".", ".."}:
        raise ValueError("run-id must be a non-empty directory name without path components")


def _preflight(device: str) -> dict[str, Any]:
    try:
        import torch
    except ImportError as error:
        raise RuntimeError("PyTorch is not available in this Colab runtime") from error
    if device != "cpu" and not torch.cuda.is_available():
        raise RuntimeError("A CUDA device was requested, but this Colab runtime has no CUDA GPU")
    if device == "cpu":
        torch_device = torch.device("cpu")
    elif device.isdigit():
        torch_device = torch.device(f"cuda:{device}")
    else:
        torch_device = torch.device(device)
    if torch_device.type == "cuda":
        if torch_device.index is not None and torch_device.index >= torch.cuda.device_count():
            raise RuntimeError(f"Requested CUDA device {device} is unavailable")
        probe = torch.ones((1,), device=torch_device) * 2
        device_name = torch.cuda.get_device_name(torch_device)
        memory_bytes = torch.cuda.get_device_properties(torch_device).total_memory
    else:
        probe = torch.ones((1,), device=torch_device) * 2
        device_name = "cpu"
        memory_bytes = None
    if float(probe.item()) != 2.0:
        raise RuntimeError("PyTorch device preflight calculation returned an unexpected result")
    return {
        "device": str(torch_device),
        "name": device_name,
        "memory_bytes": memory_bytes,
        "cuda_version": torch.version.cuda,
        "runtime": runtime_versions(),
    }


def _command_validate(arguments: argparse.Namespace) -> dict[str, Any]:
    report = audit_dataset(
        arguments.data,
        arguments.manifest,
        arguments.output_dir,
        split_seed=arguments.seed,
        sample_limit=arguments.sample_limit,
    )
    return report


def _command_train(arguments: argparse.Namespace) -> dict[str, Any]:
    _validate_run_id(arguments.run_id)
    preflight = _preflight(arguments.device)
    report = _read_json(arguments.audit_report)
    data_yaml = Path(arguments.data_yaml).resolve()
    if report["dataset_sha256"] != arguments.dataset_sha256:
        raise ValueError("Provided dataset hash does not match the audited dataset")
    if str(data_yaml) != str(Path(report["prepared_data_yaml"]).resolve()):
        raise ValueError("Training data.yaml must be the file produced by dataset audit")
    return {
        "preflight": preflight,
        "training": train_model(
            model_name=arguments.model,
            data_yaml=data_yaml,
            dataset_sha256=arguments.dataset_sha256,
            run_id=arguments.run_id,
            drive_run_directory=Path(arguments.drive_runs_dir) / arguments.run_id,
            local_run_directory=Path(arguments.local_runs_dir) / arguments.run_id,
            epochs=arguments.epochs,
            batch=arguments.batch,
            device=arguments.device,
            image_size=arguments.imgsz,
            resume=arguments.resume,
        ),
    }


def _command_evaluate(arguments: argparse.Namespace) -> dict[str, Any]:
    return evaluate_model(
        checkpoint_path=arguments.checkpoint,
        prepared_data_yaml=arguments.data_yaml,
        audit_report_path=arguments.audit_report,
        split=arguments.split,
        output_path=arguments.output,
        image_size=arguments.imgsz,
        confidence=arguments.conf,
        iou=arguments.iou,
        max_det=arguments.max_det,
        device=arguments.device,
        frozen_candidate_path=arguments.candidate,
    )


def _command_freeze(arguments: argparse.Namespace) -> dict[str, Any]:
    validation_report = _read_json(arguments.validation_report)
    freeze_config = _read_json(arguments.config)
    return freeze_candidate(
        arguments.checkpoint,
        validation_report,
        freeze_config,
        arguments.output,
    )


def _command_export(arguments: argparse.Namespace) -> dict[str, Any]:
    from ultralytics import YOLO

    candidate = load_frozen_candidate(arguments.candidate)
    checkpoint = Path(candidate["checkpoint_path"])
    if sha256_file(checkpoint) != candidate["checkpoint_sha256"]:
        raise ValueError("Frozen candidate checkpoint has changed")
    model = YOLO(str(checkpoint))
    exported_path = Path(
        model.export(
            format="onnx",
            imgsz=1024,
            batch=1,
            simplify=True,
            dynamic=False,
            nms=False,
            half=False,
            device="cpu",
        )
    )
    destination = Path(arguments.output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(exported_path, destination)
    return {
        "onnx_path": str(destination.resolve()),
        "onnx_sha256": sha256_file(destination),
        "input_shape": [1, 3, 1024, 1024],
        "candidate_sha256": candidate["checkpoint_sha256"],
    }


def _command_parity(arguments: argparse.Namespace) -> dict[str, Any]:
    candidate = load_frozen_candidate(arguments.candidate)
    return verify_onnx_parity(
        checkpoint_path=candidate["checkpoint_path"],
        onnx_path=arguments.onnx,
        audit_report_path=arguments.audit_report,
        output_path=arguments.output,
        image_size=1024,
        confidence=float(candidate["confidence"]),
        iou=float(candidate["iou"]),
        max_det=int(candidate["max_det"]),
        box_tolerance=float(candidate["parity_tolerance"]["box_abs"]),
        score_tolerance=float(candidate["parity_tolerance"]["score_abs"]),
    )


def _command_benchmark(arguments: argparse.Namespace) -> dict[str, Any]:
    candidate = load_frozen_candidate(arguments.candidate)
    return benchmark_onnx_cpu(
        onnx_path=arguments.onnx,
        audit_report_path=arguments.audit_report,
        split=arguments.split,
        output_path=arguments.output,
        image_size=1024,
        confidence=float(candidate["confidence"]),
        iou=float(candidate["iou"]),
        max_det=int(candidate["max_det"]),
        image_limit=arguments.image_limit,
        warmup_count=arguments.warmup_count,
    )


def _command_release(arguments: argparse.Namespace) -> dict[str, Any]:
    if not arguments.license_reviewed:
        raise ValueError("Pass --license-reviewed only after reviewing applicable terms")
    return release_model_package(
        candidate_path=arguments.candidate,
        onnx_path=arguments.onnx,
        test_report_path=arguments.test_report,
        parity_report_path=arguments.parity_report,
        benchmark_report_path=arguments.benchmark_report,
        release_directory=arguments.output_dir,
        run_id=arguments.run_id,
        license_reviewed=arguments.license_reviewed,
        license_note=arguments.license_note,
        runtime=runtime_versions(),
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="YOLO11 OMR dataset, training and release pipeline")
    commands = parser.add_subparsers(dest="command", required=True)

    validate = commands.add_parser("validate", help="Audit the dataset and create YOLO split files")
    validate.add_argument("--data", required=True, type=Path)
    validate.add_argument("--manifest", required=True, type=Path)
    validate.add_argument("--output-dir", required=True, type=Path)
    validate.add_argument("--seed", type=int, default=42)
    validate.add_argument("--sample-limit", type=int, default=8)
    validate.set_defaults(handler=_command_validate)

    train = commands.add_parser("train", help="Train a YOLO11 model or resume an interrupted run")
    train.add_argument("--data-yaml", required=True, type=Path)
    train.add_argument("--audit-report", required=True, type=Path)
    train.add_argument("--dataset-sha256", required=True)
    train.add_argument("--run-id", required=True)
    train.add_argument("--model", choices=("yolo11n.pt", "yolo11s.pt", "yolo11m.pt"), default="yolo11s.pt")
    train.add_argument("--imgsz", type=int, choices=(1024, 1280), default=1024)
    train.add_argument("--epochs", type=int, default=100)
    train.add_argument("--batch", type=int, default=-1)
    train.add_argument("--device", default="0")
    train.add_argument("--drive-runs-dir", required=True, type=Path)
    train.add_argument("--local-runs-dir", type=Path, default=Path("/content/omr-runs"))
    train.add_argument("--resume", action="store_true")
    train.set_defaults(handler=_command_train)

    evaluate = commands.add_parser("evaluate", help="Evaluate a checkpoint on val or frozen test")
    evaluate.add_argument("--checkpoint", required=True, type=Path)
    evaluate.add_argument("--data-yaml", required=True, type=Path)
    evaluate.add_argument("--audit-report", required=True, type=Path)
    evaluate.add_argument("--split", choices=("val", "test"), required=True)
    evaluate.add_argument("--output", required=True, type=Path)
    evaluate.add_argument("--imgsz", type=int, choices=(1024, 1280), default=1024)
    evaluate.add_argument("--conf", type=float, default=0.25)
    evaluate.add_argument("--iou", type=float, default=0.55)
    evaluate.add_argument("--max-det", type=int, default=300)
    evaluate.add_argument("--device", default="cpu")
    evaluate.add_argument("--candidate", type=Path)
    evaluate.set_defaults(handler=_command_evaluate)

    freeze = commands.add_parser("freeze", help="Freeze a human-approved candidate and validation gates")
    freeze.add_argument("--checkpoint", required=True, type=Path)
    freeze.add_argument("--validation-report", required=True, type=Path)
    freeze.add_argument("--config", required=True, type=Path)
    freeze.add_argument("--output", required=True, type=Path)
    freeze.set_defaults(handler=_command_freeze)

    export = commands.add_parser("export", help="Export a frozen candidate to static FP32 ONNX")
    export.add_argument("--candidate", required=True, type=Path)
    export.add_argument("--output", required=True, type=Path)
    export.set_defaults(handler=_command_export)

    parity = commands.add_parser("parity", help="Compare PyTorch and ONNX detections on validation images")
    parity.add_argument("--candidate", required=True, type=Path)
    parity.add_argument("--onnx", required=True, type=Path)
    parity.add_argument("--audit-report", required=True, type=Path)
    parity.add_argument("--output", required=True, type=Path)
    parity.set_defaults(handler=_command_parity)

    benchmark = commands.add_parser("benchmark", help="Measure ONNX CPU latency and memory")
    benchmark.add_argument("--candidate", required=True, type=Path)
    benchmark.add_argument("--onnx", required=True, type=Path)
    benchmark.add_argument("--audit-report", required=True, type=Path)
    benchmark.add_argument("--split", choices=("val", "test"), default="test")
    benchmark.add_argument("--output", required=True, type=Path)
    benchmark.add_argument("--image-limit", type=int, default=100)
    benchmark.add_argument("--warmup-count", type=int, default=3)
    benchmark.set_defaults(handler=_command_benchmark)

    release = commands.add_parser("release", help="Publish artifacts after all acceptance evidence passes")
    release.add_argument("--candidate", required=True, type=Path)
    release.add_argument("--onnx", required=True, type=Path)
    release.add_argument("--test-report", required=True, type=Path)
    release.add_argument("--parity-report", required=True, type=Path)
    release.add_argument("--benchmark-report", required=True, type=Path)
    release.add_argument("--output-dir", required=True, type=Path)
    release.add_argument("--run-id", required=True)
    release.add_argument("--license-reviewed", action="store_true")
    release.add_argument("--license-note", required=True)
    release.set_defaults(handler=_command_release)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    arguments = parser.parse_args(argv)
    try:
        result = arguments.handler(arguments)
    except (OSError, ValueError, RuntimeError, KeyError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

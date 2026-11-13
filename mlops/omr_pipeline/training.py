from __future__ import annotations

import hashlib
import importlib.metadata
import json
import platform
import shutil
from pathlib import Path
from typing import Any

from .checkpoints import (
    mark_training_completed,
    save_checkpoint_snapshot,
    sha256_file,
    validate_resume_checkpoint,
)
from .dataset import CLASS_NAMES

DEFAULT_TRAIN_ARGUMENTS: dict[str, Any] = {
    "imgsz": 1024,
    "rect": True,
    "seed": 42,
    "deterministic": True,
    "optimizer": "AdamW",
    "lr0": 0.001,
    "lrf": 0.01,
    "cos_lr": True,
    "box": 8.5,
    "cls": 0.5,
    "dfl": 1.5,
    "epochs": 100,
    "patience": 25,
    "fliplr": 0.0,
    "flipud": 0.0,
    "mosaic": 0.0,
    "mixup": 0.0,
    "cutmix": 0.0,
    "copy_paste": 0.0,
    "degrees": 7.0,
    "shear": 2.0,
    "perspective": 0.0003,
    "scale": 0.2,
    "translate": 0.1,
    "hsv_h": 0.01,
    "hsv_s": 0.5,
    "hsv_v": 0.4,
}


def _config_fingerprint(configuration: dict[str, Any]) -> str:
    serialized = json.dumps(configuration, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def runtime_versions() -> dict[str, str]:
    packages = (
        "ultralytics",
        "torch",
        "torchvision",
        "numpy",
        "Pillow",
        "PyYAML",
        "onnx",
        "onnxruntime",
        "onnxslim",
        "psutil",
    )
    versions = {}
    versions["python"] = platform.python_version()
    for package in packages:
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            versions[package] = "not-installed"
    try:
        import torch

        versions["cuda"] = str(torch.version.cuda or "cpu")
        versions["gpu"] = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu"
    except ImportError:
        versions["cuda"] = "not-installed"
        versions["gpu"] = "not-installed"
    return versions


def effective_training_arguments(
    *,
    model_name: str,
    data_yaml: str | Path,
    local_run_directory: str | Path,
    epochs: int,
    batch: int,
    device: str,
    image_size: int = 1024,
) -> dict[str, Any]:
    arguments = dict(DEFAULT_TRAIN_ARGUMENTS)
    arguments.update(
        {
            "data": str(Path(data_yaml).resolve()),
            "epochs": epochs,
            "batch": batch,
            "imgsz": image_size,
            "device": device,
            "workers": 2,
            "save": True,
            "save_period": 1,
            "plots": True,
            "project": str(Path(local_run_directory).resolve().parent),
            "name": Path(local_run_directory).name,
            "exist_ok": True,
            "verbose": True,
        }
    )
    if model_name not in {"yolo11n.pt", "yolo11s.pt", "yolo11m.pt"}:
        raise ValueError("Model must be one of yolo11n.pt, yolo11s.pt, or yolo11m.pt")
    if epochs < 1 or image_size not in (1024, 1280):
        raise ValueError("epochs must be positive and image_size must be 1024 or 1280")
    return arguments


def train_model(
    *,
    model_name: str,
    data_yaml: str | Path,
    dataset_sha256: str,
    run_id: str,
    drive_run_directory: str | Path,
    local_run_directory: str | Path,
    epochs: int,
    batch: int,
    device: str,
    image_size: int = 1024,
    resume: bool = False,
) -> dict[str, Any]:
    try:
        from ultralytics import YOLO
    except ImportError as error:
        raise RuntimeError("Install mlops/requirements-colab.txt before training") from error

    drive_run = Path(drive_run_directory)
    local_run = Path(local_run_directory)
    drive_run.mkdir(parents=True, exist_ok=True)
    local_run.mkdir(parents=True, exist_ok=True)
    checkpoint_directory = drive_run / "checkpoints"
    arguments = effective_training_arguments(
        model_name=model_name,
        data_yaml=data_yaml,
        local_run_directory=local_run,
        epochs=epochs,
        batch=batch,
        device=device,
        image_size=image_size,
    )
    fingerprint_arguments = {
        key: value for key, value in arguments.items() if key not in {"data", "project", "name"}
    }
    fingerprint_arguments["model"] = model_name
    runtime = runtime_versions()
    fingerprint_arguments["runtime_compatibility"] = {
        package: runtime[package]
        for package in (
            "python",
            "ultralytics",
            "torch",
            "torchvision",
            "numpy",
            "Pillow",
            "PyYAML",
            "onnx",
            "onnxruntime",
            "onnxslim",
            "psutil",
            "cuda",
        )
    }
    configuration_sha256 = _config_fingerprint(fingerprint_arguments)
    run_state_path = drive_run / "run-state.json"
    state = {
        "run_id": run_id,
        "dataset_sha256": dataset_sha256,
        "config_sha256": configuration_sha256,
        "model": model_name,
        "arguments": fingerprint_arguments,
        "runtime": runtime,
        "resumable": True,
    }
    if resume:
        checkpoint_path = validate_resume_checkpoint(
            checkpoint_directory / "last.pt",
            checkpoint_directory / "checkpoint-state.json",
            dataset_sha256=dataset_sha256,
            config_sha256=configuration_sha256,
        )
        model = YOLO(str(checkpoint_path))
    else:
        if run_state_path.exists() or (checkpoint_directory.exists() and any(checkpoint_directory.iterdir())):
            raise ValueError("Run ID already contains artifacts; use --resume or choose a new run ID")
        model = YOLO(model_name)
    run_state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")

    def persist_epoch(trainer: Any) -> None:
        save_checkpoint_snapshot(
            trainer.last,
            trainer.best,
            checkpoint_directory,
            dataset_sha256=dataset_sha256,
            config_sha256=configuration_sha256,
            epoch=int(trainer.epoch) + 1,
        )

    model.add_callback("on_model_save", persist_epoch)
    if resume:
        arguments["resume"] = True
    model.train(**arguments)
    last_checkpoint = Path(local_run) / "weights" / "last.pt"
    best_checkpoint = Path(local_run) / "weights" / "best.pt"
    if last_checkpoint.is_file():
        save_checkpoint_snapshot(
            last_checkpoint,
            best_checkpoint if best_checkpoint.is_file() else None,
            checkpoint_directory,
            dataset_sha256=dataset_sha256,
            config_sha256=configuration_sha256,
            epoch=epochs,
        )
    mark_training_completed(checkpoint_directory / "checkpoint-state.json")
    state["resumable"] = False
    state["completed"] = True
    state["best_checkpoint_sha256"] = sha256_file(best_checkpoint) if best_checkpoint.is_file() else None
    state["last_checkpoint_sha256"] = sha256_file(last_checkpoint) if last_checkpoint.is_file() else None
    state["effective_arguments"] = vars(model.trainer.args)
    state["results_csv"] = None
    results_csv = Path(model.trainer.save_dir) / "results.csv"
    if results_csv.is_file():
        copied_results = drive_run / "results.csv"
        shutil.copy2(results_csv, copied_results)
        state["results_csv"] = str(copied_results)
    state["runtime"] = runtime_versions()
    run_state_path.write_text(json.dumps(state, indent=2, default=str), encoding="utf-8")
    if not best_checkpoint.is_file():
        raise RuntimeError("Training ended without a best.pt checkpoint")
    return {
        "run_id": run_id,
        "dataset_sha256": dataset_sha256,
        "config_sha256": configuration_sha256,
        "best_checkpoint": str(checkpoint_directory / "best.pt"),
        "best_checkpoint_sha256": sha256_file(checkpoint_directory / "best.pt"),
        "runtime": state["runtime"],
        "effective_arguments": state["effective_arguments"],
    }

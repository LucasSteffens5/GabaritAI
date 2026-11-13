from __future__ import annotations

from train_omr_yolo11 import build_parser
from omr_pipeline.training import DEFAULT_TRAIN_ARGUMENTS


def test_train_command_defaults_preserve_omr_training_constraints() -> None:
    arguments = build_parser().parse_args(
        [
            "train",
            "--data-yaml",
            "data.prepared.yaml",
            "--audit-report",
            "audit-report.json",
            "--dataset-sha256",
            "data-hash",
            "--run-id",
            "synthetic-smoke",
            "--drive-runs-dir",
            "drive/runs",
        ]
    )

    assert arguments.model == "yolo11s.pt"
    assert arguments.imgsz == 1024
    assert arguments.batch == -1
    assert arguments.device == "0"
    assert DEFAULT_TRAIN_ARGUMENTS["fliplr"] == 0.0
    assert DEFAULT_TRAIN_ARGUMENTS["flipud"] == 0.0
    assert DEFAULT_TRAIN_ARGUMENTS["mosaic"] == 0.0
    assert DEFAULT_TRAIN_ARGUMENTS["mixup"] == 0.0
    assert DEFAULT_TRAIN_ARGUMENTS["cutmix"] == 0.0
    assert DEFAULT_TRAIN_ARGUMENTS["copy_paste"] == 0.0


def test_inference_pipeline_defaults_are_explicit() -> None:
    arguments = build_parser().parse_args(
        [
            "evaluate",
            "--checkpoint",
            "best.pt",
            "--data-yaml",
            "data.prepared.yaml",
            "--audit-report",
            "audit-report.json",
            "--split",
            "val",
            "--output",
            "val.json",
        ]
    )

    assert arguments.conf == 0.25
    assert arguments.iou == 0.55
    assert arguments.max_det == 300
    assert arguments.device == "cpu"

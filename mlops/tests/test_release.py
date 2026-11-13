from __future__ import annotations

import json
from pathlib import Path

import pytest

from omr_pipeline.checkpoints import CheckpointError, save_checkpoint_snapshot, sha256_file, validate_resume_checkpoint
from omr_pipeline.release import ReleaseError, freeze_candidate, release_model_package, score_quality_gates


def test_checkpoint_snapshot_is_resumable_only_with_matching_hash_and_fingerprints(tmp_path: Path) -> None:
    source = tmp_path / "local-last.pt"
    source.write_bytes(b"resumable checkpoint")
    checkpoint_dir = tmp_path / "drive-run" / "checkpoints"
    state = save_checkpoint_snapshot(
        source,
        None,
        checkpoint_dir,
        dataset_sha256="dataset-hash",
        config_sha256="config-hash",
        epoch=1,
    )

    checkpoint = validate_resume_checkpoint(
        checkpoint_dir / "last.pt",
        checkpoint_dir / "checkpoint-state.json",
        dataset_sha256="dataset-hash",
        config_sha256="config-hash",
    )

    assert checkpoint.is_file()
    assert state["epoch"] == 1


def test_checkpoint_resume_rejects_changed_dataset_or_corrupted_file(tmp_path: Path) -> None:
    source = tmp_path / "local-last.pt"
    source.write_bytes(b"resumable checkpoint")
    checkpoint_dir = tmp_path / "drive-run" / "checkpoints"
    state = save_checkpoint_snapshot(
        source,
        None,
        checkpoint_dir,
        dataset_sha256="dataset-hash",
        config_sha256="config-hash",
        epoch=1,
    )

    with pytest.raises(CheckpointError, match="dataset"):
        validate_resume_checkpoint(
            checkpoint_dir / "last.pt",
            checkpoint_dir / "checkpoint-state.json",
            dataset_sha256="other-dataset",
            config_sha256="config-hash",
        )

    with pytest.raises(CheckpointError, match="configuration"):
        validate_resume_checkpoint(
            checkpoint_dir / "last.pt",
            checkpoint_dir / "checkpoint-state.json",
            dataset_sha256="dataset-hash",
            config_sha256="other-config",
        )

    (checkpoint_dir / state["last_file"]).write_bytes(b"changed")
    with pytest.raises(CheckpointError, match="hash"):
        validate_resume_checkpoint(
            checkpoint_dir / "last.pt",
            checkpoint_dir / "checkpoint-state.json",
            dataset_sha256="dataset-hash",
            config_sha256="config-hash",
        )


def test_freeze_requires_approved_complete_gates_and_checkpoint_hash(tmp_path: Path) -> None:
    checkpoint = tmp_path / "best.pt"
    checkpoint.write_bytes(b"best checkpoint")
    validation = {"dataset_sha256": "dataset-hash", "metrics": metrics()}
    config = {
        "model": "yolo11s.pt",
        "approved_by": "reviewer",
        "confidence": 0.3,
        "iou": 0.55,
        "max_det": 300,
        "parity_tolerance": {"box_abs": 1.0, "score_abs": 0.03},
        "training_metadata": training_metadata(checkpoint),
        "minimum_metrics": minimum_metrics(),
    }

    frozen = freeze_candidate(
        checkpoint,
        validation,
        config,
        tmp_path / "frozen-candidate.json",
    )

    assert frozen["checkpoint_sha256"]
    assert frozen["dataset_sha256"] == "dataset-hash"
    assert json.loads((tmp_path / "frozen-candidate.json").read_text())["approved_by"] == "reviewer"


def test_gates_report_failure_for_low_response_recall_and_option_coverage() -> None:
    actual = metrics()
    actual["response"]["recall"] = 0.4
    actual["option"]["pair_coverage"] = 0.5

    passed, failures = score_quality_gates(actual, minimum_metrics())

    assert not passed
    assert any("response.recall" in failure for failure in failures)
    assert any("option.pair_coverage" in failure for failure in failures)


def test_freeze_rejects_unapproved_or_incomplete_gates(tmp_path: Path) -> None:
    checkpoint = tmp_path / "best.pt"
    checkpoint.write_bytes(b"best checkpoint")
    config = {"approved_by": "", "minimum_metrics": {}}

    with pytest.raises(ReleaseError):
        freeze_candidate(
            checkpoint,
            {"dataset_sha256": "dataset-hash", "metrics": metrics()},
            config,
            tmp_path / "candidate.json",
        )


@pytest.mark.parametrize(("accepted", "response_recall"), [(False, 0.9), (True, 0.2)])
def test_release_does_not_package_a_candidate_that_failed_test_gates(
    tmp_path: Path, accepted: bool, response_recall: float
) -> None:
    checkpoint = tmp_path / "best.pt"
    checkpoint.write_bytes(b"best checkpoint")
    candidate_path = tmp_path / "candidate.json"
    frozen = freeze_candidate(
        checkpoint,
        {"dataset_sha256": "dataset-hash", "metrics": metrics()},
        {
            "model": "yolo11s.pt",
            "approved_by": "reviewer",
            "confidence": 0.3,
            "iou": 0.55,
            "max_det": 300,
            "parity_tolerance": {"box_abs": 1.0, "score_abs": 0.03},
            "training_metadata": training_metadata(checkpoint),
            "minimum_metrics": minimum_metrics(),
        },
        candidate_path,
    )
    onnx_path = tmp_path / "best.onnx"
    onnx_path.write_bytes(b"onnx")
    test_metrics = metrics()
    test_metrics["response"]["recall"] = response_recall
    test_report = tmp_path / "test.json"
    test_report.write_text(
        json.dumps(
            {
                "split": "test",
                "accepted": accepted,
                "frozen_candidate_sha256": sha256_file(candidate_path),
                "dataset_sha256": frozen["dataset_sha256"],
                "metrics": test_metrics,
            }
        ),
        encoding="utf-8",
    )
    parity_report = tmp_path / "parity.json"
    parity_report.write_text(json.dumps({"passed": True}), encoding="utf-8")
    benchmark_report = tmp_path / "benchmark.json"
    benchmark_report.write_text(json.dumps({"device": "cpu", "measured_images": 1}), encoding="utf-8")
    release_dir = tmp_path / "release"

    with pytest.raises(ReleaseError, match="Test report"):
        release_model_package(
            candidate_path=candidate_path,
            onnx_path=onnx_path,
            test_report_path=test_report,
            parity_report_path=parity_report,
            benchmark_report_path=benchmark_report,
            release_directory=release_dir,
            run_id="synthetic-run",
            license_reviewed=True,
            license_note="synthetic test license",
            runtime={},
        )

    assert not (release_dir / "best.pt").exists()
    assert not (release_dir / "best.onnx").exists()


def test_approved_release_writes_expected_artifacts_and_training_metadata(tmp_path: Path) -> None:
    checkpoint = tmp_path / "best.pt"
    checkpoint.write_bytes(b"best checkpoint")
    candidate_path = tmp_path / "candidate.json"
    freeze_candidate(
        checkpoint,
        {"dataset_sha256": "dataset-hash", "metrics": metrics()},
        {
            "model": "yolo11s.pt",
            "approved_by": "reviewer",
            "confidence": 0.3,
            "iou": 0.55,
            "max_det": 300,
            "parity_tolerance": {"box_abs": 1.0, "score_abs": 0.03},
            "training_metadata": training_metadata(checkpoint),
            "minimum_metrics": minimum_metrics(),
        },
        candidate_path,
    )
    onnx_path = tmp_path / "best.onnx"
    onnx_path.write_bytes(b"onnx")
    frozen_sha256 = sha256_file(candidate_path)
    reports = {
        "test": {
            "split": "test",
            "accepted": True,
            "frozen_candidate_sha256": frozen_sha256,
            "dataset_sha256": "dataset-hash",
            "metrics": metrics(),
        },
        "parity": {"passed": True},
        "benchmark": {"device": "cpu", "measured_images": 2},
    }
    report_paths = {}
    for name, report in reports.items():
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(report), encoding="utf-8")
        report_paths[name] = path

    release_dir = tmp_path / "release"
    metadata = release_model_package(
        candidate_path=candidate_path,
        onnx_path=onnx_path,
        test_report_path=report_paths["test"],
        parity_report_path=report_paths["parity"],
        benchmark_report_path=report_paths["benchmark"],
        release_directory=release_dir,
        run_id="synthetic-run",
        license_reviewed=True,
        license_note="synthetic test license",
        runtime={"python": "3.13"},
    )

    assert {path.name for path in release_dir.iterdir()} == {"best.pt", "best.onnx", "model_metadata.json"}
    assert metadata["training"]["arguments"]["seed"] == 42
    assert json.loads((release_dir / "model_metadata.json").read_text())["test_metrics"] == metrics()


def metrics() -> dict[str, dict[str, float]]:
    return {
        name: {"ap50": 0.8, "ap50_95": 0.6, "precision": 0.9, "recall": 0.9}
        for name in ("option", "question", "question_options", "response")
    } | {"option": {"ap50": 0.8, "ap50_95": 0.6, "precision": 0.9, "recall": 0.9, "iou_median": 0.8, "pair_coverage": 0.9}}


def minimum_metrics() -> dict[str, dict[str, float]]:
    return {
        name: {"ap50": 0.5, "ap50_95": 0.3}
        for name in ("option", "question", "question_options", "response")
    } | {
        "option": {"ap50": 0.5, "ap50_95": 0.3, "iou_median": 0.7, "pair_coverage": 0.8},
        "response": {"ap50": 0.5, "ap50_95": 0.3, "precision": 0.8, "recall": 0.8},
    }


def training_metadata(checkpoint: Path) -> dict[str, object]:
    return {
        "model": "yolo11s.pt",
        "dataset_sha256": "dataset-hash",
        "best_checkpoint_sha256": sha256_file(checkpoint),
        "arguments": {"imgsz": 1024, "seed": 42},
        "runtime": {"python": "3.13", "gpu": "cpu"},
    }

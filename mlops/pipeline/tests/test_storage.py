from pathlib import Path

import pytest

import gabaritai_ml.storage as storage
from gabaritai_ml.storage import (
    export_run,
    import_run,
    latest_generation,
    publish_checkpoint,
    publish_search_attempt,
    restore_checkpoint,
    restore_search_attempts,
)


def test_checkpoint_generation_is_complete_and_checksum_verified(tmp_path: Path):
    checkpoint = tmp_path / "last.pt"
    checkpoint.write_bytes(b"checkpoint-state")
    store = tmp_path / "drive"

    generation = publish_checkpoint(checkpoint, store, "run-1", "stage1", epoch=3)

    assert latest_generation(store, "run-1", "stage1") == generation
    assert (generation / "COMPLETE.json").is_file()
    assert (generation / "last.pt").read_bytes() == b"checkpoint-state"

    (generation / "last.pt").write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="corrompido"):
        latest_generation(store, "run-1", "stage1")


def test_checkpoint_manifest_rejects_paths_outside_generation(tmp_path: Path):
    checkpoint = tmp_path / "last.pt"
    checkpoint.write_bytes(b"checkpoint-state")
    store = tmp_path / "drive"
    generation = publish_checkpoint(checkpoint, store, "run-1", "stage1", epoch=3)
    manifest_path = generation / "manifest.json"
    manifest = storage.json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"]["../outside.pt"] = "0" * 64
    manifest_path.write_text(storage.json.dumps(manifest), encoding="utf-8")
    storage._write_json(generation / "COMPLETE.json", {"manifest_sha256": storage.sha256_file(manifest_path)})

    with pytest.raises(ValueError, match="Nome de arquivo inválido"):
        latest_generation(store, "run-1", "stage1")


def test_corrupt_generation_does_not_replace_latest_valid_checkpoint(tmp_path: Path):
    checkpoint = tmp_path / "last.pt"
    checkpoint.write_bytes(b"good")
    store = tmp_path / "drive"
    good = publish_checkpoint(checkpoint, store, "run-1", "stage1", epoch=2)

    checkpoint.write_bytes(b"new")
    original_copy = storage.shutil.copy2

    def fail_on_checkpoint_copy(source, destination):
        if Path(source).name == "last.pt":
            raise OSError("simulated Drive write failure")
        return original_copy(source, destination)

    storage.shutil.copy2 = fail_on_checkpoint_copy
    with pytest.raises(OSError, match="simulated Drive write failure"):
        publish_checkpoint(checkpoint, store, "run-1", "stage1", epoch=3)
    storage.shutil.copy2 = original_copy

    assert latest_generation(store, "run-1", "stage1") == good


def test_missing_checkpoint_is_reported(tmp_path: Path):
    with pytest.raises(FileNotFoundError, match="checkpoint"):
        publish_checkpoint(
            tmp_path / "missing.pt", tmp_path / "drive", "run-1", "stage1", epoch=0
        )


def test_transfer_bundle_round_trip_preserves_checkpoint_and_rejects_config_change(tmp_path: Path):
    config = {
        "run_id": "run-1",
        "model": "yolo11m.pt",
        "workflow": "two_stage",
        "recipe": "optimized",
        "seed": 42,
        "dataset": "/content/dataset",
        "output": "/content/runs",
        "runtime": {"device": "0", "batch": 2, "workers": 2},
    }
    stage = tmp_path / "source/stage1"
    (stage / "weights").mkdir(parents=True)
    (stage / "weights/last.pt").write_bytes(b"optimizer-and-epoch-state")
    (stage / "results.csv").write_text("epoch,metrics\n7,0.5\n", encoding="utf-8")
    (stage / "args.yaml").write_text("epochs: 20\n", encoding="utf-8")
    (stage / "progress.json").write_text('{"epoch": 7}', encoding="utf-8")
    bundle = tmp_path / "run.zip"
    export_run(stage, bundle, config, "dataset-hash", "stage1")
    destination = tmp_path / "target/stage1"
    remapped = {**config, "dataset": "C:/data/dataset", "output": "C:/runs", "runtime": {"device": "cpu", "batch": 2, "workers": 2}}

    import_run(bundle, destination, remapped, "dataset-hash", "stage1")

    assert (destination / "weights/last.pt").read_bytes() == b"optimizer-and-epoch-state"
    incompatible = {**remapped, "seed": 99}
    with pytest.raises(ValueError, match="Configuração incompatível"):
        import_run(bundle, tmp_path / "other/stage1", incompatible, "dataset-hash", "stage1")


def test_colab_resume_restores_latest_complete_generation(tmp_path: Path):
    checkpoint = tmp_path / "last.pt"
    checkpoint.write_bytes(b"latest-optimizer-state")
    (tmp_path / "args.yaml").write_text("epochs: 20\n", encoding="utf-8")
    (tmp_path / "results.csv").write_text("epoch,metrics\n7,0.5\n", encoding="utf-8")
    (tmp_path / "progress.json").write_text('{"epoch": 7}', encoding="utf-8")
    store = tmp_path / "drive"
    generation = publish_checkpoint(
        checkpoint,
        store,
        "run-1",
        "stage1",
        epoch=7,
        extra_files={
            "best.pt": checkpoint,
            "args.yaml": tmp_path / "args.yaml",
            "results.csv": tmp_path / "results.csv",
            "progress.json": tmp_path / "progress.json",
        },
        metadata={"resume_fingerprint": "same-config", "dataset_sha256": "same-data"},
    )
    destination = tmp_path / "new-runtime/stage1"
    restored = restore_checkpoint(
        store, "run-1", "stage1", destination,
        expected_fingerprint="same-config", expected_dataset_sha256="same-data",
    )

    assert restored == generation
    assert (destination / "weights/last.pt").read_bytes() == b"latest-optimizer-state"
    assert (destination / "results.csv").is_file()
    assert (destination / "args.yaml").is_file()
    assert (destination / "progress.json").is_file()


def test_completed_search_attempt_is_preserved_and_incomplete_archive_is_ignored(tmp_path: Path):
    attempt = tmp_path / "attempt"
    attempt.mkdir()
    (attempt / "args.yaml").write_text("lr0: 0.001\n", encoding="utf-8")
    (attempt / "results.csv").write_text("epoch,map\n1,0.4\n", encoding="utf-8")
    store = tmp_path / "drive"

    attempt_id = publish_search_attempt(attempt, store, "run-1", 1)
    restored = restore_search_attempts(store, "run-1", tmp_path / "local-history")

    assert restored == [attempt_id]
    target = tmp_path / "local-history" / attempt_id
    assert (target / "args.yaml").read_text(encoding="utf-8") == "lr0: 0.001\n"
    assert (target / "results.csv").is_file()


def test_transfer_allows_supported_python_minor_change_when_pinned_stack_matches():
    source = {
        "python": "3.11.9",
        "torch": "2.9.1+cu128",
        "torchvision": "0.24.1+cu128",
        "ultralytics": "8.4.215",
        "code_revision": "abc123",
        "source_tree_sha256": "same-tree",
    }
    target = {**source, "python": "3.12.3"}

    storage._validate_environment_compatibility(source, target)

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any


class CheckpointError(ValueError):
    """Raised when a checkpoint cannot safely resume the matching training run."""


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_copy(source: Path, destination: Path) -> str:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as temporary_file:
            temporary_path = Path(temporary_file.name)
            with source.open("rb") as source_file:
                shutil.copyfileobj(source_file, temporary_file, length=1024 * 1024)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
        os.replace(temporary_path, destination)
    except OSError:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise
    return sha256_file(destination)


def _atomic_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    temporary_path.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary_path, path)


def save_checkpoint_snapshot(
    local_last: str | Path,
    local_best: str | Path | None,
    checkpoint_directory: str | Path,
    *,
    dataset_sha256: str,
    config_sha256: str,
    epoch: int,
) -> dict[str, Any]:
    """Copy epoch checkpoints to persistent storage and publish hashes after copying."""
    source_last = Path(local_last)
    if not source_last.is_file():
        raise CheckpointError(f"Training checkpoint does not exist: {source_last}")
    destination = Path(checkpoint_directory)
    state_path = destination / "checkpoint-state.json"
    old_state: dict[str, Any] = {}
    try:
        loaded_state = json.loads(state_path.read_text(encoding="utf-8"))
        if isinstance(loaded_state, dict):
            old_state = loaded_state
    except (OSError, json.JSONDecodeError):
        pass
    last_digest = sha256_file(source_last)
    last_version = destination / f"last-{epoch:04d}-{last_digest[:12]}.pt"
    last_hash = _atomic_copy(source_last, last_version)
    best_hash = None
    best_version: Path | None = None
    if local_best is not None and Path(local_best).is_file():
        source_best = Path(local_best)
        best_digest = sha256_file(source_best)
        best_version = destination / f"best-{epoch:04d}-{best_digest[:12]}.pt"
        best_hash = _atomic_copy(source_best, best_version)
    state = {
        "epoch": epoch,
        "dataset_sha256": dataset_sha256,
        "config_sha256": config_sha256,
        "last_file": last_version.name,
        "last_sha256": last_hash,
        "best_file": best_version.name if best_version else old_state.get("best_file"),
        "best_sha256": best_hash,
        "resumable": True,
    }
    if best_hash is None:
        state["best_sha256"] = old_state.get("best_sha256")
    _atomic_json(state_path, state)
    _atomic_copy(last_version, destination / "last.pt")
    if best_version is not None:
        _atomic_copy(best_version, destination / "best.pt")
    for previous_file in (old_state.get("last_file"), old_state.get("best_file")):
        if previous_file and previous_file not in {state["last_file"], state["best_file"]}:
            (destination / previous_file).unlink(missing_ok=True)
    return state


def validate_resume_checkpoint(
    checkpoint_path: str | Path,
    state_path: str | Path,
    *,
    dataset_sha256: str,
    config_sha256: str,
) -> Path:
    checkpoint = Path(checkpoint_path)
    state_file = Path(state_path)
    try:
        state = json.loads(state_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CheckpointError(f"Cannot read checkpoint state: {error}") from error
    if not isinstance(state, dict):
        raise CheckpointError("Checkpoint state must contain a JSON object")
    recorded_name = state.get("last_file")
    if not isinstance(recorded_name, str) or Path(recorded_name).name != recorded_name:
        raise CheckpointError("Checkpoint state contains an invalid last-file path")
    if checkpoint.name != "last.pt" or checkpoint.parent.resolve() != state_file.parent.resolve():
        raise CheckpointError("Resume checkpoint and state file must share the checkpoint directory")
    recorded_path = state_file.parent / recorded_name
    if not recorded_path.is_file():
        raise CheckpointError(f"Resume checkpoint does not exist: {checkpoint}")
    if not state.get("resumable"):
        raise CheckpointError("Checkpoint is marked as not resumable")
    if state.get("dataset_sha256") != dataset_sha256:
        raise CheckpointError("Checkpoint dataset fingerprint does not match the current dataset")
    if state.get("config_sha256") != config_sha256:
        raise CheckpointError("Checkpoint training configuration does not match")
    if sha256_file(recorded_path) != state.get("last_sha256"):
        raise CheckpointError("Resume checkpoint hash does not match its saved state")
    return recorded_path


def mark_training_completed(state_path: str | Path) -> None:
    path = Path(state_path)
    state = json.loads(path.read_text(encoding="utf-8"))
    state["resumable"] = False
    state["completed"] = True
    _atomic_json(path, state)

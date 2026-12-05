"""Checksummed checkpoint generations and portable run bundles."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from .config import resume_fingerprint


def publish_checkpoint(
    checkpoint: Path,
    store: Path,
    run_id: str,
    stage: str,
    epoch: int,
    *,
    extra_files: dict[str, Path] | None = None,
    metadata: dict[str, Any] | None = None,
) -> Path:
    """Publish a verified immutable generation before moving the latest pointer."""
    if not checkpoint.is_file():
        raise FileNotFoundError(f"checkpoint não encontrado: {checkpoint}")
    if not run_id or any(char not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for char in run_id):
        raise ValueError("run_id inválido")
    if stage not in {"stage1", "stage2", "five_class"}:
        raise ValueError("stage inválido")
    root = store.resolve() / run_id / stage
    generations = root / "generations"
    generations.mkdir(parents=True, exist_ok=True)
    name = f"epoch-{epoch:06d}-{uuid.uuid4().hex[:8]}"
    temporary = Path(tempfile.mkdtemp(prefix=".pending-", dir=generations))
    try:
        files = {"last.pt": checkpoint}
        files.update(extra_files or {})
        checksums: dict[str, str] = {}
        for name_in_generation, source in files.items():
            if Path(name_in_generation).name != name_in_generation or name_in_generation in {"COMPLETE.json", "manifest.json"}:
                raise ValueError(f"Nome de artefato inválido: {name_in_generation}")
            if not source.is_file():
                raise FileNotFoundError(f"Artefato obrigatório ausente para checkpoint: {source}")
            target = temporary / name_in_generation
            shutil.copy2(source, target)
            checksums[name_in_generation] = sha256_file(target)
            if checksums[name_in_generation] != sha256_file(source):
                raise OSError(f"Checksum divergente ao persistir {name_in_generation}")
        manifest = {"run_id": run_id, "stage": stage, "epoch": epoch, "files": checksums, "metadata": metadata or {}}
        _write_json(temporary / "manifest.json", manifest)
        _write_json(temporary / "COMPLETE.json", {"manifest_sha256": sha256_file(temporary / "manifest.json")})
        final = generations / name
        os.replace(temporary, final)
        _write_json(root / "LATEST.json", {"generation": name})
        return final
    except Exception:
        shutil.rmtree(temporary, ignore_errors=True)
        raise


def latest_generation(store: Path, run_id: str, stage: str) -> Path:
    """Return the latest complete generation after verifying its manifest and files."""
    root = store.resolve() / run_id / stage
    pointer = json.loads((root / "LATEST.json").read_text(encoding="utf-8"))
    name = pointer.get("generation")
    if not isinstance(name, str) or PurePosixPath(name).name != name or not name.startswith("epoch-"):
        raise ValueError("Ponteiro de checkpoint inválido")
    generation = root / "generations" / name
    marker_path = generation / "COMPLETE.json"
    manifest_path = generation / "manifest.json"
    marker = json.loads(marker_path.read_text(encoding="utf-8"))
    if marker.get("manifest_sha256") != sha256_file(manifest_path):
        raise ValueError("Manifesto do checkpoint incompleto ou corrompido")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("run_id") != run_id or manifest.get("stage") != stage:
        raise ValueError("Geração de checkpoint pertence a outra execução")
    manifest_files = manifest.get("files")
    if not isinstance(manifest_files, dict):
        raise ValueError("Manifesto do checkpoint não contém uma lista de arquivos válida")
    for filename, digest in manifest_files.items():
        if not isinstance(filename, str) or Path(filename).name != filename or filename in {".", ".."}:
            raise ValueError(f"Nome de arquivo inválido no checkpoint: {filename}")
        path = generation / filename
        if not path.is_file() or sha256_file(path) != digest:
            raise ValueError(f"Checkpoint corrompido: {filename}")
    return generation


def restore_checkpoint(
    store: Path,
    run_id: str,
    stage: str,
    stage_dir: Path,
    *,
    expected_fingerprint: str,
    expected_dataset_sha256: str,
    expected_environment: dict[str, Any] | None = None,
) -> Path:
    """Restore the verified Drive generation and Ultralytics resume sidecars."""
    generation = latest_generation(store, run_id, stage)
    manifest = json.loads((generation / "manifest.json").read_text(encoding="utf-8"))
    metadata = manifest.get("metadata", {})
    if metadata.get("resume_fingerprint") != expected_fingerprint:
        raise ValueError("Configuração do checkpoint no Drive não corresponde à execução")
    if metadata.get("dataset_sha256") != expected_dataset_sha256:
        raise ValueError("Dataset do checkpoint no Drive não corresponde à execução")
    _validate_environment_compatibility(metadata.get("environment"), expected_environment)
    files = manifest["files"]
    if "last.pt" not in files:
        raise ValueError("Geração persistida não contém last.pt")
    stage_dir.mkdir(parents=True, exist_ok=True)
    names = sorted(files, key=lambda name: name == "last.pt")
    for name in names:
        if name not in {"last.pt", "best.pt", "args.yaml", "results.csv", "progress.json", "initial-weights.json", "run.json"}:
            continue
        if name == "run.json":
            continue
        if name == "initial-weights.json":
            target = stage_dir.parent / f"initial-weights-{stage}.json"
        else:
            target = stage_dir / "weights" / name if name.endswith(".pt") else stage_dir / name
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
        shutil.copy2(generation / name, temporary)
        if sha256_file(temporary) != files[name]:
            temporary.unlink(missing_ok=True)
            raise OSError(f"Checksum divergente ao restaurar {name}")
        os.replace(temporary, target)
    remote_run = generation / "run.json"
    if remote_run.is_file():
        run_path = stage_dir.parent / "run.json"
        local_run = json.loads(run_path.read_text(encoding="utf-8")) if run_path.is_file() else {}
        remote_metadata = json.loads(remote_run.read_text(encoding="utf-8"))
        if "initial_weights" in remote_metadata:
            local_run["initial_weights"] = remote_metadata["initial_weights"]
        if "resume_history" in remote_metadata:
            local_run["resume_history"] = remote_metadata["resume_history"]
        if "environment_history" in remote_metadata:
            local_run["environment_history"] = remote_metadata["environment_history"]
        _write_json(run_path, local_run)
    return generation


def publish_search_attempt(
    attempt_dir: Path,
    store: Path,
    run_id: str,
    attempt_number: int,
    *,
    metadata: dict[str, Any] | None = None,
) -> str:
    """Persist completed tuning metadata as an immutable Drive archive."""
    if not attempt_dir.is_dir():
        raise FileNotFoundError(f"Tentativa de busca ausente: {attempt_dir}")
    root = store.resolve() / run_id / "search" / "attempts"
    root.mkdir(parents=True, exist_ok=True)
    attempt_id = f"attempt-{attempt_number:04d}-{uuid.uuid4().hex[:8]}"
    temporary = root / f".{attempt_id}.tmp"
    archive_path = root / f"{attempt_id}.zip"
    files = sorted(
        path for path in attempt_dir.rglob("*")
        if path.is_file() and path.suffix.lower() in {".csv", ".yaml", ".yml", ".json", ".txt"}
    )
    checksums = {path.relative_to(attempt_dir).as_posix(): sha256_file(path) for path in files}
    if not checksums:
        raise ValueError(f"Tentativa concluída sem resultados para persistir: {attempt_dir}")
    manifest = {
        "run_id": run_id,
        "attempt": attempt_id,
        "source_dir": str(attempt_dir),
        "files": checksums,
        "metadata": metadata or {},
    }
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_STORED) as archive:
            archive.writestr("manifest.json", json.dumps(manifest, indent=2, sort_keys=True))
            for path in files:
                archive.write(path, path.relative_to(attempt_dir).as_posix())
        os.replace(temporary, archive_path)
        _write_json(root / f"{attempt_id}.COMPLETE.json", {"archive_sha256": sha256_file(archive_path)})
    except Exception:
        temporary.unlink(missing_ok=True)
        archive_path.unlink(missing_ok=True)
        raise
    return attempt_id


def restore_search_attempts(
    store: Path,
    run_id: str,
    destination: Path,
    *,
    expected_fingerprint: str | None = None,
    expected_dataset_sha256: str | None = None,
) -> list[str]:
    """Restore only complete, checksummed search-attempt records."""
    root = store.resolve() / run_id / "search" / "attempts"
    if not root.is_dir():
        return []
    destination.mkdir(parents=True, exist_ok=True)
    restored = []
    for marker_path in sorted(root.glob("attempt-*.COMPLETE.json")):
        attempt_id = marker_path.name.removesuffix(".COMPLETE.json")
        archive_path = root / f"{attempt_id}.zip"
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
        if not archive_path.is_file() or sha256_file(archive_path) != marker.get("archive_sha256"):
            continue
        with zipfile.ZipFile(archive_path) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            if manifest.get("run_id") != run_id or manifest.get("attempt") != attempt_id:
                raise ValueError(f"Manifesto da busca inválido: {attempt_id}")
            metadata = manifest.get("metadata", {})
            if expected_fingerprint is not None and metadata.get("resume_fingerprint") != expected_fingerprint:
                raise ValueError(f"Configuração da busca incompatível: {attempt_id}")
            if expected_dataset_sha256 is not None and metadata.get("dataset_sha256") != expected_dataset_sha256:
                raise ValueError(f"Dataset da busca incompatível: {attempt_id}")
            for name, expected in manifest["files"].items():
                relative = PurePosixPath(name)
                if relative.is_absolute() or ".." in relative.parts:
                    raise ValueError(f"Caminho inválido no histórico de busca: {name}")
                if sha256_bytes(archive.read(name)) != expected:
                    raise ValueError(f"Checksum inválido no histórico de busca: {name}")
            target = destination / attempt_id
            if target.exists():
                restored.append(attempt_id)
                continue
            temporary = destination / f".{attempt_id}.{uuid.uuid4().hex}.tmp"
            try:
                temporary.mkdir()
                for name in manifest["files"]:
                    target_file = temporary.joinpath(*PurePosixPath(name).parts)
                    target_file.parent.mkdir(parents=True, exist_ok=True)
                    target_file.write_bytes(archive.read(name))
                os.replace(temporary, target)
            except Exception:
                shutil.rmtree(temporary, ignore_errors=True)
                raise
        restored.append(attempt_id)
    return restored


def export_run(stage_dir: Path, destination: Path, config: dict[str, Any], dataset_sha256: str, stage: str) -> Path:
    """Package the resumable trainer state and integrity metadata for transfer."""
    last = stage_dir / "weights" / "last.pt"
    if not last.is_file():
        raise FileNotFoundError(f"checkpoint last.pt não encontrado: {last}")
    destination = destination.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    run_dir = stage_dir.parent
    stage_files = [last, stage_dir / "weights" / "best.pt", stage_dir / "results.csv", stage_dir / "args.yaml"]
    source_files = [run_dir / "configuration.json", run_dir / "run.json", run_dir / "dataset-manifest.json", run_dir / "environment.json"]
    source_files.extend(sorted(run_dir.glob("initial-weights-*.json")))
    included: dict[str, Path] = {
        f"stage/{path.relative_to(stage_dir).as_posix()}": path for path in stage_files if path.is_file()
    }
    included.update({f"source/{path.name}": path for path in source_files if path.is_file()})
    manifest = {
        "format_version": 1,
        "run_id": config["run_id"],
        "stage": stage,
        "model": config["model"],
        "resume_fingerprint": resume_fingerprint(config),
        "dataset_sha256": dataset_sha256,
        "environment": json.loads((run_dir / "environment.json").read_text(encoding="utf-8"))
        if (run_dir / "environment.json").is_file()
        else None,
        "files": {name: sha256_file(path) for name, path in included.items()},
    }
    temporary = destination.with_name(f".{destination.name}.{uuid.uuid4().hex}.tmp")
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_STORED) as archive:
            archive.writestr("bundle.json", json.dumps(manifest, indent=2, sort_keys=True))
            for name, path in included.items():
                archive.write(path, name)
        os.replace(temporary, destination)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    return destination


def import_run(
    bundle: Path,
    stage_dir: Path,
    config: dict[str, Any],
    dataset_sha256: str,
    stage: str,
    *,
    current_environment: dict[str, Any] | None = None,
) -> None:
    """Verify a portable bundle before extracting it into an empty stage directory."""
    if stage_dir.exists():
        raise FileExistsError(f"Destino de estágio já existe: {stage_dir}")
    with zipfile.ZipFile(bundle) as archive:
        manifest = json.loads(archive.read("bundle.json"))
        if manifest.get("format_version") != 1:
            raise ValueError("Versão do pacote incompatível")
        if manifest.get("model") != config["model"] or manifest.get("stage") != stage or manifest.get("run_id") != config["run_id"]:
            raise ValueError("Modelo ou estágio do pacote incompatível")
        if manifest.get("resume_fingerprint") != resume_fingerprint(config):
            raise ValueError("Configuração incompatível: parâmetros de treino não correspondem ao pacote")
        if manifest.get("dataset_sha256") != dataset_sha256:
            raise ValueError("Dataset incompatível com o pacote")
        source_environment = manifest.get("environment")
        if source_environment and current_environment:
            _validate_environment_compatibility(source_environment, current_environment)
        file_hashes = manifest.get("files")
        if not isinstance(file_hashes, dict) or "stage/weights/last.pt" not in file_hashes:
            raise ValueError("Pacote sem checkpoint retomável")
        for name, expected in file_hashes.items():
            relative = PurePosixPath(name)
            if relative.is_absolute() or ".." in relative.parts or relative.parts[0] not in {"stage", "source"}:
                raise ValueError(f"Caminho inválido no pacote: {name}")
            if sha256_bytes(archive.read(name)) != expected:
                raise ValueError(f"Checksum inválido no pacote: {name}")
        temporary = stage_dir.with_name(f".{stage_dir.name}.{uuid.uuid4().hex}.tmp")
        try:
            temporary.mkdir(parents=True)
            for name in file_hashes:
                relative = PurePosixPath(name)
                target = temporary.joinpath(*relative.parts[1:])
                if relative.parts[0] == "source":
                    target = temporary / "source" / relative.parts[1]
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.read(name))
            stage_dir.parent.mkdir(parents=True, exist_ok=True)
            os.replace(temporary, stage_dir)
        except Exception:
            shutil.rmtree(temporary, ignore_errors=True)
            raise


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _validate_environment_compatibility(source: dict[str, Any] | None, target: dict[str, Any] | None) -> None:
    if not source or not target:
        return
    for key in ("ultralytics", "torch", "torchvision", "code_revision", "source_tree_sha256"):
        if source.get(key) != target.get(key):
            raise ValueError(f"Versão ou revisão incompatível no checkpoint: {key}")


def _write_json(path: Path, value: dict[str, Any]) -> None:
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(temporary, path)

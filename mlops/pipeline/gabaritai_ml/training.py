"""Ultralytics training, resumption and evaluation entry points."""

from __future__ import annotations

import json
import hashlib
import importlib.metadata
import os
import platform
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from .config import resume_fingerprint
from .dataset import CLASS_NAMES, validate_dataset, write_original_data_yaml
from .storage import publish_checkpoint, publish_search_attempt, restore_checkpoint, restore_search_attempts, sha256_file

ULTRALYTICS_VERSION = "8.4.215"
TORCH_VERSION = "2.9.1"
TORCHVISION_VERSION = "0.24.1"


def validate_environment(config: dict[str, Any]) -> dict[str, Any]:
    """Check the pinned framework and requested device before any experiment starts."""
    import torch
    import ultralytics
    import torchvision

    if sys.version_info[:2] not in {(3, 11), (3, 12)}:
        raise RuntimeError(
            f"Python 3.11 ou 3.12 é suportado; encontrado {platform.python_version()}"
        )
    if ultralytics.__version__ != ULTRALYTICS_VERSION:
        raise RuntimeError(
            f"Ultralytics {ULTRALYTICS_VERSION} é obrigatório; encontrado {ultralytics.__version__}. "
            "Instale mlops/pipeline/requirements-runtime.txt e não atualize durante uma retomada."
        )
    if torch.__version__.split("+")[0] != TORCH_VERSION:
        raise RuntimeError(f"PyTorch {TORCH_VERSION} é obrigatório; encontrado {torch.__version__}")
    if torchvision.__version__.split("+")[0] != TORCHVISION_VERSION:
        raise RuntimeError(f"TorchVision {TORCHVISION_VERSION} é obrigatório; encontrado {torchvision.__version__}")
    if torch.cuda.is_available() and torch.version.cuda != "12.8":
        raise RuntimeError(f"CUDA 12.8 é obrigatória para GPU; encontrado {torch.version.cuda}")
    requested = config["runtime"]["device"]
    if requested == "0" and not torch.cuda.is_available():
        raise RuntimeError("GPU CUDA foi solicitada, mas não está disponível neste runtime")
    gpu = torch.cuda.get_device_name(0) if torch.cuda.is_available() else None
    packages = {
        str(distribution.metadata.get("Name", "unknown")).lower().replace("_", "-"): distribution.version
        for distribution in importlib.metadata.distributions()
    }
    return {
        "python": platform.python_version(),
        "torch": torch.__version__,
        "torchvision": torchvision.__version__,
        "ultralytics": ultralytics.__version__,
        "cuda_runtime": torch.version.cuda,
        "gpu": gpu,
        "gpu_memory_bytes": torch.cuda.get_device_properties(0).total_memory if torch.cuda.is_available() else None,
        "requested_device": requested,
        "resolved_device": _device(config),
        "code_revision": os.environ.get("MLOPS_CODE_REVISION") or _git_revision(),
        "source_tree_sha256": _source_tree_sha256(),
        "installed_packages": dict(sorted(packages.items())),
    }


def prepare(config: dict[str, Any]) -> dict[str, Any]:
    """Validate inputs and derive the two-stage datasets when requested."""
    dataset = Path(config["dataset"])
    if config["workflow"] == "five_class":
        summary = validate_dataset(dataset)
        run_dir = Path(config["output"]) / config["run_id"]
        data_yaml = write_original_data_yaml(dataset, run_dir)
        summary["five_class_data_yaml"] = str(data_yaml)
    else:
        from .dataset import prepare_dataset

        run_dir = Path(config["output"]) / config["run_id"]
        summary = prepare_dataset(dataset, run_dir)
    _write_json(run_dir / "dataset-manifest.json", summary)
    return summary


def train(config: dict[str, Any], stage: str = "all", resume: bool = False) -> None:
    """Train one selected stage or the configured standard workflow."""
    from ultralytics import YOLO

    environment = validate_environment(config)
    run_dir = Path(config["output"]) / config["run_id"]
    _ensure_run(config, run_dir)
    _record_run_environment(run_dir, environment)
    if resume and not (run_dir / "dataset-manifest.json").is_file():
        prepare(config)
    _bind_dataset(config, run_dir)
    stages = _selected_stages(config, stage)
    for stage_name in stages:
        stage_dir = run_dir / stage_name
        weights = stage_dir / "weights" / "last.pt"
        if resume:
            store = config["runtime"].get("checkpoint_store")
            if store:
                saved_run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
                restore_checkpoint(
                    Path(store),
                    config["run_id"],
                    stage_name,
                    stage_dir,
                    expected_fingerprint=resume_fingerprint(config),
                    expected_dataset_sha256=saved_run["dataset_sha256"],
                    expected_environment=environment,
                )
            if not weights.is_file():
                raise FileNotFoundError(f"Checkpoint para retomada não encontrado: {weights}")
            _check_run(config, run_dir)
            _restore_initial_weight_metadata(run_dir, stage_dir, stage_name)
            _record_resume(run_dir, stage_name, environment)
            model = YOLO(str(weights))
        else:
            if stage_dir.exists():
                raise FileExistsError(
                    f"A execução {stage_dir} já existe. Use `resume --stage {stage_name}` "
                    "ou escolha outro run_id."
                )
            model = YOLO(config["model"])
            initial_checkpoint = Path(getattr(model, "ckpt_path", ""))
            if not initial_checkpoint.is_file():
                raise FileNotFoundError(f"Não foi possível localizar os pesos iniciais para calcular o hash: {config['model']}")
            _record_initial_weights(run_dir, stage_name, config["model"], sha256_file(initial_checkpoint))
        _write_json(run_dir / "environment.json", environment)
        stage_training = _stage_training(config, stage_name)
        data_yaml = _data_yaml(config, run_dir, stage_name)
        device = _device(config)
        callback = _checkpoint_callback(config, run_dir, stage_name, environment)
        search_recipe = config["workflow"] == "five_class" and config["recipe"] == "search"
        if not search_recipe:
            model.add_callback("on_model_save", callback)
        if search_recipe:
            store = config["runtime"].get("checkpoint_store")
            if store:
                run_metadata = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
                restore_search_attempts(
                    Path(store),
                    config["run_id"],
                    run_dir / "search-history",
                    expected_fingerprint=resume_fingerprint(config),
                    expected_dataset_sha256=run_metadata["dataset_sha256"],
                )
            attempts = {"number": 0}

            def persist_completed_search_attempt(trainer: Any) -> None:
                if not store:
                    return
                attempts["number"] += 1
                run_metadata = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
                publish_search_attempt(
                    Path(trainer.save_dir),
                    Path(store),
                    config["run_id"],
                    attempts["number"],
                    metadata={
                        "resume_fingerprint": resume_fingerprint(config),
                        "dataset_sha256": run_metadata["dataset_sha256"],
                    },
                )

            model.add_callback("on_train_end", persist_completed_search_attempt)
        arguments = {
            **stage_training,
            "data": str(data_yaml),
            "project": str(run_dir),
            "name": stage_name,
            "device": device,
            "batch": config["runtime"]["batch"],
            "workers": config["runtime"]["workers"],
            "amp": config["runtime"]["amp"],
            "cache": config["runtime"]["cache"],
            "seed": config["seed"],
            "deterministic": True,
            "save": True,
            "save_period": -1,
            "plots": True,
            "exist_ok": resume,
        }
        if config["workflow"] == "two_stage":
            arguments.update(_document_augmentations(stage_name))
        elif not search_recipe:
            arguments.update(_five_class_augmentations())
        _write_json(run_dir / f"effective-{stage_name}.json", arguments)
        started = time.time()
        import torch
        if torch.cuda.is_available():
            torch.cuda.reset_peak_memory_stats()
        try:
            if resume:
                model.train(
                    resume=True,
                    data=str(data_yaml),
                    project=str(run_dir),
                    name=stage_name,
                    device=device,
                    save=True,
                    save_period=-1,
                    exist_ok=True,
                )
            elif config["workflow"] == "five_class" and config["recipe"] == "search":
                _train_search(model, config, run_dir, data_yaml, device, callback)
            else:
                model.train(**arguments)
        except RuntimeError as exc:
            if "out of memory" in str(exc).lower() or "cuda error: out of memory" in str(exc).lower():
                raise RuntimeError(
                    f"Memória CUDA insuficiente no estágio {stage_name}. Se alguma época já foi salva, "
                    "o último checkpoint permanece disponível; retome o mesmo run_id. Se ainda não há "
                    "checkpoint, ou se for alterar batch/resolução, use um novo run_id e registre a mudança."
                ) from exc
            raise
        finally:
            _write_json(run_dir / f"duration-{stage_name}.json", {"seconds": time.time() - started})


def evaluate(config: dict[str, Any], stage: str, split: str, checkpoint: Path | None, cpu_smoke: bool) -> dict[str, Any]:
    """Evaluate an explicit checkpoint on validation or explicitly selected test data."""
    from ultralytics import YOLO

    if split not in {"val", "test"}:
        raise ValueError("split deve ser val ou test")
    run_dir = Path(config["output"]) / config["run_id"]
    _check_run(config, run_dir)
    _bind_dataset(config, run_dir)
    data_yaml = _data_yaml(config, run_dir, stage)
    checkpoint_path = checkpoint or (run_dir / stage / "weights" / "best.pt")
    if not checkpoint_path.is_file():
        raise FileNotFoundError(f"Checkpoint não encontrado: {checkpoint_path}")
    environment = validate_environment(config)
    _record_run_environment(run_dir, environment)
    device = _device(config)
    model = YOLO(str(checkpoint_path))
    result = model.val(
        data=str(data_yaml),
        split=split,
        imgsz=_stage_training(config, stage)["imgsz"],
        device=device,
        project=str(run_dir),
        name=f"evaluation-{stage}-{split}",
        exist_ok=True,
        plots=True,
    )
    names = _class_names(config, stage)
    report = {
        "stage": stage,
        "split": split,
        "checkpoint": str(checkpoint_path.resolve()),
        "checkpoint_sha256": sha256_file(checkpoint_path),
        "environment": environment,
        "global": {key: float(value) for key, value in result.results_dict.items()},
        "classes": {
            name: dict(zip(("precision", "recall", "ap50", "ap50_95"), map(float, result.box.class_result(index))))
            for index, name in enumerate(names)
        },
    }
    report_path = run_dir / f"{split}-metrics-{stage}.json"
    _write_json(report_path, report)
    if cpu_smoke:
        sample = _first_image(Path(config["dataset"]) if config["workflow"] == "five_class" else Path(config["dataset"]))
        model.predict(source=str(sample), device="cpu", imgsz=_stage_training(config, stage)["imgsz"], verbose=False)
    return report


def _train_search(model: Any, config: dict[str, Any], run_dir: Path, data_yaml: Path, device: Any, callback: Any) -> None:
    settings = config["training"]
    search_name = f"search-{time.time_ns()}"
    search_arguments = {
        "data": str(data_yaml),
        "project": str(run_dir),
        "name": search_name,
        "iterations": settings["iterations"],
        "epochs": settings["search_epochs"],
        "space": settings["search_space"],
        "use_ray": False,
        "device": device,
        "batch": config["runtime"]["batch"],
        "workers": config["runtime"]["workers"],
        "seed": config["seed"],
        "deterministic": True,
        **_five_class_augmentations(),
    }
    _write_json(run_dir / f"{search_name}-configuration.json", search_arguments)
    model.tune(
        **search_arguments,
        resume=False,
        exist_ok=False,
    )
    parameters = yaml.safe_load((run_dir / search_name / "best_hyperparameters.yaml").read_text(encoding="utf-8"))
    _write_json(run_dir / f"{search_name}-summary.json", {"best_hyperparameters": parameters})
    final_model = type(model)(config["model"])
    final_model.add_callback("on_model_save", callback)
    final_arguments = {
        **{key: parameters[key] for key in settings["search_space"]},
        "data": str(data_yaml),
        "project": str(run_dir),
        "name": "five_class",
        "epochs": settings["epochs"],
        "imgsz": settings["imgsz"],
        "patience": settings["patience"],
        "optimizer": settings["optimizer"],
        "device": device,
        "batch": config["runtime"]["batch"],
        "workers": config["runtime"]["workers"],
        "amp": config["runtime"]["amp"],
        "cache": config["runtime"]["cache"],
        "seed": config["seed"],
        "deterministic": True,
        "save": True,
        "save_period": -1,
        "plots": True,
        **_five_class_augmentations(),
    }
    _write_json(run_dir / "effective-five_class.json", final_arguments)
    final_model.train(**final_arguments)


def _ensure_run(config: dict[str, Any], run_dir: Path) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    configuration_path = run_dir / "configuration.json"
    run_path = run_dir / "run.json"
    if configuration_path.exists() or run_path.exists():
        _check_run(config, run_dir)
        return
    _write_json(configuration_path, config)
    _write_json(run_path, {"run_id": config["run_id"], "resume_fingerprint": resume_fingerprint(config)})


def _record_run_environment(run_dir: Path, environment: dict[str, Any]) -> None:
    path = run_dir / "run.json"
    run = json.loads(path.read_text(encoding="utf-8"))
    saved = run.get("training_environment")
    if saved:
        for key in ("torch", "torchvision", "ultralytics", "code_revision", "source_tree_sha256"):
            if saved.get(key) != environment.get(key):
                raise ValueError(f"Ambiente incompatível com esta execução: {key}; inicie um novo run_id")
    run["training_environment"] = environment
    run.setdefault("environment_history", []).append(
        {"observed_at_utc": datetime.now(timezone.utc).isoformat(), "environment": environment}
    )
    _write_json(path, run)


def _record_resume(run_dir: Path, stage: str, environment: dict[str, Any]) -> None:
    path = run_dir / "run.json"
    run = json.loads(path.read_text(encoding="utf-8"))
    history = run.setdefault("resume_history", [])
    history.append({"stage": stage, "at_utc": datetime.now(timezone.utc).isoformat(), "environment": environment})
    _write_json(path, run)


def _record_initial_weights(run_dir: Path, stage: str, model_name: str, digest: str) -> None:
    value = {"model": model_name, "sha256": digest}
    _write_json(run_dir / f"initial-weights-{stage}.json", value)
    path = run_dir / "run.json"
    run = json.loads(path.read_text(encoding="utf-8"))
    run.setdefault("initial_weights", {})[stage] = value
    _write_json(path, run)


def _bind_dataset(config: dict[str, Any], run_dir: Path) -> None:
    current = validate_dataset(Path(config["dataset"]))
    manifest_path = run_dir / "dataset-manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Execute `prepare` antes do treino: {manifest_path}")
    prepared = json.loads(manifest_path.read_text(encoding="utf-8"))
    if prepared.get("dataset_sha256") != current["dataset_sha256"]:
        raise ValueError("Dataset alterado desde a preparação; use um novo run_id para evitar mistura de versões")
    if config["workflow"] == "two_stage":
        stage_manifest_path = run_dir / "prepared" / "manifest.json"
        if not stage_manifest_path.is_file():
            raise FileNotFoundError(f"Preparação de dois estágios ausente: {stage_manifest_path}")
        stage_manifest = json.loads(stage_manifest_path.read_text(encoding="utf-8"))
        if stage_manifest.get("prepared_sha256") != prepared.get("prepared_sha256"):
            raise ValueError("Dados derivados foram alterados; prepare uma nova execução")
    run_path = run_dir / "run.json"
    saved = json.loads(run_path.read_text(encoding="utf-8"))
    prior_hash = saved.get("dataset_sha256")
    if prior_hash is not None and prior_hash != current["dataset_sha256"]:
        raise ValueError("Dataset incompatível com a execução e seus checkpoints")
    if prior_hash is None:
        saved["dataset_sha256"] = current["dataset_sha256"]
        _write_json(run_path, saved)


def _restore_initial_weight_metadata(run_dir: Path, stage_dir: Path, stage: str) -> None:
    target = run_dir / f"initial-weights-{stage}.json"
    if target.is_file():
        return
    candidates = (stage_dir / "initial-weights.json", stage_dir / "source" / f"initial-weights-{stage}.json")
    for source in candidates:
        if source.is_file():
            target.write_bytes(source.read_bytes())
            path = run_dir / "run.json"
            run = json.loads(path.read_text(encoding="utf-8"))
            initial = json.loads(source.read_text(encoding="utf-8"))
            run.setdefault("initial_weights", {})[stage] = initial
            imported_run = stage_dir / "source" / "run.json"
            if imported_run.is_file():
                source_run = json.loads(imported_run.read_text(encoding="utf-8"))
                if source_run.get("resume_history"):
                    run["resume_history"] = source_run["resume_history"]
                if source_run.get("environment_history"):
                    run["environment_history"] = source_run["environment_history"] + run.get("environment_history", [])
            _write_json(path, run)
            return


def _check_run(config: dict[str, Any], run_dir: Path) -> None:
    path = run_dir / "run.json"
    if not path.is_file():
        raise FileNotFoundError(f"Metadados de reprodutibilidade ausentes: {path}")
    saved = json.loads(path.read_text(encoding="utf-8"))
    if saved.get("resume_fingerprint") != resume_fingerprint(config):
        raise ValueError("Configuração incompatível com esta execução; use o checkpoint com a configuração original")


def _selected_stages(config: dict[str, Any], stage: str) -> list[str]:
    if config["workflow"] == "five_class":
        if stage not in {"all", "five_class"}:
            raise ValueError("workflow=five_class aceita apenas --stage five_class")
        return ["five_class"]
    if stage == "all":
        return ["stage1", "stage2"]
    if stage in {"stage1", "stage2"}:
        return [stage]
    raise ValueError("workflow=two_stage aceita --stage all, stage1 ou stage2")


def _data_yaml(config: dict[str, Any], run_dir: Path, stage: str) -> Path:
    if config["workflow"] == "five_class":
        path = run_dir / "five-class-data.yaml"
        if not path.is_file():
            return write_original_data_yaml(Path(config["dataset"]), run_dir)
        return path
    path = run_dir / "prepared" / stage / "data.yaml"
    if not path.is_file():
        raise FileNotFoundError(f"Execute `prepare` antes do treino: {path}")
    return path


def _stage_training(config: dict[str, Any], stage: str) -> dict[str, Any]:
    return dict(config["training"] if config["workflow"] == "five_class" else config["training"][stage])


def _class_names(config: dict[str, Any], stage: str) -> list[str]:
    if config["workflow"] == "five_class":
        return CLASS_NAMES
    return ["question"] if stage == "stage1" else ["option", "response"]


def _document_augmentations(stage: str) -> dict[str, Any]:
    return {
        "rect": True,
        "fliplr": 0.0,
        "flipud": 0.0,
        "mosaic": 0.0,
        "mixup": 0.0,
        "cutmix": 0.0,
        "copy_paste": 0.0,
        "hsv_h": 0.0 if stage == "stage2" else 0.01,
        "hsv_s": 0.15 if stage == "stage2" else 0.5,
        "hsv_v": 0.25 if stage == "stage2" else 0.4,
    }


def _five_class_augmentations() -> dict[str, Any]:
    return {
        "rect": True,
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


def _checkpoint_callback(config: dict[str, Any], run_dir: Path, stage: str, environment: dict[str, Any]):
    def persist(trainer: Any) -> None:
        stage_dir = Path(trainer.save_dir)
        progress = {
            "stage": stage,
            "epoch": int(trainer.epoch) + 1,
            "epochs": int(trainer.epochs),
            "epoch_seconds": _epoch_duration(trainer),
            "fitness": float(trainer.fitness) if trainer.fitness is not None else None,
        }
        import torch
        if torch.cuda.is_available():
            progress["gpu_memory_peak_bytes"] = torch.cuda.max_memory_allocated()
            progress["gpu_memory_allocated_bytes"] = torch.cuda.memory_allocated()
        _write_json(stage_dir / "progress.json", progress)
        store = config["runtime"].get("checkpoint_store")
        if not store:
            return
        extras = {
            "args.yaml": stage_dir / "args.yaml",
            "results.csv": Path(trainer.csv),
            "progress.json": stage_dir / "progress.json",
            "configuration.json": run_dir / "configuration.json",
            "run.json": run_dir / "run.json",
            "environment.json": run_dir / "environment.json",
            "dataset-manifest.json": run_dir / "dataset-manifest.json",
        }
        initial_weights = run_dir / f"initial-weights-{stage}.json"
        imported_initial_weights = stage_dir / "source" / f"initial-weights-{stage}.json"
        if initial_weights.is_file():
            extras["initial-weights.json"] = initial_weights
        elif imported_initial_weights.is_file():
            extras["initial-weights.json"] = imported_initial_weights
        best = getattr(trainer, "best", None)
        if best:
            extras["best.pt"] = Path(best)
        publish_checkpoint(
            Path(trainer.last),
            Path(store),
            config["run_id"],
            stage,
            progress["epoch"],
            extra_files=extras,
            metadata={
                "resume_fingerprint": resume_fingerprint(config),
                "dataset_sha256": json.loads((run_dir / "run.json").read_text(encoding="utf-8"))["dataset_sha256"],
                "environment": environment,
            },
        )

    return persist


def _epoch_duration(trainer: Any) -> float:
    """Measure the current epoch at on_model_save, before Ultralytics updates epoch_time."""
    started = getattr(trainer, "epoch_time_start", None)
    if isinstance(started, (int, float)):
        return max(0.0, time.time() - started)
    previous_duration = getattr(trainer, "epoch_time", None)
    return float(previous_duration) if previous_duration is not None else 0.0


def _device(config: dict[str, Any]) -> int | str:
    requested = config["runtime"]["device"]
    if requested == "cpu":
        return "cpu"
    if requested == "0":
        return 0
    import torch

    return 0 if torch.cuda.is_available() else "cpu"


def _first_image(root: Path) -> Path:
    for split in ("valid", "train"):
        images = sorted(path for path in (root / split / "images").iterdir() if path.is_file())
        if images:
            return images[0]
    raise FileNotFoundError(f"Nenhuma imagem para inferência em {root}")


def _write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True), encoding="utf-8")
    temporary.replace(path)


def _git_revision() -> str:
    root = Path(__file__).resolve().parents[3]
    try:
        return subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def _source_tree_sha256() -> str:
    package_root = Path(__file__).resolve().parents[1]
    digest = hashlib.sha256()
    for path in sorted(package_root.rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts or path.suffix == ".pyc":
            continue
        if path.suffix not in {".py", ".yaml", ".toml", ".txt"}:
            continue
        digest.update(path.relative_to(package_root).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\n")
    return digest.hexdigest()

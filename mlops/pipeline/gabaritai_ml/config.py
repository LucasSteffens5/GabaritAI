"""Load and validate experiment configuration."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import yaml

MODELS = {"yolo11m.pt", "yolo26m.pt"}
WORKFLOWS = {"two_stage", "five_class"}
RECIPES = {"optimized", "baseline", "search"}
STAGES = {"stage1", "stage2", "five_class"}


def load_config(path: Path) -> dict[str, Any]:
    """Read a YAML configuration and normalize paths relative to that file."""
    config_path = path.resolve()
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise ValueError("A configuração deve ser um objeto YAML")

    required = {"run_id", "model", "workflow", "recipe", "dataset", "output", "seed", "runtime"}
    missing = sorted(required - config.keys())
    if missing:
        raise ValueError(f"Campos obrigatórios ausentes: {', '.join(missing)}")
    if config["model"] not in MODELS:
        raise ValueError(f"model inválido: escolha {', '.join(sorted(MODELS))}")
    if config["workflow"] not in WORKFLOWS:
        raise ValueError(f"workflow inválido: escolha {', '.join(sorted(WORKFLOWS))}")
    if config["recipe"] not in RECIPES:
        raise ValueError(f"recipe inválida: escolha {', '.join(sorted(RECIPES))}")
    if config["workflow"] == "two_stage" and config["recipe"] == "search":
        raise ValueError("recipe=search só pode ser usado com workflow=five_class")
    if config["workflow"] == "five_class" and config["recipe"] == "baseline":
        raise ValueError("workflow=five_class aceita recipe=optimized ou search")
    if not isinstance(config["seed"], int):
        raise ValueError("seed deve ser inteiro")
    if not isinstance(config["runtime"], dict):
        raise ValueError("runtime deve ser um objeto YAML")

    config["run_id"] = _validate_run_id(config["run_id"])
    for field in ("dataset", "output"):
        value = Path(config[field]).expanduser()
        config[field] = str((config_path.parent / value).resolve() if not value.is_absolute() else value.resolve())

    runtime = config["runtime"]
    runtime.setdefault("device", "auto")
    runtime.setdefault("batch", 2)
    runtime.setdefault("workers", 2)
    runtime.setdefault("amp", True)
    runtime.setdefault("cache", False)
    runtime.setdefault("checkpoint_store", None)
    if runtime["device"] not in {"auto", "cpu", "0"}:
        raise ValueError("runtime.device aceita auto, cpu ou 0")
    if not isinstance(runtime["batch"], int) or runtime["batch"] < 1:
        raise ValueError("runtime.batch deve ser um inteiro positivo")
    if not isinstance(runtime["workers"], int) or runtime["workers"] < 0:
        raise ValueError("runtime.workers deve ser um inteiro não negativo")
    if runtime["checkpoint_store"] is not None:
        value = Path(runtime["checkpoint_store"]).expanduser()
        runtime["checkpoint_store"] = str(
            (config_path.parent / value).resolve() if not value.is_absolute() else value.resolve()
        )

    defaults = _training_defaults(config["workflow"], config["recipe"])
    training = config.setdefault("training", {})
    if not isinstance(training, dict):
        raise ValueError("training deve ser um objeto YAML")
    for key, value in defaults.items():
        if isinstance(value, dict):
            stage = training.setdefault(key, {})
            if not isinstance(stage, dict):
                raise ValueError(f"training.{key} deve ser um objeto YAML")
            for option, default in value.items():
                stage.setdefault(option, default)
        else:
            training.setdefault(key, value)
    _validate_training(training, config["workflow"], config["recipe"])
    return config


def resume_fingerprint(config: dict[str, Any]) -> str:
    """Hash the experiment while allowing only filesystem and device remapping."""
    comparable = json.loads(json.dumps(config, sort_keys=True))
    for key in ("dataset", "output"):
        comparable.pop(key, None)
    runtime = comparable.get("runtime", {})
    runtime.pop("device", None)
    runtime.pop("checkpoint_store", None)
    payload = json.dumps(comparable, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(payload).hexdigest()


def _validate_run_id(value: Any) -> str:
    if not isinstance(value, str) or not value or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for c in value):
        raise ValueError("run_id deve conter apenas letras, números, hífen e sublinhado")
    return value


def _training_defaults(workflow: str, recipe: str) -> dict[str, Any]:
    if workflow == "five_class":
        values = {
            "epochs": 150,
            "imgsz": 1024,
            "patience": 25,
            "optimizer": "AdamW",
            "lr0": 0.001,
            "weight_decay": 0.0005,
        }
        if recipe == "search":
            values.update({
                "iterations": 10,
                "search_epochs": 50,
                "search_space": {"lr0": [0.00001, 0.01], "lrf": [0.01, 0.1], "weight_decay": [0.00001, 0.001]},
            })
        return values
    return {
        "stage1": {"epochs": 150, "imgsz": 1024, "patience": 30, "optimizer": "AdamW", "lr0": 0.001, "degrees": 3.0, "perspective": 0.0001},
        "stage2": {"epochs": 200, "imgsz": 1280, "patience": 40, "optimizer": "AdamW", "lr0": 0.001, "lrf": 0.05, "weight_decay": 0.0005, "degrees": 5.0, "translate": 0.05, "scale": 0.15, "shear": 1.0, "perspective": 0.0002, "cls": 2.0},
    }


def _validate_training(training: dict[str, Any], workflow: str, recipe: str) -> None:
    targets = [training] if workflow == "five_class" else [training.get("stage1"), training.get("stage2")]
    for target in targets:
        if not isinstance(target, dict):
            raise ValueError("Cada estágio deve ter uma configuração de treino")
        for key in ("epochs", "imgsz", "patience"):
            if key in target and (not isinstance(target[key], int) or target[key] < 1):
                raise ValueError(f"training.{key} deve ser um inteiro positivo")
        if "save_period" in target and (not isinstance(target["save_period"], int) or target["save_period"] < -1):
            raise ValueError("training.save_period deve ser -1 ou um inteiro positivo")
    if workflow == "five_class" and recipe == "search":
        if not isinstance(training.get("iterations"), int) or training["iterations"] < 1:
            raise ValueError("training.iterations deve ser positivo para recipe=search")
        if not isinstance(training.get("search_epochs"), int) or training["search_epochs"] < 1:
            raise ValueError("training.search_epochs deve ser positivo para recipe=search")
        if not isinstance(training.get("search_space"), dict) or not training["search_space"]:
            raise ValueError("training.search_space deve definir pelo menos um hiperparâmetro")
    for target in targets:
        for required in ("epochs", "imgsz", "patience"):
            if required not in target:
                raise ValueError(f"training.{required} é obrigatório")

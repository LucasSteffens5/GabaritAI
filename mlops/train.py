#!/usr/bin/env python3
"""Local RF-DETR fine-tuning, search, COCO audit, evaluation, and plots."""

from __future__ import annotations

import argparse
import csv
import gc
import hashlib
import itertools
import json
import math
import os
import shutil
import sys
import time
import traceback
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CLASSES = ["option_marked", "option_unmarked", "question_block", "question_number"]
DEFAULT_DATASET = Path(os.environ.get("DATASET_DIR", "/datasets/base-v4-roboflow"))
RUNS_ROOT = Path(os.environ.get("RUNS_DIR", "/workspace/runs"))
MAX_TRAIN_EPOCHS = 100
EARLY_STOP_PATIENCE = 15
EARLY_STOP_DELTA = 0.0005
MAX_QUERIES = 300
TOTAL_BUDGET_SECONDS = 2 * 60 * 60
SEARCH_BUDGET_SECONDS = 45 * 60
FINALIZE_RESERVE_SECONDS = 10 * 60
SEED = 42


@dataclass
class Trial:
    name: str
    resolution: int
    lr: float
    weight_decay: float = 1e-4
    encoder_lr: float = 1.5e-4
    model_size: str = "small"


TRIALS = [
    Trial("baseline_704", 704, 1e-4),
    Trial("resolution_800", 800, 1e-4),
    Trial("lower_lr", 704, 5e-5),
    Trial("resolution_640", 640, 1e-4),
    Trial("weight_decay_5e4", 704, 1e-4, weight_decay=5e-4),
]

CUSTOM_AUGMENTATIONS = {
    # Valores e probabilidades da receita recebida; transformações independentes.
    "RandomBrightnessContrast": {"brightness_limit": 0.15, "contrast_limit": 0.0, "p": 0.13},
    "RandomGamma": {"gamma_limit": (90, 110), "p": 0.13},
    "ColorJitter": {"brightness": 0.0, "contrast": 0.0, "saturation": 0.25, "hue": 0.0, "p": 0.13},
    "GaussNoise": {"std_range": (0.05, 0.05), "mean_range": (0.0, 0.0), "p": 0.13},
}

REFERENCE_RECIPE_SETTINGS = {
    "epochs_requested": MAX_TRAIN_EPOCHS,
    "lr": 1e-4,
    "lr_encoder": 1.5e-4,
    "early_stopping": True,
    "early_stopping_patience": EARLY_STOP_PATIENCE,
    "early_stopping_min_delta": EARLY_STOP_DELTA,
    "cls_loss_coef": 1.0,
    "bbox_loss_coef": 5.0,
    "giou_loss_coef": 2.0,
    "set_cost_class": 2.0,
    "set_cost_bbox": 5.0,
    "set_cost_giou": 2.0,
    "num_queries": MAX_QUERIES,
    "augmentations": CUSTOM_AUGMENTATIONS,
    "disabled_augmentations": ["blur", "noise_extra", "crop", "mosaic", "grayscale"],
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, default=str), encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _phash(path: Path) -> int | None:
    try:
        import cv2
        import numpy as np
        from PIL import Image

        with Image.open(path) as image:
            pixels = np.asarray(image.convert("L").resize((32, 32)), dtype=np.float32)
        dct = cv2.dct(pixels)[:8, :8]
        values = dct.flatten()
        median = float(np.median(values[1:]))
        return sum((1 << index) for index, value in enumerate(values) if value > median)
    except Exception:
        return None


def _hamming(left: int, right: int) -> int:
    return (left ^ right).bit_count()


def audit_dataset(dataset: Path) -> dict[str, Any]:
    import numpy as np
    from PIL import Image

    report: dict[str, Any] = {
        "dataset_dir": str(dataset), "created_at": utc_now(), "classes": CLASSES,
        "splits": {}, "errors": [], "warnings": [], "exact_duplicates_across_splits": [],
        "near_duplicates_across_splits": [],
    }
    hashes: dict[str, list[tuple[str, str, Path]]] = defaultdict(list)
    phashes: list[tuple[str, str, Path, int]] = []
    dimensions_by_path: dict[Path, tuple[int, int]] = {}
    for split in ("train", "valid", "test"):
        annotation_path = dataset / split / "_annotations.coco.json"
        if not annotation_path.is_file():
            report["errors"].append(f"Arquivo ausente: {annotation_path}")
            continue
        try:
            coco = read_json(annotation_path)
        except Exception as exc:
            report["errors"].append(f"JSON inválido em {annotation_path}: {exc}")
            continue
        images = coco.get("images", [])
        annotations = coco.get("annotations", [])
        categories = coco.get("categories", [])
        cat_names = {int(category["id"]): category.get("name", "") for category in categories}
        found_names = {name for name in cat_names.values() if name in CLASSES}
        missing_classes = sorted(set(CLASSES) - found_names)
        if missing_classes:
            report["errors"].append(f"{split}: classes ausentes no COCO: {missing_classes}")
        image_by_id: dict[int, dict[str, Any]] = {}
        class_counts: Counter[str] = Counter()
        bbox_sizes: dict[str, list[float]] = defaultdict(list)
        obj_counts: Counter[str] = Counter()
        bad_images: list[str] = []
        seen_ids: set[int] = set()
        for image in images:
            image_id = int(image.get("id", -1))
            if image_id in seen_ids:
                report["errors"].append(f"{split}: ID de imagem duplicado {image_id}")
            seen_ids.add(image_id)
            image_by_id[image_id] = image
            raw_name = str(image.get("file_name", ""))
            image_path = dataset / split / raw_name
            if not image_path.is_file():
                report["errors"].append(f"Imagem não encontrada: {split}/{raw_name}")
                bad_images.append(raw_name)
                continue
            try:
                with Image.open(image_path) as source:
                    source.verify()
                with Image.open(image_path) as source:
                    actual_size = source.size
                    pixels = np.asarray(source.convert("L").resize((32, 32)), dtype=np.float32)
                expected_size = (int(image.get("width", 0)), int(image.get("height", 0)))
                if expected_size != actual_size:
                    report["errors"].append(f"{split}/{raw_name}: dimensões COCO {expected_size} diferem do arquivo {actual_size}")
                dimensions_by_path[image_path] = actual_size
                signature = sha256_file(image_path)
                hashes[signature].append((split, raw_name, image_path))
                phash_value = _phash(image_path)
                if phash_value is not None:
                    phashes.append((split, raw_name, image_path, phash_value))
                del pixels
            except Exception as exc:
                report["errors"].append(f"Imagem inválida {split}/{raw_name}: {exc}")
                bad_images.append(raw_name)
        per_image_counts: Counter[int] = Counter()
        for annotation in annotations:
            image_id = int(annotation.get("image_id", -1))
            category_id = int(annotation.get("category_id", -1))
            class_name = cat_names.get(category_id, f"unknown:{category_id}")
            if class_name not in CLASSES:
                report["errors"].append(f"{split}: anotação usa categoria desconhecida/raiz {category_id} ({class_name})")
                continue
            if image_id not in image_by_id:
                report["errors"].append(f"{split}: anotação referencia imagem inexistente {image_id}")
                continue
            bbox = annotation.get("bbox", [])
            if len(bbox) != 4:
                report["errors"].append(f"{split}: bbox inválida na anotação {annotation.get('id')}")
                continue
            x, y, width, height = map(float, bbox)
            im = image_by_id[image_id]
            if not all(math.isfinite(v) for v in (x, y, width, height)) or width <= 0 or height <= 0:
                report["errors"].append(f"{split}: bbox vazia/inválida na anotação {annotation.get('id')}")
                continue
            iw, ih = float(im.get("width", 0)), float(im.get("height", 0))
            if x < 0 or y < 0 or x + width > iw + 1 or y + height > ih + 1:
                report["errors"].append(f"{split}: bbox fora da imagem na anotação {annotation.get('id')}")
                continue
            class_counts[class_name] += 1
            per_image_counts[image_id] += 1
            bbox_sizes[class_name].append(math.sqrt(width * height))
        missing_annotation_images = len(images) - len(per_image_counts)
        if missing_annotation_images:
            report["warnings"].append(f"{split}: {missing_annotation_images} imagens sem objetos anotados")
        for image_id, count in per_image_counts.items():
            obj_counts[str(count)] += 1
        report["splits"][split] = {
            "images": len(images), "annotations": len(annotations),
            "class_counts": {name: class_counts.get(name, 0) for name in CLASSES},
            "images_with_no_annotations": missing_annotation_images,
            "max_objects_per_image": max(per_image_counts.values(), default=0),
            "objects_per_image_histogram": dict(sorted(obj_counts.items(), key=lambda pair: int(pair[0]))),
            "bbox_sqrt_area_median_original_px": {name: float(np.median(values)) if values else None for name, values in bbox_sizes.items()},
            "phone_prefix_images": sum(Path(str(im.get("file_name", ""))).name.upper().startswith("IMG") for im in images),
            "bad_images": bad_images,
        }
    for entries in hashes.values():
        split_names = {entry[0] for entry in entries}
        if len(split_names) > 1:
            report["exact_duplicates_across_splits"].append([{"split": split, "file": name} for split, name, _ in entries])
    for left, right in itertools.combinations(phashes, 2):
        if left[0] != right[0] and _hamming(left[3], right[3]) <= 4:
            report["near_duplicates_across_splits"].append({
                "left": {"split": left[0], "file": left[1]},
                "right": {"split": right[0], "file": right[1]},
                "phash_hamming_distance": _hamming(left[3], right[3]),
            })
    if report["exact_duplicates_across_splits"]:
        report["warnings"].append("Há imagens idênticas em splits diferentes")
    if report["near_duplicates_across_splits"]:
        report["warnings"].append("Há possíveis páginas duplicadas visualmente entre splits")
    report["summary"] = {
        "total_images": sum(split.get("images", 0) for split in report["splits"].values()),
        "total_annotations": sum(split.get("annotations", 0) for split in report["splits"].values()),
        "ok": not report["errors"],
    }
    return report


def prepare_dataset(source: Path, destination: Path, report: dict[str, Any]) -> Path:
    if report["errors"]:
        raise RuntimeError("A auditoria encontrou erros estruturais. Consulte dataset_report.json antes do treino.")
    destination.mkdir(parents=True, exist_ok=True)
    remap = {name: index for index, name in enumerate(CLASSES)}
    for split in ("train", "valid", "test"):
        original = read_json(source / split / "_annotations.coco.json")
        original_categories = {int(cat["id"]): cat.get("name", "") for cat in original.get("categories", [])}
        image_by_id = {int(image["id"]): image for image in original.get("images", [])}
        new_images = []
        for image in original.get("images", []):
            updated = dict(image)
            updated["file_name"] = str((source / split / str(image["file_name"])).resolve())
            new_images.append(updated)
        new_annotations = []
        for annotation in original.get("annotations", []):
            name = original_categories.get(int(annotation["category_id"]))
            if name not in remap:
                continue
            updated = dict(annotation)
            updated["category_id"] = remap[name]
            new_annotations.append(updated)
        cleaned = {
            "info": original.get("info", {}),
            "licenses": original.get("licenses", []),
            "images": new_images,
            "annotations": new_annotations,
            "categories": [{"id": remap[name], "name": name, "supercategory": "document"} for name in CLASSES],
        }
        split_dir = destination / split
        split_dir.mkdir(parents=True, exist_ok=True)
        write_json(split_dir / "_annotations.coco.json", cleaned)
    return destination


def environment_report() -> dict[str, Any]:
    import platform
    import torch
    try:
        from importlib.metadata import version
        rfdetr_version = version("rfdetr")
    except Exception:
        rfdetr_version = "unknown"
    gpu = torch.cuda.get_device_name(0) if torch.cuda.is_available() else None
    return {
        "created_at": utc_now(), "python": sys.version, "platform": platform.platform(),
        "torch": torch.__version__, "torch_cuda_build": torch.version.cuda,
        "cuda_available": torch.cuda.is_available(), "gpu": gpu,
        "gpu_vram_bytes": torch.cuda.get_device_properties(0).total_memory if torch.cuda.is_available() else None,
        "rfdetr": rfdetr_version, "cpu_count": os.cpu_count(),
    }


def medium_model_preflight() -> dict[str, Any]:
    import importlib
    package = importlib.import_module("rfdetr")
    config_module = importlib.import_module("rfdetr.config")
    detector_class = getattr(package, "RFDETRMedium")
    config_class = getattr(config_module, "RFDETRMediumConfig")
    config = config_class(num_classes=len(CLASSES), resolution=576, gradient_checkpointing=True)
    return {
        "detector_class": detector_class.__name__, "config_class": config_class.__name__,
        "num_classes": len(CLASSES), "resolution": getattr(config, "resolution", 576),
        "gradient_checkpointing": True,
    }


def latest_run(requested: Path | None = None) -> Path:
    if requested:
        if not requested.is_dir():
            raise FileNotFoundError(f"Pasta da execução não existe: {requested}")
        return requested
    candidates = sorted((p for p in RUNS_ROOT.iterdir() if p.is_dir()), key=lambda p: p.name)
    if not candidates:
        raise FileNotFoundError(f"Nenhuma execução encontrada em {RUNS_ROOT}")
    return candidates[-1]


def make_run_dir() -> Path:
    RUNS_ROOT.mkdir(parents=True, exist_ok=True)
    run_dir = RUNS_ROOT / datetime.now().strftime("%Y%m%d-%H%M%S")
    suffix = 1
    while run_dir.exists():
        run_dir = RUNS_ROOT / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{suffix}"
        suffix += 1
    for name in ("trials", "best", "plots", "predictions"):
        (run_dir / name).mkdir(parents=True, exist_ok=True)
    return run_dir


def latest_full_checkpoint(trial_dir: Path) -> Path | None:
    candidates = list(trial_dir.glob("checkpoint_*.ckpt")) + list(trial_dir.glob("last.ckpt"))
    if not candidates:
        return None
    def epoch_number(path: Path) -> int:
        try:
            return int(path.stem.split("_")[-1])
        except ValueError:
            return 10**9
    return max(candidates, key=epoch_number)


def metric_rows(directory: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in directory.rglob("metrics.csv"):
        try:
            with path.open("r", encoding="utf-8-sig", newline="") as file:
                rows.extend(dict(row) for row in csv.DictReader(file))
        except Exception:
            continue
    return rows


def number(value: Any) -> float | None:
    try:
        parsed = float(value)
        return parsed if math.isfinite(parsed) else None
    except (TypeError, ValueError):
        return None


def row_value(row: dict[str, Any], *keys: str) -> float | None:
    for key in keys:
        value = number(row.get(key))
        if value is not None:
            return value
    return None


def best_validation_row(directory: Path) -> dict[str, Any] | None:
    rows = metric_rows(directory)
    candidates = [row for row in rows if row_value(row, "val/mAP_50_95", "val/mAP_50_95_gated", "val/ema_mAP_50_95") is not None]
    if not candidates:
        return None
    return max(candidates, key=lambda row: row_value(row, "val/mAP_50_95", "val/mAP_50_95_gated", "val/ema_mAP_50_95") or -1)


def trial_metrics(directory: Path) -> dict[str, Any]:
    rows = metric_rows(directory)
    best = best_validation_row(directory)
    if not best:
        return {"best_map_50_95": None, "best_epoch": None, "metrics_rows": len(rows)}
    value = row_value(best, "val/mAP_50_95", "val/mAP_50_95_gated", "val/ema_mAP_50_95")
    return {
        "best_map_50_95": value,
        "best_epoch": int(number(best.get("epoch")) or 0) + 1,
        "map_50": row_value(best, "val/mAP_50", "val/ema_mAP_50"),
        "map_75": row_value(best, "val/mAP_75", "val/ema_mAP_75"),
        "ap_option_marked": row_value(best, "val/AP/option_marked", "val/ema_AP/option_marked"),
        "precision": row_value(best, "val/precision", "val/ema_precision"),
        "recall": row_value(best, "val/recall", "val/ema_recall"),
        "f1": row_value(best, "val/F1", "val/ema_F1"),
        "metrics_rows": len(rows),
    }


def save_history_csv(run_dir: Path) -> None:
    rows: list[dict[str, Any]] = []
    for trial_dir in sorted((run_dir / "trials").glob("trial_*")):
        for row in metric_rows(trial_dir):
            rows.append({"trial": trial_dir.name, **row})
    if not rows:
        return
    keys = sorted(set().union(*(row.keys() for row in rows)))
    with (run_dir / "metrics_history.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=keys)
        writer.writeheader()
        writer.writerows(rows)


def save_live_validation_plot(trial_dir: Path, model_size: str,
                              epoch_rows: list[dict[str, float | None]]) -> None:
    """Atualiza um gráfico simples para acompanhar o treino enquanto ele roda."""
    if not epoch_rows:
        return
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plot_dir = trial_dir.parent.parent / "plots"
    plot_dir.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(9, 5))
    for metric, label in (("map_50_95", "mAP@50:95"), ("ema_map_50_95", "mAP@50:95 EMA")):
        points = [(row["epoch"], row[metric]) for row in epoch_rows if row.get(metric) is not None]
        if points:
            ax.plot([item[0] for item in points], [item[1] for item in points], marker=".", label=label)
    model_label = {"small": "Small", "medium": "Medium", "nano": "Nano"}.get(model_size, model_size)
    ax.set_title(f"GabaritAI · RF-DETR {model_label} · mAP por época")
    ax.set_xlabel("Época")
    ax.set_ylabel("mAP@50:95 validação")
    ax.set_ylim(0, 1)
    ax.legend()
    fig.tight_layout()
    fig.savefig(plot_dir / "04_validation_map_live.png", dpi=170)
    plt.close(fig)


def class_model_config(trial: Trial, gradient_checkpointing: bool = True) -> Any:
    import importlib
    package = importlib.import_module("rfdetr")
    model_classes = {
        "small": ("RFDETRSmall", "RFDETRSmallConfig"),
        "medium": ("RFDETRMedium", "RFDETRMediumConfig"),
        "nano": ("RFDETRNano", "RFDETRNanoConfig"),
    }
    if trial.model_size not in model_classes:
        raise ValueError(f"Arquitetura RF-DETR não suportada: {trial.model_size}")
    class_name, config_name = model_classes[trial.model_size]
    detector_cls = getattr(package, class_name)
    try:
        detector = detector_cls(
            num_classes=len(CLASSES), resolution=trial.resolution,
            gradient_checkpointing=gradient_checkpointing, device="cuda",
        )
    except TypeError:
        detector = detector_cls(num_classes=len(CLASSES), resolution=trial.resolution)
    model_config = getattr(detector, "model_config", None) or getattr(detector, "config", None)
    if model_config is None:
        # Keep this fallback aligned with the public low-level training API.
        config_module = importlib.import_module("rfdetr.config")
        config_class = getattr(config_module, config_name)
        model_config = config_class(num_classes=len(CLASSES), resolution=trial.resolution,
                                    gradient_checkpointing=gradient_checkpointing)
    # A receita define 300 consultas máximas por imagem.
    updates = {"num_queries": MAX_QUERIES, "num_select": MAX_QUERIES}
    if hasattr(model_config, "model_copy"):
        model_config = model_config.model_copy(update=updates)
    else:
        for key, value in updates.items():
            if hasattr(model_config, key):
                setattr(model_config, key, value)
    del detector
    gc.collect()
    return model_config


def training_config(trial: Trial, dataset_dir: Path, output_dir: Path, epochs: int,
                    batch_size: int, resume: Path | None = None, smoke: bool = False) -> Any:
    import inspect
    from rfdetr.config import TrainConfig

    values: dict[str, Any] = {
        "dataset_dir": str(dataset_dir), "output_dir": str(output_dir), "epochs": epochs,
        "batch_size": batch_size, "eval_batch_size": 1,
        "grad_accum_steps": max(1, 8 // batch_size), "lr": trial.lr,
        "lr_encoder": trial.encoder_lr, "weight_decay": trial.weight_decay,
        "optimizer": "adamw", "lr_scheduler": "step", "warmup_epochs": 0,
        "early_stopping": not smoke, "early_stopping_patience": EARLY_STOP_PATIENCE,
        "early_stopping_min_delta": EARLY_STOP_DELTA, "early_stopping_use_ema": True,
        "cls_loss_coef": 1.0,
        "best_model_metric": "map", "skip_best_epochs": 1,
        "checkpoint_interval": 2, "use_ema": True, "amp_dtype": "bf16",
        "accelerator": "gpu", "devices": 1, "num_workers": 4,
        "seed": SEED, "wandb": False, "tensorboard": False,
        "log_per_class_metrics": True, "min_class_support": 0,
        "eval_max_dets": 500, "eval_interval": 1, "compute_val_loss": True,
        "augmentation_backend": "albumentations", "aug_config": CUSTOM_AUGMENTATIONS,
        "scale_jitter": False, "multi_scale": "off", "expanded_scales": False,
        "class_names": CLASSES,
        "progress_bar": "tqdm", "resume": str(resume) if resume else None,
    }
    signature = inspect.signature(TrainConfig)
    required_ui_fields = {"cls_loss_coef"}
    missing = required_ui_fields.difference(signature.parameters)
    if missing:
        raise RuntimeError(f"RF-DETR instalado não expõe os parâmetros da receita: {sorted(missing)}")
    from rfdetr.models._defaults import MODEL_DEFAULTS
    expected_model_defaults = {
        "bbox_loss_coef": 5.0, "giou_loss_coef": 2.0,
        "set_cost_class": 2.0, "set_cost_bbox": 5.0, "set_cost_giou": 2.0,
    }
    actual_model_defaults = {key: getattr(MODEL_DEFAULTS, key, None) for key in expected_model_defaults}
    if actual_model_defaults != expected_model_defaults:
        raise RuntimeError(
            "Os pesos de loss/matcher padrão do RF-DETR não coincidem com a receita configurada: "
            f"esperado={expected_model_defaults}, instalado={actual_model_defaults}"
        )
    from rfdetr.datasets.transforms import AlbumentationsWrapper
    built_augmentations = AlbumentationsWrapper.from_config(CUSTOM_AUGMENTATIONS, strict=True)
    if len(built_augmentations) != len(CUSTOM_AUGMENTATIONS):
        raise RuntimeError(
            f"RF-DETR montou {len(built_augmentations)} de {len(CUSTOM_AUGMENTATIONS)} augmentations configuradas."
        )
    accepts_kwargs = any(p.kind is inspect.Parameter.VAR_KEYWORD for p in signature.parameters.values())
    if not accepts_kwargs:
        values = {key: value for key, value in values.items() if key in signature.parameters}
    return TrainConfig(**values)


def fit_trial(trial: Trial, dataset_dir: Path, trial_dir: Path, *, stop_after: int | None,
              deadline: float | None, resume: Path | None = None, smoke: bool = False) -> dict[str, Any]:
    import torch
    from pytorch_lightning.callbacks import Callback
    from rfdetr.training import RFDETRDataModule, RFDETRModelModule, build_trainer

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA não está disponível no container. Verifique o Docker Desktop e o runtime NVIDIA.")
    trial_dir.mkdir(parents=True, exist_ok=True)
    attempts = [2, 1] if not smoke else [1]
    last_error: Exception | None = None
    for batch_size in attempts:
        class RuntimeCallback(Callback):
            def __init__(self) -> None:
                self.epoch_start = 0.0
                self.resource_rows: list[dict[str, Any]] = []
                self.validation_rows: list[dict[str, float | None]] = []

            def on_train_epoch_start(self, trainer: Any, module: Any) -> None:
                self.epoch_start = time.monotonic()
                if torch.cuda.is_available():
                    torch.cuda.reset_peak_memory_stats()

            def on_train_epoch_end(self, trainer: Any, module: Any) -> None:
                peak = torch.cuda.max_memory_allocated() / (1024 * 1024) if torch.cuda.is_available() else None
                self.resource_rows.append({
                    "epoch": int(trainer.current_epoch) + 1,
                    "seconds": round(time.monotonic() - self.epoch_start, 3),
                    "gpu_memory_peak_mib": round(peak, 1) if peak is not None else None,
                    "batch_size": batch_size,
                })
                values = getattr(trainer, "callback_metrics", {})
                def metric(*keys: str) -> float | None:
                    for key in keys:
                        value = number(values.get(key))
                        if value is not None:
                            return value
                    return None
                self.validation_rows.append({
                    "epoch": int(trainer.current_epoch) + 1,
                    "map_50_95": metric("val/mAP_50_95"),
                    "ema_map_50_95": metric("val/ema_mAP_50_95"),
                })
                write_json(trial_dir / "resources.json", self.resource_rows)
                write_json(trial_dir / "live_validation_metrics.json", self.validation_rows)
                save_live_validation_plot(trial_dir, trial.model_size, self.validation_rows)
                if stop_after and trainer.current_epoch + 1 >= stop_after:
                    trainer.should_stop = True
                if deadline and time.monotonic() >= deadline:
                    trainer.should_stop = True

        try:
            model_config = class_model_config(trial)
            config = training_config(trial, dataset_dir, trial_dir, MAX_TRAIN_EPOCHS,
                                     batch_size, resume=resume, smoke=smoke)
            write_json(trial_dir / "effective_config.json", {
                "trial": asdict(trial),
                "max_epochs": MAX_TRAIN_EPOCHS,
                "input_preprocessing": {
                    "resolution": trial.resolution,
                    "resize": "stretch",
                    "auto_orient": "aplicado pela versão v4 exportada",
                },
                "reference_recipe_settings": REFERENCE_RECIPE_SETTINGS,
                "train_config": config.model_dump(mode="json") if hasattr(config, "model_dump") else str(config),
                "model_config": model_config.model_dump(mode="json") if hasattr(model_config, "model_dump") else str(model_config),
                "rfdetr_model_defaults": asdict(__import__("rfdetr.models._defaults", fromlist=["MODEL_DEFAULTS"]).MODEL_DEFAULTS),
            })
            callback = RuntimeCallback()
            trainer_kwargs: dict[str, Any] = {
                "extra_callbacks": [callback], "num_sanity_val_steps": 0,
                "log_every_n_steps": 10,
            }
            if smoke:
                trainer_kwargs.update({"limit_train_batches": 6, "limit_val_batches": 6})
            trainer = build_trainer(config, model_config, **trainer_kwargs)
            module = RFDETRModelModule(model_config, config)
            datamodule = RFDETRDataModule(model_config, config)
            trainer.fit(module, datamodule, ckpt_path=str(resume) if resume else None)
            if callback.resource_rows:
                write_json(trial_dir / "resources.json", callback.resource_rows)
            if torch.cuda.is_available():
                torch.cuda.synchronize()
            results = trial_metrics(trial_dir)
            observed_epochs = [
                int(number(row.get("epoch"))) + 1
                for row in metric_rows(trial_dir)
                if number(row.get("epoch")) is not None
            ]
            completed_epochs = max(observed_epochs, default=min(
                MAX_TRAIN_EPOCHS, int(getattr(trainer, "current_epoch", -1)) + 1
            ))
            results.update({
                "trial": asdict(trial), "batch_size": batch_size,
                "effective_batch_size": batch_size * max(1, 8 // batch_size),
                "checkpoint_best": str(trial_dir / "checkpoint_best_total.pth"),
                "checkpoint_latest": str(latest_full_checkpoint(trial_dir) or ""),
                "stopped_by_budget": bool(deadline and time.monotonic() >= deadline),
                "completed_epochs": completed_epochs,
                "early_stopping_triggered": bool(
                    getattr(trainer, "should_stop", False)
                    and stop_after is None
                    and completed_epochs < MAX_TRAIN_EPOCHS
                ),
            })
            del trainer, module, datamodule, model_config, config
            gc.collect()
            torch.cuda.empty_cache()
            return results
        except Exception as exc:
            last_error = exc
            oom = "out of memory" in str(exc).lower() or isinstance(exc, getattr(torch.cuda, "OutOfMemoryError", RuntimeError))
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
            if oom and batch_size > 1:
                print("VRAM insuficiente com batch 2. Retomando o último checkpoint com batch 1 e acumulação 8.", flush=True)
                resume = latest_full_checkpoint(trial_dir) or resume
                continue
            raise
    if last_error:
        raise last_error
    return {}


def load_ground_truth(dataset_source: Path, split: str) -> tuple[list[dict[str, Any]], dict[int, dict[str, Any]]]:
    coco = read_json(dataset_source / split / "_annotations.coco.json")
    category_names = {int(category["id"]): category.get("name", "") for category in coco["categories"]}
    class_id = {name: index for index, name in enumerate(CLASSES)}
    targets: dict[int, dict[str, Any]] = {int(image["id"]): {"image": image, "boxes": [], "labels": []} for image in coco["images"]}
    for annotation in coco["annotations"]:
        name = category_names.get(int(annotation["category_id"]))
        if name not in class_id:
            continue
        x, y, width, height = map(float, annotation["bbox"])
        targets[int(annotation["image_id"])]["boxes"].append([x, y, x + width, y + height])
        targets[int(annotation["image_id"])]["labels"].append(class_id[name])
    return coco["images"], targets


def predict_split(checkpoint: Path, source: Path, split: str, out_dir: Path) -> tuple[list[dict[str, Any]], float]:
    import numpy as np
    from rfdetr import RFDETR

    detector = RFDETR.from_checkpoint(str(checkpoint))
    images, targets = load_ground_truth(source, split)
    records: list[dict[str, Any]] = []
    inference_times: list[float] = []
    for image in images:
        image_path = source / split / str(image["file_name"])
        started = time.perf_counter()
        detections = detector.predict(str(image_path), threshold=0.001)
        inference_times.append(time.perf_counter() - started)
        if hasattr(detections, "xyxy"):
            boxes = np.asarray(detections.xyxy, dtype=float).reshape(-1, 4)
            scores = np.asarray(detections.confidence if detections.confidence is not None else [], dtype=float).reshape(-1)
            labels = np.asarray(detections.class_id if detections.class_id is not None else [], dtype=int).reshape(-1)
        elif isinstance(detections, dict):
            boxes = np.asarray(detections.get("xyxy", detections.get("boxes", [])), dtype=float).reshape(-1, 4)
            scores = np.asarray(detections.get("confidence", detections.get("scores", [])), dtype=float).reshape(-1)
            labels = np.asarray(detections.get("class_id", detections.get("labels", [])), dtype=int).reshape(-1)
        else:
            raise TypeError(f"Tipo de saída de inferência não reconhecido: {type(detections).__name__}")
        count = min(len(boxes), len(scores), len(labels))
        record = {
            "image_id": int(image["id"]), "file_name": image["file_name"],
            "group": "phone" if Path(str(image["file_name"])).name.upper().startswith("IMG") else "scan",
            "width": int(image["width"]), "height": int(image["height"]),
            "gt_boxes": targets[int(image["id"])]["boxes"],
            "gt_labels": targets[int(image["id"])]["labels"],
            "pred_boxes": boxes[:count].tolist(), "pred_scores": scores[:count].tolist(),
            "pred_labels": labels[:count].tolist(),
        }
        records.append(record)
    out_dir.mkdir(parents=True, exist_ok=True)
    write_json(out_dir / f"{split}_predictions.json", records)
    del detector
    gc.collect()
    return records, float(np.mean(inference_times)) if inference_times else 0.0


def iou_xyxy(left: list[float], right: list[float]) -> float:
    x1, y1 = max(left[0], right[0]), max(left[1], right[1])
    x2, y2 = min(left[2], right[2]), min(left[3], right[3])
    intersection = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    area_left = max(0.0, left[2] - left[0]) * max(0.0, left[3] - left[1])
    area_right = max(0.0, right[2] - right[0]) * max(0.0, right[3] - right[1])
    union = area_left + area_right - intersection
    return intersection / union if union > 0 else 0.0


def match_for_class(records: list[dict[str, Any]], class_id: int, iou_threshold: float,
                    score_threshold: float) -> tuple[int, int, int, list[tuple[float, int, int]]]:
    total_gt = sum(label == class_id for record in records for label in record["gt_labels"])
    tp, fp = 0, 0
    ranked: list[tuple[float, int, int]] = []
    for record in records:
        gt_indices = [index for index, label in enumerate(record["gt_labels"]) if label == class_id]
        candidates = [(float(score), index) for index, (score, label) in enumerate(zip(record["pred_scores"], record["pred_labels"]))
                      if int(label) == class_id and float(score) >= score_threshold]
        candidates.sort(reverse=True)
        matched: set[int] = set()
        for score, pred_index in candidates:
            options = [(iou_xyxy(record["pred_boxes"][pred_index], record["gt_boxes"][gt_index]), gt_index)
                       for gt_index in gt_indices if gt_index not in matched]
            best_iou, best_gt = max(options, default=(0.0, -1))
            if best_iou >= iou_threshold:
                matched.add(best_gt)
                tp += 1
                ranked.append((score, 1, 0))
            else:
                fp += 1
                ranked.append((score, 0, 1))
    return tp, fp, max(0, total_gt - tp), ranked


def average_precision(records: list[dict[str, Any]], class_id: int, iou_threshold: float) -> float:
    total_gt = sum(label == class_id for record in records for label in record["gt_labels"])
    if total_gt == 0:
        return float("nan")
    _, _, _, ranked = match_for_class(records, class_id, iou_threshold, 0.001)
    ranked.sort(key=lambda row: row[0], reverse=True)
    tp = np_cumsum([row[1] for row in ranked])
    fp = np_cumsum([row[2] for row in ranked])
    recalls = [value / total_gt for value in tp]
    precisions = [t / max(t + f, 1e-12) for t, f in zip(tp, fp)]
    return sum(max((precision for precision, recall in zip(precisions, recalls) if recall >= point), default=0.0)
               for point in [i / 100 for i in range(101)]) / 101


def np_cumsum(values: list[int]) -> list[int]:
    total = 0
    output = []
    for value in values:
        total += value
        output.append(total)
    return output


def class_metrics(records: list[dict[str, Any]], score_threshold: float, iou_threshold: float = 0.5) -> dict[str, Any]:
    per_class: dict[str, Any] = {}
    total_tp = total_fp = total_fn = 0
    for class_id, name in enumerate(CLASSES):
        tp, fp, fn, _ = match_for_class(records, class_id, iou_threshold, score_threshold)
        precision = tp / max(1, tp + fp)
        recall = tp / max(1, tp + fn)
        f1 = 2 * precision * recall / max(1e-12, precision + recall)
        per_class[name] = {"tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall, "f1": f1}
        total_tp += tp
        total_fp += fp
        total_fn += fn
    p = total_tp / max(1, total_tp + total_fp)
    r = total_tp / max(1, total_tp + total_fn)
    return {"threshold": score_threshold, "iou_threshold": iou_threshold,
            "precision": p, "recall": r, "f1": 2*p*r/max(1e-12, p+r),
            "macro_f1": sum(item["f1"] for item in per_class.values()) / len(CLASSES),
            "per_class": per_class, "tp": total_tp, "fp": total_fp, "fn": total_fn}


def choose_threshold(records: list[dict[str, Any]]) -> tuple[float, list[dict[str, Any]]]:
    curve = [class_metrics(records, threshold) for threshold in [i / 100 for i in range(5, 96, 5)]]
    best = max(curve, key=lambda item: item["macro_f1"])
    return float(best["threshold"]), curve


def confusion_matrix(records: list[dict[str, Any]], threshold: float, iou_threshold: float = 0.5) -> list[list[int]]:
    size = len(CLASSES) + 1
    matrix = [[0 for _ in range(size)] for _ in range(size)]
    background = len(CLASSES)
    for record in records:
        gt_remaining = set(range(len(record["gt_labels"])))
        pred_indices = [i for i, score in enumerate(record["pred_scores"]) if score >= threshold]
        pred_indices.sort(key=lambda i: record["pred_scores"][i], reverse=True)
        matched_pred: set[int] = set()
        all_pairs = sorted(((iou_xyxy(record["pred_boxes"][p], record["gt_boxes"][g]), p, g)
                            for p in pred_indices for g in gt_remaining), reverse=True)
        for overlap, pred_index, gt_index in all_pairs:
            if overlap < iou_threshold:
                break
            if pred_index in matched_pred or gt_index not in gt_remaining:
                continue
            matched_pred.add(pred_index)
            gt_remaining.remove(gt_index)
            matrix[int(record["gt_labels"][gt_index])][int(record["pred_labels"][pred_index])] += 1
        for gt_index in gt_remaining:
            matrix[int(record["gt_labels"][gt_index])][background] += 1
        for pred_index in pred_indices:
            if pred_index not in matched_pred:
                matrix[background][int(record["pred_labels"][pred_index])] += 1
    return matrix


def evaluate_predictions(records: list[dict[str, Any]], threshold: float) -> dict[str, Any]:
    ap_by_iou: dict[str, dict[str, float]] = {}
    iou_thresholds = [0.50 + index * 0.05 for index in range(10)]
    for class_id, name in enumerate(CLASSES):
        ap_by_iou[name] = {f"{iou:.2f}": average_precision(records, class_id, iou) for iou in iou_thresholds}
    class_ap = {name: [value for value in values.values() if math.isfinite(value)] for name, values in ap_by_iou.items()}
    class_ap95 = {name: sum(values) / max(1, len(values)) for name, values in class_ap.items()}
    metrics = class_metrics(records, threshold)
    metrics["ap_50_by_class"] = {name: values.get("0.50") for name, values in ap_by_iou.items()}
    metrics["ap_50_95_by_class_custom"] = class_ap95
    ap50_values = metrics["ap_50_by_class"].values()
    metrics["map_50_custom"] = sum(
        value if isinstance(value, (int, float)) and math.isfinite(value) else 0.0
        for value in ap50_values
    ) / len(CLASSES)
    metrics["map_50_95_custom"] = sum(class_ap95.values()) / len(CLASSES)
    metrics["confusion_matrix"] = confusion_matrix(records, threshold)
    image_scores: list[dict[str, Any]] = []
    for record in records:
        local = class_metrics([record], threshold)
        gt_alt = sum(label in (0, 1) for label in record["gt_labels"])
        pred_alt = sum(label in (0, 1) and score >= threshold for label, score in zip(record["pred_labels"], record["pred_scores"]))
        image_scores.append({"file_name": record["file_name"], "group": record["group"],
                             "macro_f1": local["macro_f1"], "fp": local["fp"], "fn": local["fn"],
                             "alternative_count_error": abs(pred_alt - gt_alt)})
    metrics["all_objects_correct_image_percent"] = 100 * sum(
        item["fp"] == 0 and item["fn"] == 0 for item in image_scores
    ) / max(1, len(image_scores))
    metrics["mean_absolute_alternative_count_error"] = sum(item["alternative_count_error"] for item in image_scores) / max(1, len(image_scores))
    metrics["images"] = len(records)
    metrics["group_metrics"] = {}
    for group in ("phone", "scan"):
        subset = [record for record in records if record["group"] == group]
        if subset:
            result = class_metrics(subset, threshold)
            result["images"] = len(subset)
            result["map_50_95_custom"] = sum(average_precision(subset, index, iou)
                                              for index in range(len(CLASSES)) for iou in iou_thresholds) / (len(CLASSES)*len(iou_thresholds))
            metrics["group_metrics"][group] = result
    metrics["worst_cases"] = sorted(image_scores, key=lambda item: (item["fp"] + item["fn"], item["alternative_count_error"]), reverse=True)
    metrics["image_scores"] = image_scores
    return metrics


def official_coco_metrics(annotation_path: Path, records: list[dict[str, Any]]) -> dict[str, Any]:
    """Run pycocotools COCOeval against the already remapped four-class COCO file."""
    import contextlib
    import io
    import numpy as np
    from pycocotools.coco import COCO
    from pycocotools.cocoeval import COCOeval

    coco_gt = COCO(str(annotation_path))
    image_ids = sorted({int(record["image_id"]) for record in records})
    categories = coco_gt.dataset.get("categories", [])
    category_ids = [int(category["id"]) for category in categories]
    category_names = {int(category["id"]): str(category["name"]) for category in categories}
    results: list[dict[str, Any]] = []
    for record in records:
        image_id = int(record["image_id"])
        for box, score, label in zip(record["pred_boxes"], record["pred_scores"], record["pred_labels"]):
            if len(box) != 4 or int(label) not in category_ids:
                continue
            x1, y1, x2, y2 = map(float, box)
            width, height = max(0.0, x2 - x1), max(0.0, y2 - y1)
            if width <= 0 or height <= 0 or not math.isfinite(float(score)):
                continue
            results.append({
                "image_id": image_id, "category_id": int(label),
                "bbox": [x1, y1, width, height], "score": float(score),
            })

    with contextlib.redirect_stdout(io.StringIO()):
        if results:
            coco_dt = coco_gt.loadRes(results)
        else:
            coco_dt = COCO()
            coco_dt.dataset = {
                "images": coco_gt.dataset.get("images", []),
                "categories": categories,
                "annotations": [],
            }
            coco_dt.createIndex()
        evaluator = COCOeval(coco_gt, coco_dt, "bbox")
        evaluator.params.imgIds = image_ids
        evaluator.params.catIds = category_ids
        evaluator.params.maxDets = [1, 10, 500]
        evaluator.evaluate()
        evaluator.accumulate()
    precision = evaluator.eval["precision"]
    recall = evaluator.eval["recall"]
    iou_thresholds = evaluator.params.iouThrs
    index_50 = int(np.argmin(np.abs(iou_thresholds - 0.50)))
    index_75 = int(np.argmin(np.abs(iou_thresholds - 0.75)))

    def mean_valid(values: Any) -> float | None:
        values = np.asarray(values, dtype=float)
        valid = values[values > -1]
        return float(valid.mean()) if valid.size else None

    area_indices = {label: index for index, label in enumerate(evaluator.params.areaRngLbl)}
    all_area = area_indices["all"]
    max_det_indices = {value: index for index, value in enumerate(evaluator.params.maxDets)}
    overall = {
        "map_50_95": mean_valid(precision[:, :, :, all_area, -1]),
        "map_50": mean_valid(precision[index_50, :, :, all_area, -1]),
        "map_75": mean_valid(precision[index_75, :, :, all_area, -1]),
        "ap_small": mean_valid(precision[:, :, :, area_indices["small"], -1]),
        "ap_medium": mean_valid(precision[:, :, :, area_indices["medium"], -1]),
        "ap_large": mean_valid(precision[:, :, :, area_indices["large"], -1]),
        "ar_1": mean_valid(recall[:, :, all_area, max_det_indices[1]]),
        "ar_10": mean_valid(recall[:, :, all_area, max_det_indices[10]]),
        "ar_500": mean_valid(recall[:, :, all_area, max_det_indices[500]]),
    }
    per_class: dict[str, dict[str, float | None]] = {}
    for class_index, category_id in enumerate(category_ids):
        name = category_names.get(category_id, str(category_id))
        per_class[name] = {
            "ap_50_95": mean_valid(precision[:, :, class_index, area_indices["all"], -1]),
            "ap_50": mean_valid(precision[index_50, :, class_index, area_indices["all"], -1]),
            "ap_75": mean_valid(precision[index_75, :, class_index, area_indices["all"], -1]),
            "ap_small": mean_valid(precision[:, :, class_index, area_indices["small"], -1]),
            "ap_medium": mean_valid(precision[:, :, class_index, area_indices["medium"], -1]),
            "ap_large": mean_valid(precision[:, :, class_index, area_indices["large"], -1]),
        }
    return {
        "evaluator": "pycocotools.COCOeval",
        "max_detections_per_image": evaluator.params.maxDets[-1],
        **overall,
        "ap_50_95_by_class": {name: values["ap_50_95"] for name, values in per_class.items()},
        "ap_50_by_class": {name: values["ap_50"] for name, values in per_class.items()},
        "ap_75_by_class": {name: values["ap_75"] for name, values in per_class.items()},
        "ap_by_class_and_size": per_class,
        "images": len(image_ids), "detections": len(results),
    }


def draw_prediction_image(record: dict[str, Any], source: Path, split: str, target: Path,
                          threshold: float, error_only: bool = False) -> None:
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    from PIL import Image

    path = source / split / str(record["file_name"])
    with Image.open(path) as image:
        canvas = image.convert("RGB")
    fig, ax = plt.subplots(figsize=(12, 12))
    ax.imshow(canvas)
    for box, label in zip(record["gt_boxes"], record["gt_labels"]):
        x1, y1, x2, y2 = box
        ax.add_patch(Rectangle((x1, y1), x2-x1, y2-y1, fill=False, edgecolor="#10b981", linewidth=1.4))
        ax.text(x1, max(0, y1-3), f"GT {CLASSES[int(label)]}", color="white", fontsize=6,
                bbox={"facecolor": "#047857", "alpha": .75, "pad": 1})
    for box, label, score in zip(record["pred_boxes"], record["pred_labels"], record["pred_scores"]):
        if score < threshold:
            continue
        x1, y1, x2, y2 = box
        ax.add_patch(Rectangle((x1, y1), x2-x1, y2-y1, fill=False, edgecolor="#f97316", linewidth=1.4))
        ax.text(x1, y2, f"{CLASSES[int(label)]} {score:.2f}", color="white", fontsize=6,
                bbox={"facecolor": "#c2410c", "alpha": .75, "pad": 1})
    ax.axis("off")
    fig.tight_layout(pad=0)
    target.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(target, dpi=140, bbox_inches="tight", pad_inches=0)
    plt.close(fig)


def save_visual_samples(dataset: Path, run_dir: Path) -> None:
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    from PIL import Image
    for split in ("train", "valid", "test"):
        coco = read_json(dataset / split / "_annotations.coco.json")
        anns: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for annotation in coco["annotations"]:
            anns[int(annotation["image_id"])].append(annotation)
        for image in coco["images"][: min(4, len(coco["images"]))]:
            path = Path(image["file_name"])
            with Image.open(path) as original:
                canvas = original.convert("RGB")
            fig, ax = plt.subplots(figsize=(6, 8))
            ax.imshow(canvas)
            for annotation in anns[int(image["id"])]:
                x, y, w, h = map(float, annotation["bbox"])
                name = CLASSES[int(annotation["category_id"])]
                ax.add_patch(Rectangle((x, y), w, h, fill=False, color="#10b981", linewidth=1.2))
                ax.text(x, y, name, color="white", fontsize=6, bbox={"facecolor": "#047857", "alpha": .7, "pad": 1})
            ax.axis("off")
            fig.tight_layout(pad=0)
            filename = Path(str(image["file_name"])).name
            target = run_dir / "predictions" / "ground_truth" / split / f"{Path(filename).stem}.png"
            target.parent.mkdir(parents=True, exist_ok=True)
            fig.savefig(target, dpi=120, bbox_inches="tight", pad_inches=0)
            plt.close(fig)


def branded_title(title: str) -> str:
    return f"GabaritAI · {title}"


def generate_plots(run_dir: Path, audit: dict[str, Any], val_metrics: dict[str, Any] | None,
                   test_metrics: dict[str, Any] | None, threshold_curve: list[dict[str, Any]] | None,
                   val_records: list[dict[str, Any]] | None, test_records: list[dict[str, Any]] | None,
                   leaderboard: list[dict[str, Any]]) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    plots = run_dir / "plots"
    plots.mkdir(parents=True, exist_ok=True)

    fig, axes = plt.subplots(1, 2, figsize=(14, 5))
    for split, values in audit["splits"].items():
        axes[0].plot(CLASSES, [values["class_counts"].get(name, 0) for name in CLASSES], marker="o", label=split)
    axes[0].set_title(branded_title("Anotações por classe"))
    axes[0].tick_params(axis="x", rotation=30)
    axes[0].legend()
    for split, values in audit["splits"].items():
        hist = values.get("objects_per_image_histogram", {})
        if hist:
            axes[1].bar([f"{split}:{key}" for key in hist], list(hist.values()), alpha=.6, label=split)
    axes[1].set_title(branded_title("Imagens por quantidade de objetos"))
    axes[1].tick_params(axis="x", rotation=90, labelsize=6)
    fig.tight_layout()
    fig.savefig(plots / "01_dataset_distribution.png", dpi=170)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(9, 5))
    for split, values in audit["splits"].items():
        medians = values.get("bbox_sqrt_area_median_original_px", {})
        ax.plot(CLASSES, [medians.get(name) for name in CLASSES], marker="o", label=split)
    ax.set_title(branded_title("Mediana da raiz da área das caixas (pixels originais)"))
    ax.set_ylabel("Pixels")
    ax.tick_params(axis="x", rotation=25)
    ax.legend()
    fig.tight_layout()
    fig.savefig(plots / "02_bbox_size_distribution.png", dpi=170)
    plt.close(fig)

    history = []
    for trial_dir in sorted((run_dir / "trials").glob("trial_*")):
        for row in metric_rows(trial_dir):
            epoch = number(row.get("epoch"))
            if epoch is not None:
                history.append((trial_dir.name, int(epoch)+1, row))
    for filename, metric_keys, title, ylabel in [
        ("03_training_loss.png", ["train/loss"], "Loss de treinamento", "Loss"),
        ("04_validation_map.png", ["val/mAP_50_95", "val/mAP_50", "val/mAP_75"], "mAP de validação", "mAP"),
        ("10_learning_rate.png", ["train/lr", "train/lr_min"], "Learning rate", "LR"),
    ]:
        fig, ax = plt.subplots(figsize=(9, 5))
        for trial_name in sorted({row[0] for row in history}):
            selected = [(epoch, row) for name, epoch, row in history if name == trial_name]
            for key in metric_keys:
                points = [(epoch, number(row.get(key))) for epoch, row in selected if number(row.get(key)) is not None]
                if points:
                    clean_name = trial_name.replace("roboflow", "gabaritai").replace("Roboflow", "GabaritAI")
                    ax.plot([point[0] for point in points], [point[1] for point in points], marker=".", label=f"{clean_name} · {key}")
        ax.set_title(branded_title(title))
        ax.set_xlabel("Época")
        ax.set_ylabel(ylabel)
        ax.legend(fontsize=7)
        fig.tight_layout()
        fig.savefig(plots / filename, dpi=170)
        plt.close(fig)

    ap = (val_metrics or {}).get("coco_official", {}).get(
        "ap_50_95_by_class", (val_metrics or {}).get("ap_50_95_by_class_custom", {}))
    if ap:
        fig, ax = plt.subplots(figsize=(8, 5))
        ax.bar(list(ap), list(ap.values()), color="#3569b0")
        ax.set_ylim(0, 1)
        ax.set_title(branded_title("AP@50:95 COCO por classe — validação"))
        ax.tick_params(axis="x", rotation=25)
        fig.tight_layout()
        fig.savefig(plots / "05_map_per_class.png", dpi=170)
        plt.close(fig)

    if val_records:
        fig, ax = plt.subplots(figsize=(8, 6))
        for class_id, name in enumerate(CLASSES):
            _, _, _, ranked = match_for_class(val_records, class_id, .5, .001)
            ranked.sort(key=lambda row: row[0], reverse=True)
            tp = np_cumsum([row[1] for row in ranked])
            fp = np_cumsum([row[2] for row in ranked])
            total = sum(label == class_id for record in val_records for label in record["gt_labels"])
            recall = [value / max(1, total) for value in tp]
            precision = [t / max(1e-12, t + f) for t, f in zip(tp, fp)]
            ax.plot(recall, precision, label=name)
        ax.set_title(branded_title("Curva precisão-recall — IoU 0,50"))
        ax.set_xlabel("Recall")
        ax.set_ylabel("Precisão")
        ax.legend(fontsize=8)
        fig.tight_layout()
        fig.savefig(plots / "06_precision_recall.png", dpi=170)
        plt.close(fig)

    if threshold_curve:
        fig, ax = plt.subplots(figsize=(8, 5))
        ax.plot([row["threshold"] for row in threshold_curve], [row["macro_f1"] for row in threshold_curve], marker="o")
        ax.set_title(branded_title("F1 macro por limiar de confiança — validação"))
        ax.set_xlabel("Limiar")
        ax.set_ylabel("F1 macro")
        ax.set_ylim(0, 1)
        fig.tight_layout()
        fig.savefig(plots / "07_f1_confidence.png", dpi=170)
        plt.close(fig)

    for number_suffix, metrics, prefix in (("08", val_metrics, "val"), ("09", test_metrics, "test")):
        matrix = (metrics or {}).get("confusion_matrix")
        if not matrix:
            continue
        data = np.asarray(matrix, dtype=float)
        normalized = data / np.maximum(data.sum(axis=1, keepdims=True), 1)
        for is_normalized, values in ((False, data), (True, normalized)):
            fig, ax = plt.subplots(figsize=(7, 6))
            image = ax.imshow(values, cmap="Blues", vmin=0, vmax=1 if is_normalized else None)
            names = CLASSES + ["background"]
            ax.set_xticks(range(len(names)), names, rotation=40, ha="right")
            ax.set_yticks(range(len(names)), names)
            ax.set_xlabel("Previsto")
            ax.set_ylabel("Real")
            ax.set_title(branded_title(f"Matriz de confusão — {prefix}{' normalizada' if is_normalized else ''}"))
            for y in range(len(names)):
                for x in range(len(names)):
                    ax.text(x, y, f"{values[y, x]:.2f}" if is_normalized else str(int(values[y, x]),),
                            ha="center", va="center", fontsize=8,
                            color="white" if values[y, x] > (values.max() * .55 if values.max() else 0) else "black")
            fig.colorbar(image, ax=ax, fraction=.045)
            fig.tight_layout()
            suffix = "09" if is_normalized else number_suffix
            fig.savefig(plots / f"{suffix}_confusion_matrix{'_normalized' if is_normalized else ''}_{prefix}.png", dpi=170)
            plt.close(fig)

    resources = []
    for trial_dir in sorted((run_dir / "trials").glob("trial_*")):
        resource_path = trial_dir / "resources.json"
        if resource_path.exists():
            for row in read_json(resource_path):
                resources.append((trial_dir.name, row))
    if resources:
        fig, ax1 = plt.subplots(figsize=(9, 5))
        labels = [f"{name.replace('roboflow', 'gabaritai').replace('Roboflow', 'GabaritAI')}:{row['epoch']}" for name, row in resources]
        times = [row["seconds"] for _, row in resources]
        memories = [row.get("gpu_memory_peak_mib") or 0 for _, row in resources]
        ax1.bar(labels, times, alpha=.6, label="segundos/época")
        ax1.set_ylabel("Segundos")
        ax1.tick_params(axis="x", rotation=90, labelsize=6)
        ax2 = ax1.twinx()
        ax2.plot(labels, memories, color="#d97706", marker=".", label="VRAM MiB")
        ax2.set_ylabel("MiB")
        ax1.set_title(branded_title("Tempo por época e pico de VRAM"))
        fig.tight_layout()
        fig.savefig(plots / "11_gpu_memory.png", dpi=170)
        plt.close(fig)

    if leaderboard:
        fig, ax = plt.subplots(figsize=(9, 5))
        names = [str(item.get("name", f"trial {i+1}")).replace("roboflow", "gabaritai").replace("Roboflow", "GabaritAI") for i, item in enumerate(leaderboard)]
        values = [item.get("best_map_50_95") or 0 for item in leaderboard]
        ax.bar(names, values, color="#3569b0")
        ax.set_ylabel("mAP@50:95 validação")
        ax.set_ylim(0, 1)
        ax.set_title(branded_title("Comparação de configurações"))
        ax.tick_params(axis="x", rotation=25)
        fig.tight_layout()
        fig.savefig(plots / "12_trials_comparison.png", dpi=170)
        plt.close(fig)

    if val_metrics:
        cases = val_metrics.get("worst_cases", [])[:20]
        fig, ax = plt.subplots(figsize=(10, 6))
        labels = [Path(case["file_name"]).name[:22] for case in cases]
        ax.barh(list(reversed(labels)), [case["fp"] + case["fn"] for case in reversed(cases)], color="#d97706")
        ax.set_title(branded_title("20 imagens mais difíceis — validação"))
        ax.set_xlabel("Falsos positivos + falsos negativos")
        fig.tight_layout()
        fig.savefig(plots / "13_error_analysis.png", dpi=170)
        plt.close(fig)

    fig, ax = plt.subplots(figsize=(8, 5))
    if val_metrics:
        val_map = val_metrics.get("coco_official", {}).get("map_50_95", val_metrics.get("map_50_95_custom", 0))
        if test_metrics:
            test_map = test_metrics.get("coco_official", {}).get(
                "map_50_95", test_metrics.get("map_50_95_custom", 0))
            ax.bar(["Validação", "Teste"], [val_map or 0, test_map or 0],
                   color=["#3569b0", "#10b981"])
        else:
            ax.bar(["Validação"], [val_map or 0], color="#3569b0")
    ax.set_ylim(0, 1)
    ax.set_ylabel("mAP@50:95 COCO")
    ax.set_title(branded_title("Resumo de desempenho COCO por split"))
    fig.tight_layout()
    fig.savefig(plots / "14_training_summary.png", dpi=170)
    plt.close(fig)

    if val_metrics and val_metrics.get("coco_official"):
        size_names = ["small", "medium", "large"]
        val_sizes = [val_metrics["coco_official"].get(f"ap_{name}") or 0 for name in size_names]
        fig, ax = plt.subplots(figsize=(8, 5))
        positions = np.arange(len(size_names))
        if test_metrics:
            test_sizes = [test_metrics.get("coco_official", {}).get(f"ap_{name}") or 0 for name in size_names]
            width = .36
            ax.bar(positions - width/2, val_sizes, width, label="Validação", color="#3569b0")
            ax.bar(positions + width/2, test_sizes, width, label="Teste", color="#10b981")
            ax.legend()
        else:
            ax.bar(positions, val_sizes, .6, label="Validação", color="#3569b0")
        ax.set_xticks(positions, ["Pequenos", "Médios", "Grandes"])
        ax.set_ylim(0, 1)
        ax.set_ylabel("AP COCO")
        ax.set_title(branded_title("AP por tamanho do objeto"))
        fig.tight_layout()
        fig.savefig(plots / "15_coco_ap_by_size.png", dpi=170)
        plt.close(fig)

    write_json(plots / "metrics_source.json", {"validation": val_metrics, "test": test_metrics, "threshold_curve": threshold_curve})


def run_post_training(run_dir: Path, dataset_source: Path, checkpoint: Path,
                      leaderboard: list[dict[str, Any]], include_test: bool = True) -> dict[str, Any]:
    val_records, val_latency = predict_split(checkpoint, dataset_source, "valid", run_dir / "predictions")
    threshold, threshold_curve = choose_threshold(val_records)
    val_metrics = evaluate_predictions(val_records, threshold)
    test_records: list[dict[str, Any]] = []
    test_latency: float | None = None
    test_metrics: dict[str, Any] | None = None
    if include_test:
        test_records, test_latency = predict_split(checkpoint, dataset_source, "test", run_dir / "predictions")
        test_metrics = evaluate_predictions(test_records, threshold)
    evaluations = [("valid", val_records, val_metrics)]
    if include_test and test_metrics is not None:
        evaluations.append(("test", test_records, test_metrics))
    for split, records, metrics in evaluations:
        annotation_path = run_dir / "dataset" / split / "_annotations.coco.json"
        if not annotation_path.exists():
            raise FileNotFoundError(f"Anotações COCO preparadas não encontradas: {annotation_path}")
        metrics["coco_official"] = official_coco_metrics(annotation_path, records)
        for group, group_metrics in metrics.get("group_metrics", {}).items():
            group_records = [record for record in records if record["group"] == group]
            group_metrics["coco_official"] = official_coco_metrics(annotation_path, group_records)
    error_splits = [("valid", val_records)]
    if include_test:
        error_splits.append(("test", test_records))
    for split, records in error_splits:
        errors = sorted(evaluate_predictions(records, threshold)["worst_cases"],
                        key=lambda item: item["fp"] + item["fn"], reverse=True)[:20]
        error_names = {item["file_name"] for item in errors}
        record_map = {item["file_name"]: item for item in records}
        for index, filename in enumerate(error_names):
            record = record_map.get(filename)
            if record:
                target = run_dir / "predictions" / ("validation" if split == "valid" else "test") / f"{index+1:02d}_{Path(filename).stem}.png"
                draw_prediction_image(record, dataset_source, split, target, threshold)
    val_metrics["mean_inference_seconds_per_image"] = val_latency
    write_json(run_dir / "validation_metrics.json", val_metrics)
    if test_metrics is not None:
        test_metrics["mean_inference_seconds_per_image"] = test_latency
        write_json(run_dir / "test_metrics.json", test_metrics)
    generate_plots(run_dir, read_json(run_dir / "dataset_report.json"), val_metrics, test_metrics,
                   threshold_curve, val_records, test_records, leaderboard)
    result = {
        "confidence_threshold_selected_on_validation": threshold,
        "validation": val_metrics, "test": test_metrics,
    }
    if test_metrics is not None:
        result.update({
            "test_threshold_frozen_from_validation": threshold,
            "model_map_test_custom_estimate": test_metrics["map_50_95_custom"],
            "model_map_test_coco_official": test_metrics["coco_official"]["map_50_95"],
        })
    return result


def write_leaderboard(run_dir: Path, leaderboard: list[dict[str, Any]]) -> None:
    write_json(run_dir / "leaderboard.json", leaderboard)
    keys = sorted(set().union(*(item.keys() for item in leaderboard))) if leaderboard else ["name"]
    with (run_dir / "leaderboard.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=keys, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(leaderboard)


def refresh_selected_trial(run_dir: Path, leaderboard: list[dict[str, Any]],
                           selected_name: str, state: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    history_path = run_dir / "metrics_history.csv"
    trial_dirs = list((run_dir / "trials").glob(f"trial_*_{selected_name}"))
    selected_dir = trial_dirs[0] if trial_dirs else None
    trial_rows: list[dict[str, str]] = []
    if history_path.exists() and selected_dir:
        with history_path.open("r", encoding="utf-8", newline="") as file:
            trial_rows = [row for row in csv.DictReader(file) if row.get("trial") == selected_dir.name]

    def finite_value(row: dict[str, str], *keys: str) -> float | None:
        for key in keys:
            try:
                value = float(row.get(key, ""))
            except (TypeError, ValueError):
                continue
            if math.isfinite(value):
                return value
        return None

    epoch_rows = []
    for row in trial_rows:
        map_value = finite_value(row, "val/ema_mAP_50_95", "val/mAP_50_95")
        try:
            epoch = int(float(row.get("epoch", "")))
        except (TypeError, ValueError):
            continue
        if map_value is not None:
            epoch_rows.append((map_value, epoch, row))
    if not epoch_rows:
        raise RuntimeError(f"Histórico de validação oficial ausente para o trial selecionado: {selected_name}")
    best_map, best_epoch_index, best_row = max(epoch_rows, key=lambda item: item[0])
    last_epoch_index = max(item[1] for item in epoch_rows)
    selected = next((dict(item) for item in leaderboard if item.get("name") == selected_name), {"name": selected_name})
    selected.update({
        "best_map_50_95": best_map,
        "best_epoch": best_epoch_index + 1,
        "map_50": finite_value(best_row, "val/ema_mAP_50", "val/mAP_50"),
        "map_75": finite_value(best_row, "val/ema_mAP_75", "val/mAP_75"),
        "ap_option_marked": finite_value(best_row, "val/ema_AP/option_marked", "val/AP/option_marked"),
        "precision": finite_value(best_row, "val/precision"),
        "recall": finite_value(best_row, "val/recall"),
        "f1": finite_value(best_row, "val/F1"),
    })

    created_at = state.get("created_at")
    elapsed_before_report = float(state.get("elapsed_seconds", 0.0))
    if created_at and history_path.exists():
        try:
            run_start = datetime.fromisoformat(str(created_at)).timestamp()
            elapsed_before_report = max(elapsed_before_report, history_path.stat().st_mtime - run_start)
        except (ValueError, OSError):
            pass
    saved_training = state.get("final_training_result", {})
    completed_epochs = int(saved_training.get("completed_epochs") or (last_epoch_index + 1))
    if saved_training.get("early_stopping_triggered"):
        stop_reason = "early_stopping"
    elif completed_epochs >= MAX_TRAIN_EPOCHS:
        stop_reason = "max_epochs"
    elif state.get("workflow") != "medium_training" and elapsed_before_report >= TOTAL_BUDGET_SECONDS - FINALIZE_RESERVE_SECONDS:
        stop_reason = "time_budget"
    elif last_epoch_index - best_epoch_index >= EARLY_STOP_PATIENCE:
        stop_reason = "early_stopping"
    else:
        stop_reason = "time_budget_or_interrupted" if last_epoch_index + 1 < MAX_TRAIN_EPOCHS else "unknown"
    training = {
        "selected_trial": selected_name,
        "best_validation_epoch": best_epoch_index + 1,
        "epochs_completed": completed_epochs,
        "best_validation_map_50_95": best_map,
        "early_stopping_patience": EARLY_STOP_PATIENCE,
        "early_stopping_min_delta": EARLY_STOP_DELTA,
        "stop_reason": stop_reason,
        "search_and_training_wall_clock_seconds": elapsed_before_report,
    }
    selected["epochs_completed"] = completed_epochs
    selected["stop_reason"] = stop_reason
    return selected, training


def save_best_artifacts(run_dir: Path, best_trial_dir: Path, trial: Trial,
                        trial_result: dict[str, Any], dataset_report: dict[str, Any],
                        dataset_source: Path, include_test: bool = True) -> Path:
    checkpoint = best_trial_dir / "checkpoint_best_total.pth"
    if not checkpoint.exists():
        raise FileNotFoundError(f"RF-DETR não gerou o checkpoint de melhor validação esperado: {checkpoint}")
    best_dir = run_dir / "best"
    best_dir.mkdir(parents=True, exist_ok=True)
    model_path = best_dir / "model.pth"
    shutil.copy2(checkpoint, model_path)
    shutil.copy2(checkpoint, best_dir / "weights.pt")
    write_json(best_dir / "classes.json", {str(index): name for index, name in enumerate(CLASSES)})
    write_json(best_dir / "hyperparameters.json", {
        **asdict(trial), "batch_size": trial_result.get("batch_size"),
        "effective_batch_size": trial_result.get("effective_batch_size"),
        "epochs_max": MAX_TRAIN_EPOCHS, "early_stopping_patience": EARLY_STOP_PATIENCE,
        "early_stopping_min_delta": EARLY_STOP_DELTA, "seed": SEED,
        "augmentation": CUSTOM_AUGMENTATIONS,
        "reference_recipe_settings": REFERENCE_RECIPE_SETTINGS,
        "dataset_sha256": {
            split: sha256_file(dataset_source / split / "_annotations.coco.json")
            for split in (("train", "valid", "test") if include_test else ("train", "valid"))
        },
    })
    write_json(best_dir / "metrics.json", {"selected_trial": trial_result, "dataset_summary": dataset_report["summary"]})
    return model_path


def verify_medium_weights_for_application(run_dir: Path, dataset_source: Path) -> dict[str, Any]:
    """Carrega o artefato .pt pelo mesmo parâmetro de pesos usado pelo backend."""
    from rfdetr import RFDETRMedium

    weights_path = run_dir / "best" / "weights.pt"
    valid_coco = read_json(dataset_source / "valid" / "_annotations.coco.json")
    if not valid_coco.get("images"):
        raise RuntimeError("O split de validação não tem imagens para verificar o peso .pt.")
    image_path = dataset_source / "valid" / str(valid_coco["images"][0]["file_name"])
    model = RFDETRMedium(
        num_classes=len(CLASSES), resolution=576, dec_layers=4,
        pretrain_weights=str(weights_path), device="cpu", trust_checkpoint=True,
    )
    if hasattr(model, "model") and hasattr(model.model, "eval"):
        model.model.eval()
    prediction = model.predict(str(image_path), threshold=0.15)
    class_ids = getattr(prediction, "class_id", None)
    result = {
        "loaded_with": "RFDETRMedium(pretrain_weights=weights.pt)",
        "device": "cpu",
        "sample_image": str(image_path.name),
        "detections": len(class_ids) if class_ids is not None else 0,
        "verified": True,
    }
    write_json(run_dir / "best" / "inference_compatibility.json", result)
    del model
    gc.collect()
    return result


def run_medium_training(run_dir: Path, dataset_source: Path, prepared: Path,
                        audit: dict[str, Any], state: dict[str, Any],
                        resume_existing: bool) -> None:
    trial = Trial("gabaritai_medium_576", 576, 1e-4, weight_decay=1e-4,
                  encoder_lr=1.5e-4, model_size="medium")
    trial_dir = run_dir / "trials" / "trial_01_gabaritai_medium_576"
    state_path = run_dir / "search_state.json"
    if resume_existing:
        if state.get("workflow") != "medium_training":
            raise RuntimeError("A última execução não é um treinamento Medium retomável. Informe o --run-dir correto.")
        if state.get("phase") == "complete":
            raise RuntimeError("Esta execução já foi concluída. Use --mode train para iniciar outra execução.")
        resume_checkpoint = latest_full_checkpoint(trial_dir)
        if resume_checkpoint is None:
            raise FileNotFoundError(f"Checkpoint para retomada não encontrado em {trial_dir}")
    else:
        resume_checkpoint = None
        state = {
            "run_id": run_dir.name, "workflow": "medium_training", "phase": "training",
            "created_at": utc_now(), "elapsed_seconds": 0.0, "leaderboard": [],
            "selected_trial": trial.name, "current_trial": asdict(trial),
            "max_epochs": MAX_TRAIN_EPOCHS,
        }
    state.update({"workflow": "medium_training", "phase": "training",
                  "selected_trial": trial.name, "current_trial": asdict(trial),
                  "max_epochs": MAX_TRAIN_EPOCHS})
    write_json(state_path, state)
    write_json(run_dir / "training_recipe.json", {
        "model": "RF-DETR Medium", "resolution": [576, 576],
        "resize": "stretch", "auto_orient": "aplicado pela versão v4 exportada",
        "epochs": MAX_TRAIN_EPOCHS, "reference_recipe_settings": REFERENCE_RECIPE_SETTINGS,
        "seed": SEED, "dataset": audit["summary"],
        "note": "As probabilidades e intensidades reproduzem a receita informada. O gerador local não replica o serviço hospedado bit a bit.",
    })
    print(f"Treinamento GabaritAI RF-DETR Medium 576 × 576, até {MAX_TRAIN_EPOCHS} épocas.", flush=True)
    print("CUDA obrigatória. Validação por época, early stopping e retomada por checkpoint estão ativos.", flush=True)
    started = time.monotonic()
    result = fit_trial(trial, prepared, trial_dir, stop_after=None, deadline=None,
                       resume=resume_checkpoint)
    result["name"] = trial.name
    elapsed = float(state.get("elapsed_seconds", 0.0)) + time.monotonic() - started
    leaderboard = [result]
    write_leaderboard(run_dir, leaderboard)
    save_history_csv(run_dir)
    state.update({"phase": "finalizing", "leaderboard": leaderboard,
                  "final_training_result": result, "elapsed_seconds": elapsed})
    write_json(state_path, state)

    selected, training_summary = refresh_selected_trial(run_dir, leaderboard, trial.name, state)
    best_model = save_best_artifacts(run_dir, trial_dir, trial, selected, audit,
                                     dataset_source, include_test=True)
    compatibility = verify_medium_weights_for_application(run_dir, dataset_source)
    post_metrics = run_post_training(run_dir, dataset_source, best_model, [selected], include_test=True)
    validation_metric_comparison = {
        "rfdetr_training_callback_map_50_95": selected.get("best_map_50_95"),
        "post_reload_pycocotools_map_50_95": post_metrics["validation"]["coco_official"]["map_50_95"],
        "absolute_difference": abs(
            (selected.get("best_map_50_95") or 0.0)
            - (post_metrics["validation"]["coco_official"]["map_50_95"] or 0.0)
        ),
    }
    summary = {
        "run_id": run_dir.name, "workflow": "medium_training",
        "model": "RF-DETR Medium", "resolution": 576, "resize": "stretch",
        "selected_trial": trial.name, "selected_validation_metrics": selected,
        "training": training_summary, "final_evaluation": post_metrics,
        "inference_compatibility": compatibility,
        "validation_metric_comparison": validation_metric_comparison,
        "wall_clock_seconds": elapsed,
        "dataset": audit["summary"],
        "reference_recipe_settings": REFERENCE_RECIPE_SETTINGS,
        "limitations": [
            "A versão v4 exportada deve conter o pré-processamento Auto-Orient informado.",
            "A avaliação de teste ocorre após a seleção do melhor checkpoint por validação.",
            "A aplicação atual instancia RF-DETR Small a 704 px. O artefato Medium requer ajuste posterior do backend para uso no produto.",
        ],
    }
    write_json(run_dir / "summary.json", summary)
    write_json(run_dir / "best" / "metrics.json", {
        "selected_trial": selected, "training": training_summary,
        "final_evaluation": post_metrics, "inference_compatibility": compatibility,
        "validation_metric_comparison": validation_metric_comparison,
    })
    state.update({"phase": "complete", "leaderboard": [selected],
                  "training": training_summary, "finished_at": utc_now()})
    write_json(state_path, state)
    print(json.dumps({
        "run_dir": str(run_dir), "weights_pth": str(best_model),
        "weights_pt": str(run_dir / "best" / "weights.pt"),
        "validation_map_50_95": post_metrics["validation"]["coco_official"]["map_50_95"],
        "test_map_50_95": post_metrics["test"]["coco_official"]["map_50_95"],
        "epochs_completed": training_summary["epochs_completed"],
        "stop_reason": training_summary["stop_reason"],
    }, ensure_ascii=False, indent=2), flush=True)


def build_and_run_search(run_dir: Path, source: Path, mode: str, resume_existing: bool = False) -> None:
    import torch
    audit_path = run_dir / "dataset_report.json"
    if audit_path.exists() and resume_existing:
        audit = read_json(audit_path)
    else:
        print(f"Auditando COCO e arquivos em {source} ...", flush=True)
        audit = audit_dataset(source)
        write_json(audit_path, audit)
    write_json(run_dir / "environment.json", environment_report())
    print(f"Dataset: {audit['summary']['total_images']} imagens, {audit['summary']['total_annotations']} objetos", flush=True)
    for warning in audit["warnings"]:
        print(f"AVISO: {warning}", flush=True)
    if audit["errors"]:
        for error in audit["errors"][:50]:
            print(f"ERRO: {error}", flush=True)
        raise RuntimeError(f"Auditoria falhou com {len(audit['errors'])} erro(s); veja {audit_path}")
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA indisponível. O treinamento foi interrompido para não usar CPU por engano.")
    if mode == "check":
        print(json.dumps({"dataset": audit["summary"], "hardware": environment_report()}, indent=2, ensure_ascii=False))
        return
    prepared = prepare_dataset(source, run_dir / "dataset", audit)
    save_visual_samples(prepared, run_dir)

    state_path = run_dir / "search_state.json"
    if resume_existing and state_path.exists():
        state = read_json(state_path)
    else:
        state = {"phase": "search", "next_trial": 0, "leaderboard": [], "elapsed_seconds": 0.0,
                 "created_at": utc_now(), "run_id": run_dir.name, "smoke": mode == "smoke",
                 "workflow": "search"}
    if mode == "train" or (resume_existing and state.get("workflow") == "medium_training"):
        run_medium_training(run_dir, source, prepared, audit, state, resume_existing)
        return
    if mode == "validate" or (resume_existing and state.get("workflow") == "validation"):
        trial = Trial("gabaritai_validation_small_704", 704, 1e-4, weight_decay=1e-4, encoder_lr=1.5e-4)
        trial_dir = run_dir / "trials" / "trial_01_gabaritai_validation_small_704"
        resume_checkpoint = latest_full_checkpoint(trial_dir) if resume_existing else None
        validation_start = time.monotonic()
        prior_elapsed = float(state.get("elapsed_seconds", 0.0))
        state.update({"workflow": "validation", "phase": "validation", "current_trial": asdict(trial),
                      "created_at": state.get("created_at", utc_now()), "max_epochs": MAX_TRAIN_EPOCHS})
        write_json(state_path, state)
        print(f"Validação GabaritAI: Small, 704 px, {MAX_TRAIN_EPOCHS} épocas no máximo; somente split valid.", flush=True)
        result = fit_trial(trial, prepared, trial_dir, stop_after=None, deadline=None, resume=resume_checkpoint)
        elapsed = prior_elapsed + time.monotonic() - validation_start
        result["name"] = trial.name
        leaderboard = [item for item in state.get("leaderboard", []) if item.get("name") != trial.name] + [result]
        write_leaderboard(run_dir, leaderboard)
        save_history_csv(run_dir)
        state.update({"phase": "finalizing", "leaderboard": leaderboard,
                      "selected_trial": trial.name, "final_training_result": result,
                      "elapsed_seconds": elapsed})
        write_json(state_path, state)
        selected, training_summary = refresh_selected_trial(run_dir, leaderboard, trial.name, state)
        leaderboard = [selected]
        write_leaderboard(run_dir, leaderboard)
        best_model = save_best_artifacts(run_dir, trial_dir, trial, selected, audit,
                                         source, include_test=False)
        print("Pesos salvos. Calculando métricas e gráficos apenas na validação.", flush=True)
        post_metrics = run_post_training(run_dir, source, best_model, leaderboard, include_test=False)
        summary = {
            "run_id": run_dir.name, "workflow": "validation_only", "selected_trial": trial.name,
            "selected_validation_metrics": selected, "final_evaluation": post_metrics,
            "validation_metric_comparison": {
                "rfdetr_training_callback_map_50_95": selected.get("best_map_50_95"),
                "rfdetr_training_evaluator": read_json(trial_dir / "effective_config.json").get("train_config", {}).get("eval_backend"),
                "post_reload_pycocotools_map_50_95": post_metrics["validation"]["coco_official"]["map_50_95"],
                "absolute_difference": abs((selected.get("best_map_50_95") or 0.0)
                                             - post_metrics["validation"]["coco_official"]["map_50_95"]),
            },
            "training": training_summary,
            "wall_clock_seconds": elapsed,
            "dataset": audit["summary"],
            "reference_recipe_settings": REFERENCE_RECIPE_SETTINGS,
            "limitations": ["Esta rodada de validação não pontua nem gera previsões no conjunto de teste.",
                            "O prefixo IMG é um indicador aproximado de fotografia e não uma anotação confirmada da origem."],
        }
        write_json(run_dir / "summary.json", summary)
        write_json(run_dir / "best" / "metrics.json", {
            "selected_trial": selected, "training": training_summary,
            "final_evaluation": post_metrics,
            "validation_metric_comparison": summary["validation_metric_comparison"],
        })
        state.update({"phase": "complete", "leaderboard": leaderboard, "training": training_summary,
                      "finished_at": utc_now()})
        write_json(state_path, state)
        print(json.dumps({"run_dir": str(run_dir), "model": str(best_model),
                          "validation_map_50_95_coco": post_metrics["validation"]["coco_official"]["map_50_95"],
                          "test_evaluated": False,
                          "confidence_threshold": post_metrics["confidence_threshold_selected_on_validation"]},
                         ensure_ascii=False, indent=2), flush=True)
        return
    if mode == "smoke":
        trial = Trial("smoke", 640, 1e-4)
        result = fit_trial(trial, prepared, run_dir / "trials" / "trial_smoke", stop_after=1,
                           deadline=None, smoke=True)
        save_history_csv(run_dir)
        print(json.dumps({"smoke": "concluído", "metrics": result}, ensure_ascii=False, indent=2))
        return

    invocation_start = time.monotonic()
    prior_elapsed = float(state.get("elapsed_seconds", 0.0))
    search_deadline = invocation_start + max(0.0, SEARCH_BUDGET_SECONDS - prior_elapsed)
    leaderboard = list(state.get("leaderboard", []))
    best_index = state.get("best_trial_index")
    best_score = float(state.get("best_score", -1.0))
    start_index = int(state.get("next_trial", 0))
    trial_specs: list[Trial] = TRIALS.copy()
    for index in range(start_index, len(trial_specs)):
        if time.monotonic() >= search_deadline:
            break
        trial = trial_specs[index]
        trial_dir = run_dir / "trials" / f"trial_{index+1:02d}_{trial.name}"
        checkpoint = latest_full_checkpoint(trial_dir) if index == start_index and resume_existing else None
        state.update({"phase": "search", "next_trial": index, "current_trial": asdict(trial),
                      "elapsed_seconds": prior_elapsed + time.monotonic() - invocation_start,
                      "leaderboard": leaderboard, "best_trial_index": best_index, "best_score": best_score})
        write_json(state_path, state)
        print(f"[{index+1}/{len(trial_specs)}] {trial.name}: resolução={trial.resolution}, lr={trial.lr:g}, wd={trial.weight_decay:g}", flush=True)
        try:
            result = fit_trial(trial, prepared, trial_dir, stop_after=6, deadline=search_deadline, resume=checkpoint)
        except torch.cuda.OutOfMemoryError:
            print(f"Experimento {trial.name} sem memória após fallback. Seguindo para o próximo.", flush=True)
            result = {"trial": asdict(trial), "best_map_50_95": None, "error": "CUDA out of memory"}
        result["name"] = trial.name
        leaderboard = [item for item in leaderboard if item.get("name") != trial.name] + [result]
        score = result.get("best_map_50_95")
        ap_marked = result.get("ap_option_marked") or 0.0
        best_ap_marked = 0.0
        if best_index is not None:
            previous = next((item for item in leaderboard if item.get("name") == best_index), None)
            best_ap_marked = (previous or {}).get("ap_option_marked") or 0.0
        if score is not None and (score > best_score or (score == best_score and ap_marked > best_ap_marked)):
            best_score, best_index = score, trial.name
        state.update({"phase": "search", "next_trial": index+1, "elapsed_seconds": prior_elapsed + time.monotonic() - invocation_start,
                      "leaderboard": leaderboard, "best_trial_index": best_index, "best_score": best_score})
        write_json(state_path, state)
        write_leaderboard(run_dir, leaderboard)
        save_history_csv(run_dir)
        print(f"Resultado {trial.name}: mAP@50:95={score}", flush=True)
    write_leaderboard(run_dir, leaderboard)
    if not leaderboard or not any(item.get("best_map_50_95") is not None for item in leaderboard):
        raise RuntimeError("Nenhum experimento terminou com métricas de validação. Aumente o orçamento ou tente RF-DETR Nano.")
    selected = max((item for item in leaderboard if item.get("best_map_50_95") is not None),
                   key=lambda item: (item.get("best_map_50_95") or -1, item.get("ap_option_marked") or 0, -(item.get("mean_inference_seconds") or 0)))
    selected_name = selected["name"]
    selected_trial = next(trial for trial in trial_specs if trial.name == selected_name)
    selected_dir = next((run_dir / "trials").glob(f"trial_*_{selected_name}"))
    remaining_total = max(0.0, TOTAL_BUDGET_SECONDS - prior_elapsed - (time.monotonic() - invocation_start))
    final_seconds = max(0.0, remaining_total - FINALIZE_RESERVE_SECONDS)
    final_deadline = time.monotonic() + final_seconds
    if mode == "resume" and state.get("phase") == "final":
        final_checkpoint = latest_full_checkpoint(selected_dir)
    else:
        final_checkpoint = latest_full_checkpoint(selected_dir)
    print(f"Continuando {selected_name} até 40 épocas, early stopping ou o limite de tempo.", flush=True)
    state.update({"phase": "final", "selected_trial": selected_name,
                  "elapsed_seconds": prior_elapsed + time.monotonic() - invocation_start,
                  "leaderboard": leaderboard, "best_score": selected.get("best_map_50_95")})
    write_json(state_path, state)
    final_training_result: dict[str, Any] = {}
    if final_seconds > 0 and final_checkpoint is not None:
        final_training_result = fit_trial(selected_trial, prepared, selected_dir, stop_after=None,
                                          deadline=final_deadline, resume=final_checkpoint)
        state["final_training_result"] = final_training_result
        write_json(state_path, state)
    save_history_csv(run_dir)
    selected, training_summary = refresh_selected_trial(run_dir, leaderboard, selected_name, state)
    for index, item in enumerate(leaderboard):
        if item.get("name") == selected_name:
            leaderboard[index] = selected
            break
    write_leaderboard(run_dir, leaderboard)
    best_candidate = selected_dir / "checkpoint_best_total.pth"
    if not best_candidate.exists():
        raise FileNotFoundError(f"Checkpoint de validação não encontrado: {best_candidate}")
    best_model = save_best_artifacts(run_dir, selected_dir, selected_trial, selected, audit, source)
    print("Modelo salvo. Calculando métricas de validação e teste, gráficos e previsões de inspeção.", flush=True)
    post_metrics = run_post_training(run_dir, source, best_model, leaderboard)
    summary = {
        "run_id": run_dir.name, "created_at": utc_now(), "selected_trial": selected_name,
        "selected_validation_metrics": selected, "final_evaluation": post_metrics,
        "training": training_summary,
        "wall_clock_seconds": prior_elapsed + time.monotonic() - invocation_start,
        "time_budget_seconds": TOTAL_BUDGET_SECONDS, "dataset": audit["summary"],
        "limitations": ["As métricas COCO oficiais são a referência de desempenho. Métricas customizadas são usadas para análise de erros e correspondência do produto.",
                        "O prefixo IMG é um indicador aproximado de fotografia e não uma anotação confirmada da origem."],
    }
    write_json(run_dir / "summary.json", summary)
    write_json(run_dir / "best" / "metrics.json", {
        "selected_trial": selected, "training": training_summary,
        "final_evaluation": post_metrics,
    })
    state.update({"phase": "complete", "elapsed_seconds": summary["wall_clock_seconds"],
                  "selected_trial": selected_name, "training": training_summary,
                  "finished_at": utc_now()})
    write_json(state_path, state)
    print(json.dumps({"run_dir": str(run_dir), "model": str(best_model),
                      "val_map_50_95_coco": post_metrics["validation"]["coco_official"]["map_50_95"],
                      "test_map_50_95_coco": post_metrics["test"]["coco_official"]["map_50_95"],
                      "threshold": post_metrics["confidence_threshold_selected_on_validation"]}, ensure_ascii=False, indent=2), flush=True)


def evaluate_existing(run_dir: Path, source: Path) -> None:
    model_path = run_dir / "best" / "model.pth"
    if not model_path.exists():
        raise FileNotFoundError(f"Pesos do modelo não encontrados em {model_path}")
    audit = audit_dataset(source)
    write_json(run_dir / "dataset_report.json", audit)
    leaderboard = read_json(run_dir / "leaderboard.json") if (run_dir / "leaderboard.json").exists() else []
    metrics = run_post_training(run_dir, source, model_path, leaderboard)
    save_history_csv(run_dir)
    state_path = run_dir / "search_state.json"
    state = read_json(state_path) if state_path.exists() else {}
    selected_name = str(state.get("selected_trial") or "")
    if not selected_name and leaderboard:
        selected_name = str(max(leaderboard, key=lambda item: item.get("best_map_50_95") or -1).get("name", ""))
    if selected_name:
        selected, training = refresh_selected_trial(run_dir, leaderboard, selected_name, state)
        for index, item in enumerate(leaderboard):
            if item.get("name") == selected_name:
                leaderboard[index] = selected
                break
        write_leaderboard(run_dir, leaderboard)
    else:
        selected, training = {}, {}
    summary = {
        "run_id": run_dir.name,
        "selected_trial": selected_name or None,
        "selected_validation_metrics": selected,
        "training": training,
        "final_evaluation": metrics,
        "dataset": audit["summary"],
        "limitations": ["As métricas COCO oficiais são a referência de desempenho. Métricas customizadas são usadas para análise de erros e correspondência do produto.",
                        "O prefixo IMG é um indicador aproximado de fotografia e não uma anotação confirmada da origem."],
    }
    write_json(run_dir / "summary.json", summary)
    write_json(run_dir / "best" / "metrics.json", {
        "selected_trial": selected, "training": training, "final_evaluation": metrics,
    })
    if state_path.exists():
        state.update({"phase": "complete", "selected_trial": selected_name or state.get("selected_trial"),
                      "training": training, "finished_at": utc_now()})
        write_json(state_path, state)
    print(f"Avaliação concluída em {run_dir}", flush=True)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Treino local do RF-DETR para GabaritAI")
    parser.add_argument("--mode", choices=("check", "smoke", "validate", "train", "search", "resume", "evaluate"), default="train")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--run-dir", type=Path, default=None)
    parser.add_argument("--epochs", type=int, default=MAX_TRAIN_EPOCHS,
                        help="Limite de épocas. O treinamento definitivo usa 100 por padrão.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.epochs < 1:
        sys.exit("--epochs deve ser um inteiro maior que zero.")
    global MAX_TRAIN_EPOCHS
    MAX_TRAIN_EPOCHS = args.epochs
    REFERENCE_RECIPE_SETTINGS["epochs_requested"] = MAX_TRAIN_EPOCHS
    if args.mode == "check":
        audit = audit_dataset(args.dataset)
        report = {"dataset": audit["summary"], "errors": audit["errors"], "warnings": audit["warnings"],
                  "hardware": environment_report(), "medium_model": medium_model_preflight()}
        print(json.dumps(report, indent=2, ensure_ascii=False))
        if audit["errors"]:
            sys.exit(2)
        if not report["hardware"]["cuda_available"]:
            sys.exit("CUDA indisponível. O container não está vendo uma GPU NVIDIA.")
        return
    if args.mode == "evaluate":
        run_dir = latest_run(args.run_dir)
        evaluate_existing(run_dir, args.dataset)
        return
    resume_existing = args.mode == "resume"
    run_dir = latest_run(args.run_dir) if resume_existing else make_run_dir()
    print(f"Execução: {run_dir}", flush=True)
    build_and_run_search(run_dir, args.dataset, args.mode, resume_existing=resume_existing)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Interrompido. Use --mode resume para continuar a partir do último checkpoint completo.", file=sys.stderr)
        raise
    except Exception as exc:
        print(f"FALHA: {exc}", file=sys.stderr)
        traceback.print_exc()
        sys.exit(1)

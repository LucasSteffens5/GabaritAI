"""Deterministic validation and preparation of the YOLO OMR dataset."""

from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

import yaml
from PIL import Image

CLASS_NAMES = ["option", "question", "question_identifier", "question_options", "response"]
SPLITS = ("train", "valid", "test")
IMAGE_SUFFIXES = {".bmp", ".jpeg", ".jpg", ".png", ".tif", ".tiff", ".webp"}
TRANSFORM_VERSION = "question-crop-intersection-v1"


def validate_label(text: str) -> list[tuple[int, float, float, float, float]]:
    """Parse normalized YOLO boxes; an empty file represents a valid negative."""
    boxes = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        fields = line.split()
        if len(fields) != 5:
            raise ValueError(f"linha {line_number}: esperados classe e quatro coordenadas")
        try:
            cls = int(fields[0])
            x, y, width, height = map(float, fields[1:])
        except ValueError as exc:
            raise ValueError(f"linha {line_number}: classe ou coordenada não numérica") from exc
        if cls not in range(len(CLASS_NAMES)) or not all(map(math.isfinite, (x, y, width, height))):
            raise ValueError(f"linha {line_number}: classe ou coordenada inválida")
        if not (width > 0 and height > 0 and 0 <= x - width / 2 <= x + width / 2 <= 1 and 0 <= y - height / 2 <= y + height / 2 <= 1):
            raise ValueError(f"linha {line_number}: caixa fora dos limites")
        boxes.append((cls, x, y, width, height))
    return boxes


def validate_dataset(dataset: Path) -> dict[str, Any]:
    """Validate split layout, annotations, image readability and split duplicates."""
    root = dataset.resolve()
    yaml_path = root / "data.yaml"
    if not yaml_path.is_file():
        raise FileNotFoundError(yaml_path)
    source_yaml = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
    if not isinstance(source_yaml, dict) or _normalize_names(source_yaml.get("names")) != CLASS_NAMES:
        raise ValueError(f"Mapeamento de classes deve ser {CLASS_NAMES}")
    metadata = source_yaml.get("metadata") if isinstance(source_yaml.get("metadata"), dict) else {}
    provenance = {
        key: source_yaml.get(key) if source_yaml.get(key) is not None else metadata.get(key)
        for key in ("version", "source", "license", "annotation_criteria")
    }

    dataset_hash = hashlib.sha256()
    provenance_json = json.dumps(provenance, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    _hash_entry(dataset_hash, "provenance.json", hashlib.sha256(provenance_json.encode("utf-8")).hexdigest())
    split_counts: dict[str, Any] = {}
    image_hashes: dict[str, str] = {}
    for split in SPLITS:
        image_dir = root / split / "images"
        label_dir = root / split / "labels"
        if not image_dir.is_dir() or not label_dir.is_dir():
            raise ValueError(f"{split}: esperadas as pastas images/ e labels/")
        images = sorted(path for path in image_dir.iterdir() if path.is_file())
        if not images:
            raise ValueError(f"{split}: nenhuma imagem encontrada")
        if any(path.suffix.lower() not in IMAGE_SUFFIXES for path in images):
            raise ValueError(f"{split}: formato de imagem não suportado")
        labels = {path.stem: path for path in label_dir.glob("*.txt")}
        stems = [path.stem for path in images]
        if len(stems) != len(set(stems)) or set(stems) != set(labels):
            raise ValueError(f"{split}: imagens e rótulos sem correspondência um a um")

        empty_labels = 0
        for image_path in images:
            try:
                with Image.open(image_path) as image:
                    image.verify()
            except Exception as exc:
                raise ValueError(f"{image_path}: imagem inválida ou ilegível") from exc
            label_path = labels[image_path.stem]
            try:
                rows = validate_label(label_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, ValueError) as exc:
                raise ValueError(f"{label_path.relative_to(root)}: {exc}") from exc
            empty_labels += not bool(rows)
            image_digest = _sha256_file(image_path)
            previous_split = image_hashes.get(image_digest)
            if previous_split is not None and previous_split != split:
                raise ValueError(f"Duplicata entre splits: {image_path.relative_to(root)}")
            image_hashes[image_digest] = split
            _hash_entry(dataset_hash, image_path.relative_to(root).as_posix(), image_digest)
            _hash_entry(dataset_hash, label_path.relative_to(root).as_posix(), _sha256_file(label_path))
        split_counts[split] = {"images": len(images), "empty_labels": int(empty_labels)}
    contract = json.dumps({"classes": CLASS_NAMES, "splits": SPLITS}, separators=(",", ":"))
    _hash_entry(dataset_hash, "contract.json", hashlib.sha256(contract.encode()).hexdigest())
    return {
        "source": str(root),
        "dataset_sha256": dataset_hash.hexdigest(),
        "classes": CLASS_NAMES,
        "provenance": provenance,
        "splits": split_counts,
    }


def prepare_dataset(dataset: Path, run_dir: Path) -> dict[str, Any]:
    """Build stage datasets in a fresh directory and publish them as one unit."""
    source = dataset.resolve()
    destination = run_dir.resolve() / "prepared"
    if destination.exists():
        raise FileExistsError(f"{destination} já existe; use outro run_id para preparar dados novos")
    source_manifest = validate_dataset(source)
    run_dir.resolve().mkdir(parents=True, exist_ok=True)
    for stale in run_dir.resolve().glob(".prepared-*"):
        if stale.is_dir():
            shutil.rmtree(stale)
    temp_dir = Path(tempfile.mkdtemp(prefix=".prepared-", dir=run_dir.resolve()))
    try:
        stage1_counts = _prepare_stage1(source, temp_dir / "stage1")
        stage2_counts = _prepare_stage2(source, temp_dir / "stage2")
        missing_splits = [split for split, count in stage2_counts["crops_by_split"].items() if count == 0]
        if missing_splits:
            raise ValueError(f"Nenhum recorte de questão disponível nos splits: {', '.join(missing_splits)}")
        if not stage1_counts["questions_by_split"]["train"]:
            raise ValueError("Nenhuma questão anotada no split train para preparar o stage1")
        for stage_name, names in (("stage1", ["question"]), ("stage2", ["option", "response"])):
            stage_root = temp_dir / stage_name
            stage_yaml = {
                "path": str(destination / stage_name),
                "train": "train/images",
                "val": "valid/images",
                "test": "test/images",
                "names": names,
            }
            (stage_root / "data.yaml").write_text(yaml.safe_dump(stage_yaml, sort_keys=False), encoding="utf-8")
        manifest = {
            **source_manifest,
            "transform_version": TRANSFORM_VERSION,
            "prepared_sha256": _hash_tree(temp_dir),
            "stage1": stage1_counts,
            "stage2": stage2_counts,
        }
        (temp_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(temp_dir, destination)
        return manifest
    except Exception:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise


def write_original_data_yaml(dataset: Path, run_dir: Path) -> Path:
    """Write an absolute-path YAML for the original five-class detector."""
    root = dataset.resolve()
    validate_dataset(root)
    run_dir.mkdir(parents=True, exist_ok=True)
    target = run_dir / "five-class-data.yaml"
    if target.exists():
        raise FileExistsError(f"{target} já existe; use outro run_id")
    target.write_text(
        yaml.safe_dump({"path": str(root), "train": "train/images", "val": "valid/images", "test": "test/images", "names": CLASS_NAMES}, sort_keys=False),
        encoding="utf-8",
    )
    return target


def _prepare_stage1(source: Path, target: Path) -> dict[str, Any]:
    counts = {split: 0 for split in SPLITS}
    for split in SPLITS:
        _make_split_dirs(target, split)
        for image in sorted((source / split / "images").iterdir()):
            shutil.copyfile(image, target / split / "images" / image.name)
            rows = validate_label((source / split / "labels" / f"{image.stem}.txt").read_text(encoding="utf-8"))
            question_rows = [(0, x, y, width, height) for cls, x, y, width, height in rows if cls == 1]
            _write_rows(target / split / "labels" / f"{image.stem}.txt", question_rows)
            counts[split] += len(question_rows)
    return {"questions_by_split": counts}


def _prepare_stage2(source: Path, target: Path) -> dict[str, Any]:
    crops_by_split = {split: 0 for split in SPLITS}
    for split in SPLITS:
        _make_split_dirs(target, split)
        for image_path in sorted((source / split / "images").iterdir()):
            label_path = source / split / "labels" / f"{image_path.stem}.txt"
            rows = validate_label(label_path.read_text(encoding="utf-8"))
            questions = [box for box in rows if box[0] == 1]
            elements = [box for box in rows if box[0] in (0, 4)]
            with Image.open(image_path) as image:
                image = image.convert("RGB")
                width, height = image.size
                for index, (_, qx, qy, qw, qh) in enumerate(questions):
                    left = max(0, math.floor((qx - qw / 2) * width))
                    top = max(0, math.floor((qy - qh / 2) * height))
                    right = min(width, math.ceil((qx + qw / 2) * width))
                    bottom = min(height, math.ceil((qy + qh / 2) * height))
                    if right <= left or bottom <= top:
                        continue
                    crop = image.crop((left, top, right, bottom))
                    crop_name = f"{image_path.stem}_q{index}"
                    crop.save(target / split / "images" / f"{crop_name}.png", format="PNG")
                    crop_width, crop_height = crop.size
                    mapped = []
                    for cls, x, y, box_width, box_height in elements:
                        box_left = (x - box_width / 2) * width
                        box_top = (y - box_height / 2) * height
                        box_right = (x + box_width / 2) * width
                        box_bottom = (y + box_height / 2) * height
                        clipped_left = max(box_left, left)
                        clipped_top = max(box_top, top)
                        clipped_right = min(box_right, right)
                        clipped_bottom = min(box_bottom, bottom)
                        if clipped_right <= clipped_left or clipped_bottom <= clipped_top:
                            continue
                        mapped.append((
                            0 if cls == 0 else 1,
                            ((clipped_left + clipped_right) / 2 - left) / crop_width,
                            ((clipped_top + clipped_bottom) / 2 - top) / crop_height,
                            (clipped_right - clipped_left) / crop_width,
                            (clipped_bottom - clipped_top) / crop_height,
                        ))
                    _write_rows(target / split / "labels" / f"{crop_name}.txt", mapped)
                    crops_by_split[split] += 1
    return {"train_crops": crops_by_split["train"], "crops_by_split": crops_by_split}


def _make_split_dirs(root: Path, split: str) -> None:
    (root / split / "images").mkdir(parents=True)
    (root / split / "labels").mkdir(parents=True)


def _write_rows(path: Path, rows: list[tuple[int, float, float, float, float]]) -> None:
    lines = [f"{cls} {x:.6f} {y:.6f} {width:.6f} {height:.6f}" for cls, x, y, width, height in rows]
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def _normalize_names(names: Any) -> list[str] | None:
    if isinstance(names, list):
        return names
    if isinstance(names, dict):
        try:
            return [names.get(index, names.get(str(index))) for index in range(len(names))]
        except (TypeError, ValueError):
            return None
    return None


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _hash_entry(digest: Any, name: str, value: str) -> None:
    digest.update(name.encode("utf-8"))
    digest.update(b"\0")
    digest.update(value.encode("ascii"))
    digest.update(b"\n")


def _hash_tree(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(item for item in root.rglob("*") if item.is_file() and item.name not in {"manifest.json", "data.yaml"}):
        _hash_entry(digest, path.relative_to(root).as_posix(), _sha256_file(path))
    return digest.hexdigest()

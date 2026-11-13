from __future__ import annotations

import hashlib
import json
import math
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from PIL import Image, ImageDraw, ImageFont, ImageOps

CLASS_NAMES = ("option", "question", "question_options", "response")
IMAGE_SUFFIXES = {".bmp", ".jpeg", ".jpg", ".png", ".tif", ".tiff", ".webp"}
SPLITS = ("train", "val", "test")
SPLIT_FRACTIONS = {"train": 0.70, "val": 0.15, "test": 0.15}
BOX_COLORS = ("#1f77b4", "#ff7f0e", "#2ca02c", "#d62728")


class AuditError(ValueError):
    """Raised when a dataset violates the documented YOLO contract."""


@dataclass(frozen=True)
class ImageRecord:
    path: Path
    relative_path: str
    group_keys: tuple[str, ...]
    related_paths: tuple[str, ...]
    is_negative: bool
    labels: tuple[tuple[int, float, float, float, float], ...]
    sha256: str

    @property
    def class_ids(self) -> frozenset[int]:
        return frozenset(label[0] for label in self.labels)


class UnionFind:
    def __init__(self, size: int) -> None:
        self.parent = list(range(size))
        self.rank = [0] * size

    def find(self, item: int) -> int:
        if self.parent[item] != item:
            self.parent[item] = self.find(self.parent[item])
        return self.parent[item]

    def union(self, left: int, right: int) -> None:
        left_root = self.find(left)
        right_root = self.find(right)
        if left_root == right_root:
            return
        if self.rank[left_root] < self.rank[right_root]:
            left_root, right_root = right_root, left_root
        self.parent[right_root] = left_root
        if self.rank[left_root] == self.rank[right_root]:
            self.rank[left_root] += 1


def _resolve_within_root(root: Path, value: str, context: str) -> Path:
    path = (root / value).resolve()
    if not path.is_relative_to(root.resolve()):
        raise AuditError(f"{context} escapes dataset root: {value}")
    return path


def _manifest_relative_path(value: str, context: str) -> str:
    path = Path(value)
    if (
        not value
        or path.is_absolute()
        or path.as_posix() != value
        or any(part in {".", ".."} for part in path.parts)
    ):
        raise AuditError(f"{context} must be a canonical relative path: {value}")
    return path.as_posix()


def _load_yaml(data_yaml: Path) -> tuple[dict[str, Any], Path]:
    try:
        document = yaml.safe_load(data_yaml.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as error:
        raise AuditError(f"Cannot read data YAML: {error}") from error
    if not isinstance(document, dict):
        raise AuditError("data.yaml must contain a YAML mapping")

    configured_root = document.get("path", ".")
    if not isinstance(configured_root, str):
        raise AuditError("data.yaml path must be a string")
    root = (data_yaml.parent / configured_root).resolve()
    if not root.is_dir():
        raise AuditError(f"Dataset root does not exist: {root}")

    names = document.get("names")
    if isinstance(names, list):
        actual_names = names
    elif isinstance(names, dict):
        actual_names = [names.get(index, names.get(str(index))) for index in range(len(CLASS_NAMES))]
        if any(name is None for name in actual_names):
            raise AuditError("data.yaml names must use consecutive class IDs 0 through 3")
    else:
        raise AuditError("data.yaml names must be a list or a class-ID mapping")
    if tuple(actual_names) != CLASS_NAMES:
        raise AuditError(f"Expected classes in order {list(CLASS_NAMES)}, got {actual_names}")
    return document, root


def _label_path(root: Path, image_path: Path) -> Path:
    relative = image_path.relative_to(root)
    parts = list(relative.parts)
    try:
        image_directory_index = parts.index("images")
    except ValueError as error:
        raise AuditError(f"Image path must be under an images/ directory: {relative}") from error
    parts[image_directory_index] = "labels"
    return root.joinpath(*parts).with_suffix(".txt")


def _read_labels(label_path: Path, is_negative: bool, relative_image: str) -> tuple[tuple[int, float, float, float, float], ...]:
    if not label_path.is_file():
        raise AuditError(f"Missing YOLO label file for {relative_image}: {label_path}")
    lines = label_path.read_text(encoding="utf-8").splitlines()
    if not lines:
        if not is_negative:
            raise AuditError(f"Image has an empty label without a negative declaration: {relative_image}")
        return ()
    if is_negative:
        raise AuditError(f"Image declared negative contains labels: {relative_image}")

    labels = []
    for line_number, line in enumerate(lines, start=1):
        columns = line.split()
        if len(columns) != 5:
            raise AuditError(f"Invalid YOLO label at {label_path}:{line_number}")
        try:
            class_number = int(columns[0])
            coordinates = tuple(float(value) for value in columns[1:])
        except ValueError as error:
            raise AuditError(f"Invalid YOLO values at {label_path}:{line_number}") from error
        if columns[0] != str(class_number) or class_number not in range(len(CLASS_NAMES)):
            raise AuditError(f"Class ID must be an integer from 0 through 3 at {label_path}:{line_number}")
        center_x, center_y, width, height = coordinates
        if not all(math.isfinite(value) and 0 <= value <= 1 for value in coordinates):
            raise AuditError(f"YOLO coordinates must be finite and normalized at {label_path}:{line_number}")
        if width <= 0 or height <= 0:
            raise AuditError(f"YOLO box dimensions must be positive at {label_path}:{line_number}")
        if center_x - width / 2 < 0 or center_y - height / 2 < 0:
            raise AuditError(f"YOLO box extends beyond the image at {label_path}:{line_number}")
        if center_x + width / 2 > 1 or center_y + height / 2 > 1:
            raise AuditError(f"YOLO box extends beyond the image at {label_path}:{line_number}")
        labels.append((class_number, center_x, center_y, width, height))
    return tuple(labels)


def _read_manifest(manifest_path: Path, root: Path) -> tuple[dict[str, Any], list[ImageRecord]]:
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise AuditError(f"Cannot read dataset manifest: {error}") from error
    required_metadata = ("dataset_version", "source", "license", "annotation_rules")
    if not isinstance(manifest, dict) or any(not manifest.get(key) for key in required_metadata):
        raise AuditError(f"Manifest must declare {', '.join(required_metadata)}")
    entries = manifest.get("images")
    if not isinstance(entries, list) or not entries:
        raise AuditError("Manifest images must be a non-empty list")

    records: list[ImageRecord] = []
    seen_paths: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            raise AuditError("Each manifest image requires a relative path")
        relative_path = _manifest_relative_path(entry["path"], "Manifest image path")
        if relative_path in seen_paths:
            raise AuditError(f"Duplicate image path in manifest: {relative_path}")
        seen_paths.add(relative_path)
        image_path = _resolve_within_root(root, relative_path, "Image path")
        if not image_path.is_file() or image_path.suffix.lower() not in IMAGE_SUFFIXES:
            raise AuditError(f"Missing or unsupported image: {relative_path}")
        try:
            with Image.open(image_path) as image:
                width, height = image.size
                image.verify()
                if width < 1 or height < 1:
                    raise AuditError(f"Image dimensions must be positive: {relative_path}")
        except OSError as error:
            raise AuditError(f"Corrupt image {relative_path}: {error}") from error

        negative = entry.get("negative", False)
        if not isinstance(negative, bool):
            raise AuditError(f"negative must be a boolean for {relative_path}")
        label_path = _label_path(root, image_path)
        labels = _read_labels(label_path, negative, relative_path)
        group_keys = []
        for key in ("exam_id", "sheet_id", "capture_session_id"):
            value = entry.get(key)
            if not isinstance(value, str) or not value.strip():
                raise AuditError(f"{key} must be a non-empty string for {relative_path}")
            group_keys.append(f"{key}:{value}")
        related = entry.get("related_paths", [])
        if not isinstance(related, list) or any(not isinstance(path, str) for path in related):
            raise AuditError(f"related_paths must be a list of relative paths for {relative_path}")
        related_paths = tuple(
            _manifest_relative_path(path, "related_paths entry") for path in related
        )
        try:
            digest = hashlib.sha256(image_path.read_bytes()).hexdigest()
        except OSError as error:
            raise AuditError(f"Cannot hash image {relative_path}: {error}") from error
        records.append(
            ImageRecord(
                path=image_path,
                relative_path=relative_path,
                group_keys=tuple(group_keys),
                related_paths=related_paths,
                is_negative=negative,
                labels=labels,
                sha256=digest,
            )
        )
    return manifest, records


def _images_in_split(value: Any, root: Path) -> set[Path]:
    if isinstance(value, list):
        paths = set()
        for item in value:
            paths.update(_images_in_split(item, root))
        return paths
    if not isinstance(value, str) or not value:
        raise AuditError("Each provided split must be a non-empty path or list of paths")
    configured_path = Path(value)
    split_path = configured_path if configured_path.is_absolute() else root / configured_path
    if split_path.suffix.lower() == ".txt":
        if not split_path.is_file():
            raise AuditError(f"Split image list does not exist: {split_path}")
        paths = set()
        for line in split_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            image_path = Path(line)
            if image_path.is_absolute():
                paths.add(image_path.resolve())
            elif line.startswith("./"):
                paths.add((split_path.parent / image_path).resolve())
            else:
                paths.add((root / image_path).resolve())
        return paths
    if split_path.is_dir():
        return {path.resolve() for path in split_path.rglob("*") if path.suffix.lower() in IMAGE_SUFFIXES}
    if split_path.is_file() and split_path.suffix.lower() in IMAGE_SUFFIXES:
        return {split_path.resolve()}
    raise AuditError(f"Split path does not exist or is not an image list: {split_path}")


def _provided_splits(document: dict[str, Any], root: Path, data_yaml: Path) -> dict[str, set[Path]] | None:
    configured = [document.get(split) for split in SPLITS]
    if all(value is None for value in configured):
        return None
    if any(value is None for value in configured):
        raise AuditError("Provide all train, val, and test splits, or omit all three to generate them")
    return {
        split: _images_in_split(value, root)
        for split, value in zip(SPLITS, configured, strict=True)
    }


def _groups(records: list[ImageRecord]) -> list[list[int]]:
    union_find = UnionFind(len(records))
    identity_owners: dict[str, int] = {}
    path_indices = {record.relative_path: index for index, record in enumerate(records)}
    for index, record in enumerate(records):
        for key in (*record.group_keys, f"sha256:{record.sha256}"):
            previous_index = identity_owners.setdefault(key, index)
            union_find.union(index, previous_index)
        for related_path in record.related_paths:
            if related_path not in path_indices:
                raise AuditError(f"Unknown related image path: {related_path}")
            union_find.union(index, path_indices[related_path])

    grouped: dict[int, list[int]] = {}
    for index in range(len(records)):
        grouped.setdefault(union_find.find(index), []).append(index)
    return list(grouped.values())


def _group_split(records: list[ImageRecord], groups: list[list[int]], seed: int) -> dict[str, set[int]]:
    if len(groups) < len(SPLITS):
        raise AuditError("At least three independent groups are required for train, val, and test")
    class_group_count = {
        class_id: sum(any(class_id in records[index].class_ids for index in group) for group in groups)
        for class_id in range(len(CLASS_NAMES))
    }
    lacking = [CLASS_NAMES[class_id] for class_id, count in class_group_count.items() if count < 3]
    if lacking:
        raise AuditError(f"Class coverage across three independent splits is not possible for: {lacking}")

    group_sizes = [len(group) for group in groups]
    total_images = sum(group_sizes)
    target_sizes = {name: total_images * fraction for name, fraction in SPLIT_FRACTIONS.items()}
    total_class_counts = {
        class_id: sum(sum(class_id in records[index].class_ids for index in group) for group in groups)
        for class_id in range(len(CLASS_NAMES))
    }
    best_assignment: dict[str, set[int]] | None = None
    best_score = math.inf

    for attempt in range(128):
        randomizer = random.Random(seed + attempt)
        tie_breakers = [randomizer.random() for _ in groups]

        def group_priority(group_index: int) -> tuple[float, int, float]:
            class_ids = {class_id for index in groups[group_index] for class_id in records[index].class_ids}
            rarity = sum(1 / class_group_count[class_id] for class_id in class_ids)
            return -rarity, -group_sizes[group_index], tie_breakers[group_index]

        order = sorted(range(len(groups)), key=group_priority)
        assignments: dict[str, set[int]] = {split: set() for split in SPLITS}
        split_sizes = {split: 0 for split in SPLITS}
        split_classes = {split: [0] * len(CLASS_NAMES) for split in SPLITS}
        split_group_counts = {split: 0 for split in SPLITS}

        for group_index in order:
            group = groups[group_index]
            class_counts = [sum(class_id in records[index].class_ids for index in group) for class_id in range(len(CLASS_NAMES))]
            candidate_scores = []
            for split in SPLITS:
                old_size = split_sizes[split]
                new_size = old_size + group_sizes[group_index]
                size_delta = abs(new_size - target_sizes[split]) - abs(old_size - target_sizes[split])
                size_score = size_delta / max(target_sizes[split], 1)
                class_score = 0.0
                for class_id, count in enumerate(class_counts):
                    if count == 0:
                        continue
                    old_count = split_classes[split][class_id]
                    target_count = total_class_counts[class_id] * SPLIT_FRACTIONS[split]
                    denominator = max(target_count, 1)
                    class_score += (abs(old_count + count - target_count) - abs(old_count - target_count)) / denominator
                    if old_count == 0:
                        class_score -= 1.0
                empty_split_bonus = -0.5 if split_group_counts[split] == 0 else 0.0
                candidate_scores.append((size_score + class_score + empty_split_bonus, SPLITS.index(split), split))
            selected_split = min(candidate_scores)[2]
            assignments[selected_split].add(group_index)
            split_sizes[selected_split] += group_sizes[group_index]
            split_group_counts[selected_split] += 1
            for class_id, count in enumerate(class_counts):
                split_classes[selected_split][class_id] += count

        if any(count == 0 for split in SPLITS for count in split_classes[split]):
            continue
        score = sum(
            abs(split_sizes[split] - target_sizes[split]) / max(target_sizes[split], 1)
            for split in SPLITS
        )
        if score < best_score:
            best_score = score
            best_assignment = assignments

    if best_assignment is None:
        raise AuditError("Could not assign groups while keeping all four classes in every split")
    return {
        split: {index for group_index in best_assignment[split] for index in groups[group_index]}
        for split in SPLITS
    }


def _assign_splits(
    document: dict[str, Any], root: Path, data_yaml: Path, records: list[ImageRecord], seed: int
) -> dict[str, set[int]]:
    provided = _provided_splits(document, root, data_yaml)
    record_paths = {record.path.resolve(): index for index, record in enumerate(records)}
    if provided is None:
        return _group_split(records, _groups(records), seed)

    assignments: dict[str, set[int]] = {}
    assigned_indices: set[int] = set()
    for split, split_paths in provided.items():
        unknown_paths = split_paths - record_paths.keys()
        if unknown_paths:
            raise AuditError(f"Split {split} contains images absent from the manifest: {sorted(unknown_paths)}")
        indices = {record_paths[path] for path in split_paths}
        overlap = assigned_indices & indices
        if overlap:
            raise AuditError(f"Images appear in more than one split: {sorted(overlap)}")
        assignments[split] = indices
        assigned_indices.update(indices)
    if assigned_indices != set(record_paths.values()):
        raise AuditError("The provided splits must contain every manifest image exactly once")

    groups = _groups(records)
    for split, indices in assignments.items():
        for group in groups:
            if indices.intersection(group):
                if not set(group).issubset(indices):
                    raise AuditError("Dataset leakage: related images or duplicate hashes cross splits")
    for split, indices in assignments.items():
        class_ids = {class_id for index in indices for class_id in records[index].class_ids}
        if class_ids != set(range(len(CLASS_NAMES))):
            missing = [CLASS_NAMES[class_id] for class_id in set(range(len(CLASS_NAMES))) - class_ids]
            raise AuditError(f"Split {split} lacks class coverage for {missing}")
    return assignments


def _write_preview(records: list[ImageRecord], indices: set[int], output_path: Path) -> str:
    image_record = next((records[index] for index in sorted(indices) if records[index].labels), None)
    if image_record is None:
        raise AuditError("Cannot generate a labeled preview from a split with no labeled images")
    with Image.open(image_record.path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default()
    for class_id, center_x, center_y, width, height in image_record.labels:
        left = (center_x - width / 2) * image.width
        top = (center_y - height / 2) * image.height
        right = (center_x + width / 2) * image.width
        bottom = (center_y + height / 2) * image.height
        color = BOX_COLORS[class_id]
        draw.rectangle((left, top, right, bottom), outline=color, width=3)
        draw.text((left, max(0, top - 12)), CLASS_NAMES[class_id], fill=color, font=font)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(output_path, format="PNG")
    return str(output_path)


def _write_prepared_yaml(
    root: Path, records: list[ImageRecord], assignments: dict[str, set[int]], output: Path
) -> Path:
    split_directory = output.parent / "splits"
    split_directory.mkdir(parents=True, exist_ok=True)
    prepared = {"path": str(root), "names": {index: name for index, name in enumerate(CLASS_NAMES)}}
    for split in SPLITS:
        list_path = split_directory / f"{split}.txt"
        lines = [str(records[index].path) for index in sorted(assignments[split])]
        list_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        prepared[split] = str(list_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(yaml.safe_dump(prepared, sort_keys=False), encoding="utf-8")
    return output


def audit_dataset(
    data_yaml: str | Path,
    manifest_path: str | Path,
    output_directory: str | Path,
    *,
    split_seed: int = 42,
    sample_limit: int = 8,
) -> dict[str, Any]:
    """Validate the data contract and write reports, YOLO split lists and GT previews."""
    yaml_path = Path(data_yaml).resolve()
    manifest_file = Path(manifest_path).resolve()
    output_directory = Path(output_directory).resolve()
    document, root = _load_yaml(yaml_path)
    manifest, records = _read_manifest(manifest_file, root)
    image_root = root / "images"
    label_root = root / "labels"
    if not image_root.is_dir():
        raise AuditError("Dataset must contain an images/ directory")
    manifest_paths = {record.path.resolve() for record in records}
    image_paths = {
        _resolve_within_root(root, path.relative_to(root).as_posix(), "Image path")
        for path in image_root.rglob("*")
        if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
    }
    if image_paths != manifest_paths:
        missing = sorted(str(path.relative_to(root)) for path in image_paths - manifest_paths)
        absent = sorted(str(path.relative_to(root)) for path in manifest_paths - image_paths)
        raise AuditError(f"Image inventory does not match the manifest (unlisted={missing}, missing={absent})")
    expected_labels = {_label_path(root, record.path).resolve() for record in records}
    actual_labels = {path.resolve() for path in label_root.rglob("*.txt") if path.is_file()} if label_root.exists() else set()
    if actual_labels != expected_labels:
        orphaned = sorted(str(path.relative_to(root)) for path in actual_labels - expected_labels)
        raise AuditError(f"Label inventory does not match manifest images (orphaned={orphaned})")
    assignments = _assign_splits(document, root, yaml_path, records, split_seed)

    group_ids: dict[int, int] = {}
    for group_id, group in enumerate(_groups(records)):
        for index in group:
            group_ids[index] = group_id
    dataset_digest = hashlib.sha256()
    dataset_digest.update(
        json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    )
    for record in sorted(records, key=lambda item: item.relative_path):
        label_path = _label_path(root, record.path)
        dataset_digest.update(record.relative_path.encode("utf-8"))
        dataset_digest.update(record.sha256.encode("ascii"))
        dataset_digest.update(hashlib.sha256(label_path.read_bytes()).hexdigest().encode("ascii"))
    for split in SPLITS:
        for index in sorted(assignments[split], key=lambda item: records[item].relative_path):
            dataset_digest.update(f"{split}:{records[index].relative_path}\n".encode("utf-8"))

    split_reports: dict[str, dict[str, Any]] = {}
    previews: dict[str, list[str]] = {}
    for split, indices in assignments.items():
        counts = {name: 0 for name in CLASS_NAMES}
        for index in indices:
            for class_id in records[index].class_ids:
                counts[CLASS_NAMES[class_id]] += sum(label[0] == class_id for label in records[index].labels)
        split_reports[split] = {
            "image_count": len(indices),
            "group_count": len({group_ids[index] for index in indices}),
            "class_counts": counts,
        }
        if split in ("train", "val"):
            sample_paths = []
            labeled_indices = [index for index in sorted(indices) if records[index].labels]
            for sample_number, index in enumerate(labeled_indices[:sample_limit], start=1):
                sample_path = output_directory / "samples" / f"{split}-{sample_number:02d}.png"
                sample_paths.append(_write_preview(records, {index}, sample_path))
            previews[split] = sample_paths

    prepared_yaml = _write_prepared_yaml(
        root,
        records,
        assignments,
        output_directory / "data.prepared.yaml",
    )
    image_splits = {
        records[index].relative_path: split
        for split, indices in assignments.items()
        for index in indices
    }
    report = {
        "dataset_version": manifest["dataset_version"],
        "dataset_sha256": dataset_digest.hexdigest(),
        "dataset_root": str(root),
        "image_count": len(records),
        "group_count": len(set(group_ids.values())),
        "split_seed": split_seed,
        "split_fractions_target": SPLIT_FRACTIONS,
        "splits": split_reports,
        "samples": previews,
        "prepared_data_yaml": str(prepared_yaml),
        "images": [
            {
                "path": record.relative_path,
                "sha256": record.sha256,
                "group_id": group_ids[index],
                "split": image_splits[record.relative_path],
                "classes": [CLASS_NAMES[class_id] for class_id in sorted(record.class_ids)],
                "negative": record.is_negative,
            }
            for index, record in enumerate(records)
        ],
    }
    output_directory.mkdir(parents=True, exist_ok=True)
    (output_directory / "audit-report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return report

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from PIL import Image

from omr_pipeline.dataset import AuditError, audit_dataset


CLASSES = ["option", "question", "question_options", "response"]


def create_dataset(
    root: Path,
    *,
    split_config: bool = True,
    invalid_label: str | None = None,
    negative: bool = False,
) -> tuple[Path, Path]:
    root.mkdir(parents=True, exist_ok=True)
    records = []

    for group_index in range(3):
        page_count = 2 if negative and group_index == 0 else 1
        for page_index in range(page_count):
            relative_image = Path("images") / f"exam-{group_index}" / f"page-{page_index}.png"
            image_path = root / relative_image
            image_path.parent.mkdir(parents=True, exist_ok=True)
            image_color = (group_index * 20, page_index * 40, 255)
            Image.new("RGB", (200, 300), image_color).save(image_path)

            relative_label = Path("labels") / relative_image.relative_to("images").with_suffix(".txt")
            label_path = root / relative_label
            label_path.parent.mkdir(parents=True, exist_ok=True)
            is_negative = negative and group_index == 0 and page_index == 1
            label_text = "" if is_negative else "".join(
                f"{class_id} 0.5 0.5 0.2 0.2\n" for class_id in range(4)
            )
            if invalid_label and group_index == 0 and page_index == 0:
                label_text = invalid_label
            label_path.write_text(label_text, encoding="utf-8")

            records.append(
                {
                    "path": relative_image.as_posix(),
                    "exam_id": f"exam-{group_index}",
                    "sheet_id": f"sheet-{group_index}",
                    "capture_session_id": f"session-{group_index}",
                    "related_paths": [],
                    "negative": is_negative,
                }
            )

    manifest_path = root / "dataset_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "dataset_version": "synthetic-v1",
                "source": "synthetic test fixture",
                "license": "synthetic",
                "annotation_rules": "one box for each OMR class",
                "images": records,
            }
        ),
        encoding="utf-8",
    )

    data = {"path": str(root), "names": CLASSES}
    if split_config:
        train_path = "images/exam-0"
        if negative:
            train_path = "images/exam-0"
        data.update(
            {
                "train": train_path,
                "val": "images/exam-1",
                "test": "images/exam-2",
            }
        )
    data_path = root / "data.yaml"
    data_path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return data_path, manifest_path


def test_audit_accepts_complete_dataset_and_writes_overlay_samples(tmp_path: Path) -> None:
    data_path, manifest_path = create_dataset(tmp_path / "dataset")

    report = audit_dataset(data_path, manifest_path, tmp_path / "audit")

    assert report["image_count"] == 3
    assert report["splits"]["train"]["class_counts"] == {name: 1 for name in CLASSES}
    assert report["splits"]["val"]["image_count"] == 1
    assert Path(report["samples"]["train"][0]).is_file()
    assert Path(report["prepared_data_yaml"]).is_file()


def test_generated_split_is_deterministic_and_keeps_groups_together(tmp_path: Path) -> None:
    data_path, manifest_path = create_dataset(tmp_path / "dataset", split_config=False)

    first = audit_dataset(data_path, manifest_path, tmp_path / "first", split_seed=42)
    second = audit_dataset(data_path, manifest_path, tmp_path / "second", split_seed=42)

    first_assignment = {row["path"]: row["split"] for row in first["images"]}
    second_assignment = {row["path"]: row["split"] for row in second["images"]}
    assert first_assignment == second_assignment
    assert set(first_assignment.values()) == {"train", "val", "test"}
    assert all(len(split["class_counts"]) == 4 for split in first["splits"].values())


@pytest.mark.parametrize(
    "label",
    ["4 0.5 0.5 0.2 0.2", "0 0.5 0.5 0.0 0.2", "0 0.99 0.5 0.2 0.2", "0 NaN 0.5 0.2 0.2"],
)
def test_audit_rejects_invalid_yolo_boxes(tmp_path: Path, label: str) -> None:
    data_path, manifest_path = create_dataset(tmp_path / "dataset", invalid_label=label)

    with pytest.raises(AuditError):
        audit_dataset(data_path, manifest_path, tmp_path / "audit")


def test_audit_accepts_declared_negative_image(tmp_path: Path) -> None:
    data_path, manifest_path = create_dataset(tmp_path / "dataset", negative=True)

    report = audit_dataset(data_path, manifest_path, tmp_path / "audit")

    assert report["image_count"] == 4


def test_audit_rejects_empty_labels_without_negative_declaration(tmp_path: Path) -> None:
    data_path, manifest_path = create_dataset(tmp_path / "dataset", negative=True)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["images"][1]["negative"] = False
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(AuditError, match="empty label"):
        audit_dataset(data_path, manifest_path, tmp_path / "audit")


def test_audit_rejects_group_leakage_between_provided_splits(tmp_path: Path) -> None:
    data_path, manifest_path = create_dataset(tmp_path / "dataset")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["images"][1]["exam_id"] = manifest["images"][0]["exam_id"]
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(AuditError, match="leakage"):
        audit_dataset(data_path, manifest_path, tmp_path / "audit")


def test_audit_rejects_image_missing_from_manifest(tmp_path: Path) -> None:
    data_path, manifest_path = create_dataset(tmp_path / "dataset", split_config=False)
    untracked_image = data_path.parent / "images" / "untracked.png"
    Image.new("RGB", (20, 20), "white").save(untracked_image)

    with pytest.raises(AuditError, match="manifest"):
        audit_dataset(data_path, manifest_path, tmp_path / "audit")


def test_audit_requires_all_split_group_identifiers(tmp_path: Path) -> None:
    data_path, manifest_path = create_dataset(tmp_path / "dataset")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    del manifest["images"][0]["capture_session_id"]
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(AuditError, match="capture_session_id"):
        audit_dataset(data_path, manifest_path, tmp_path / "audit")


def test_dataset_fingerprint_includes_manifest_and_split_assignment(tmp_path: Path) -> None:
    data_path, manifest_path = create_dataset(tmp_path / "dataset")
    first = audit_dataset(data_path, manifest_path, tmp_path / "first")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["annotation_rules"] = "revised annotation rules"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    second = audit_dataset(data_path, manifest_path, tmp_path / "second")

    assert first["dataset_sha256"] != second["dataset_sha256"]

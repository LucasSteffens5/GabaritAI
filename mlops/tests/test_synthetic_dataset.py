from __future__ import annotations

from pathlib import Path

import pytest

from omr_pipeline.dataset import audit_dataset
from create_synthetic_dataset import create_synthetic_dataset


def test_synthetic_dataset_is_auditable_and_has_nested_boxes(tmp_path: Path) -> None:
    dataset = create_synthetic_dataset(tmp_path / "synthetic")

    report = audit_dataset(
        dataset / "data.yaml",
        dataset / "dataset_manifest.json",
        tmp_path / "audit",
    )

    assert report["image_count"] == 3
    assert set(report["splits"]) == {"train", "val", "test"}
    assert all(split["class_counts"]["response"] == 1 for split in report["splits"].values())


def test_synthetic_dataset_generator_does_not_overwrite_existing_directory(tmp_path: Path) -> None:
    target = tmp_path / "synthetic"
    target.mkdir()
    marker = target / "keep.txt"
    marker.write_text("preserve", encoding="utf-8")

    with pytest.raises(FileExistsError):
        create_synthetic_dataset(target)

    assert marker.read_text(encoding="utf-8") == "preserve"

from pathlib import Path

import pytest
import yaml
from PIL import Image

from gabaritai_ml.dataset import CLASS_NAMES, prepare_dataset, validate_dataset


def make_dataset(root: Path) -> Path:
    for split in ("train", "valid", "test"):
        images = root / split / "images"
        labels = root / split / "labels"
        images.mkdir(parents=True)
        labels.mkdir(parents=True)
        colors = {"train": "white", "valid": "#eeeeee", "test": "#dddddd"}
        Image.new("RGB", (100, 100), colors[split]).save(images / "page.png")
        if split == "train":
            (labels / "page.txt").write_text(
                "1 0.5 0.5 0.4 0.4\n0 0.5 0.5 0.6 0.6\n4 0.5 0.5 0.6 0.6\n",
                encoding="utf-8",
            )
        else:
            (labels / "page.txt").write_text("", encoding="utf-8")
    (root / "data.yaml").write_text(
        yaml.safe_dump({"names": CLASS_NAMES}), encoding="utf-8"
    )
    return root


def add_eval_questions(dataset: Path) -> None:
    for split in ("valid", "test"):
        (dataset / split / "labels/page.txt").write_text("1 0.5 0.5 0.4 0.4\n", encoding="utf-8")


def test_empty_labels_are_valid_negatives_and_dataset_hash_is_stable(tmp_path: Path):
    dataset = make_dataset(tmp_path / "dataset")

    first = validate_dataset(dataset)
    second = validate_dataset(dataset)

    assert first["dataset_sha256"] == second["dataset_sha256"]
    assert first["splits"]["valid"]["empty_labels"] == 1


def test_dataset_provenance_is_recorded_and_versioned(tmp_path: Path):
    dataset = make_dataset(tmp_path / "dataset")
    metadata = {
        "version": "dataset-v1",
        "source": "synthetic-fixture",
        "license": "internal",
        "annotation_criteria": "boxes-v1",
    }
    data_yaml = dataset / "data.yaml"
    data_yaml.write_text(yaml.safe_dump({"names": CLASS_NAMES, "metadata": metadata}), encoding="utf-8")

    first = validate_dataset(dataset)
    assert first["provenance"] == metadata
    data_yaml.write_text(yaml.safe_dump({"names": CLASS_NAMES, "metadata": {**metadata, "version": "dataset-v2"}}), encoding="utf-8")

    assert validate_dataset(dataset)["dataset_sha256"] != first["dataset_sha256"]


def test_dataset_and_prepared_hashes_do_not_depend_on_absolute_paths(tmp_path: Path):
    first = make_dataset(tmp_path / "first")
    second = make_dataset(tmp_path / "second")
    add_eval_questions(first)
    add_eval_questions(second)

    assert validate_dataset(first)["dataset_sha256"] == validate_dataset(second)["dataset_sha256"]
    first_prepared = prepare_dataset(first, tmp_path / "run-a")
    second_prepared = prepare_dataset(second, tmp_path / "run-b")
    assert first_prepared["prepared_sha256"] == second_prepared["prepared_sha256"]


@pytest.mark.parametrize(
    "label",
    ["5 0.5 0.5 0.2 0.2", "0 nan 0.5 0.2 0.2", "0 0.05 0.5 0.2 0.2"],
)
def test_invalid_class_or_box_is_rejected(tmp_path: Path, label: str):
    dataset = make_dataset(tmp_path / "dataset")
    (dataset / "train/labels/page.txt").write_text(label, encoding="utf-8")

    with pytest.raises(ValueError, match="train/labels/page.txt"):
        validate_dataset(dataset)


def test_duplicate_images_across_splits_are_rejected(tmp_path: Path):
    dataset = make_dataset(tmp_path / "dataset")
    (dataset / "valid/images/page.png").write_bytes(
        (dataset / "train/images/page.png").read_bytes()
    )

    with pytest.raises(ValueError, match="Duplicata entre splits"):
        validate_dataset(dataset)


def test_prepare_clips_boxes_to_question_crop_and_is_repeatable(tmp_path: Path):
    dataset = make_dataset(tmp_path / "dataset")
    add_eval_questions(dataset)
    output = tmp_path / "run"

    manifest = prepare_dataset(dataset, output)

    stage2_label = output / "prepared/stage2/train/labels/page_q0.txt"
    rows = [line.split() for line in stage2_label.read_text().splitlines()]
    assert rows == [
        ["0", "0.500000", "0.500000", "1.000000", "1.000000"],
        ["1", "0.500000", "0.500000", "1.000000", "1.000000"],
    ]
    assert manifest["transform_version"] == "question-crop-intersection-v1"

    with pytest.raises(FileExistsError, match="prepared"):
        prepare_dataset(dataset, output)


def test_prepare_cleans_abandoned_temporary_generation(tmp_path: Path):
    dataset = make_dataset(tmp_path / "dataset")
    add_eval_questions(dataset)
    output = tmp_path / "run"
    stale = output / ".prepared-interrupted"
    stale.mkdir(parents=True)
    (stale / "partial.txt").write_text("partial", encoding="utf-8")

    prepare_dataset(dataset, output)

    assert not stale.exists()
    assert (output / "prepared/manifest.json").is_file()


def test_prepare_rejects_empty_question_crop_set(tmp_path: Path):
    dataset = make_dataset(tmp_path / "dataset")
    (dataset / "train/labels/page.txt").write_text("", encoding="utf-8")
    (dataset / "valid/labels/page.txt").write_text("", encoding="utf-8")
    (dataset / "test/labels/page.txt").write_text("", encoding="utf-8")

    with pytest.raises(ValueError, match="questão"):
        prepare_dataset(dataset, tmp_path / "run")

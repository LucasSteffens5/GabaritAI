from pathlib import Path

import pytest

from gabaritai_ml.config import load_config, resume_fingerprint


def test_resume_fingerprint_allows_only_paths_and_device_to_change(tmp_path: Path):
    config = {
        "run_id": "sample",
        "model": "yolo26m.pt",
        "workflow": "two_stage",
        "recipe": "optimized",
        "seed": 42,
        "dataset": str(tmp_path / "dataset"),
        "output": str(tmp_path / "runs"),
        "runtime": {"device": "0", "batch": 2, "workers": 2},
    }
    remapped = {
        **config,
        "dataset": "/content/dataset_v0",
        "output": "/content/runs",
        "runtime": {"device": "cpu", "batch": 2, "workers": 2},
    }

    assert resume_fingerprint(config) == resume_fingerprint(remapped)
    remapped["runtime"]["batch"] = 4
    assert resume_fingerprint(config) != resume_fingerprint(remapped)


def test_invalid_model_is_rejected(tmp_path: Path):
    path = tmp_path / "config.yaml"
    path.write_text(
        "run_id: bad\nmodel: yolo26x.pt\nworkflow: two_stage\nrecipe: optimized\n"
        "dataset: data\noutput: runs\nseed: 42\nruntime: {device: cpu}\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError) as error:
        load_config(path)
    assert str(error.value) == "model inválido: escolha yolo26m.pt"


def test_partial_stage_configuration_keeps_explicit_defaults(tmp_path: Path):
    path = tmp_path / "config.yaml"
    path.write_text(
        "run_id: partial\nmodel: yolo26m.pt\nworkflow: two_stage\nrecipe: optimized\n"
        "dataset: data\noutput: runs\nseed: 42\nruntime: {device: cpu}\n"
        "training:\n  stage1: {epochs: 4}\n  stage2: {imgsz: 640}\n",
        encoding="utf-8",
    )

    config = load_config(path)

    assert config["training"]["stage1"]["epochs"] == 4
    assert config["training"]["stage1"]["imgsz"] == 1024
    assert config["training"]["stage2"]["imgsz"] == 640
    assert config["training"]["stage2"]["epochs"] == 200

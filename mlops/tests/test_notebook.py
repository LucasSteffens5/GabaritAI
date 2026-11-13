from __future__ import annotations

import json
from pathlib import Path


def test_colab_notebook_is_valid_and_exposes_separate_pipeline_stages() -> None:
    notebook_path = Path(__file__).resolve().parents[1] / "notebooks" / "yolo11_omr_pipeline.ipynb"
    notebook = json.loads(notebook_path.read_text(encoding="utf-8"))
    cells = notebook["cells"]
    code_cells = ["".join(cell["source"]) for cell in cells if cell["cell_type"] == "code"]

    assert notebook["nbformat"] == 4
    assert any("CODE_REF = \"REPLACE_WITH_MERGED_COMMIT_SHA\"" in cell for cell in code_cells)
    assert any('"validate"' in cell and "dataset_manifest.json" in cell for cell in code_cells)
    assert any('"--device", "cpu"' in cell for cell in code_cells)
    assert any("requirements-test.txt" in cell and "pytest" in cell for cell in code_cells)
    assert any("def train_run" in cell for cell in code_cells)
    assert any('"freeze"' in cell for cell in code_cells)
    assert any('"export"' in cell for cell in code_cells)
    assert any('"parity"' in cell for cell in code_cells)
    assert any('"--split", "test"' in cell for cell in code_cells)
    assert any('"release"' in cell for cell in code_cells)

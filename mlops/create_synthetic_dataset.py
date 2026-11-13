from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import yaml
from PIL import Image, ImageDraw

CLASS_NAMES = ["option", "question", "question_options", "response"]
PAGE_SIZE = (640, 900)
OPTION_BOXES = [(100, 350, 540, 445), (100, 455, 540, 550), (100, 560, 540, 655), (100, 665, 540, 760)]
QUESTION_BOX = (100, 75, 540, 235)
QUESTION_OPTIONS_BOX = (85, 320, 555, 785)
RESPONSE_BOX = (125, 375, 170, 420)


def _yolo_box(class_id: int, box: tuple[int, int, int, int]) -> str:
    left, top, right, bottom = box
    width, height = PAGE_SIZE
    center_x = ((left + right) / 2) / width
    center_y = ((top + bottom) / 2) / height
    box_width = (right - left) / width
    box_height = (bottom - top) / height
    return f"{class_id} {center_x:.6f} {center_y:.6f} {box_width:.6f} {box_height:.6f}"


def create_synthetic_dataset(output_directory: str | Path) -> Path:
    destination = Path(output_directory)
    destination.mkdir(parents=True, exist_ok=False)
    records: list[dict[str, Any]] = []
    for index in range(3):
        relative_image = Path("images") / f"exam-{index}" / "page.png"
        image_path = destination / relative_image
        image_path.parent.mkdir(parents=True)
        image = Image.new("RGB", PAGE_SIZE, "white")
        drawing = ImageDraw.Draw(image)
        drawing.rectangle(QUESTION_BOX, outline="#222222", width=2)
        drawing.text((115, 95), f"Sample synthetic question {index + 1}", fill="#222222")
        drawing.rectangle(QUESTION_OPTIONS_BOX, outline="#222222", width=2)
        for option_index, option_box in enumerate(OPTION_BOXES):
            drawing.rectangle(option_box, outline="#555555", width=2)
            drawing.text((115, option_box[1] + 30), f"{chr(65 + option_index)}) Option text", fill="#222222")
        drawing.line((133, 382, 162, 411), fill="#d62728", width=6)
        drawing.line((162, 382, 133, 411), fill="#d62728", width=6)
        image.save(image_path, format="PNG")

        relative_label = Path("labels") / relative_image.relative_to("images").with_suffix(".txt")
        label_path = destination / relative_label
        label_path.parent.mkdir(parents=True)
        labels = [
            _yolo_box(1, QUESTION_BOX),
            _yolo_box(2, QUESTION_OPTIONS_BOX),
            *(_yolo_box(0, option_box) for option_box in OPTION_BOXES),
            _yolo_box(3, RESPONSE_BOX),
        ]
        label_path.write_text("\n".join(labels) + "\n", encoding="utf-8")
        records.append(
            {
                "path": relative_image.as_posix(),
                "exam_id": f"synthetic-exam-{index}",
                "sheet_id": f"synthetic-sheet-{index}",
                "capture_session_id": f"synthetic-session-{index}",
                "related_paths": [],
                "negative": False,
            }
        )

    (destination / "dataset_manifest.json").write_text(
        json.dumps(
            {
                "dataset_version": "synthetic-smoke-v1",
                "source": "generated local smoke-test data",
                "license": "synthetic",
                "annotation_rules": "boxes generated together with synthetic page graphics",
                "images": records,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (destination / "data.yaml").write_text(
        yaml.safe_dump({"path": ".", "names": CLASS_NAMES}, sort_keys=False),
        encoding="utf-8",
    )
    return destination


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a tiny synthetic YOLO dataset for a Colab smoke test")
    parser.add_argument("--output", required=True, type=Path)
    arguments = parser.parse_args()
    result = create_synthetic_dataset(arguments.output)
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

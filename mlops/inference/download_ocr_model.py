"""Download the pinned PaddleOCR recognition model into the inference image."""

from pathlib import Path

from huggingface_hub import snapshot_download

MODEL_DIR = Path("/opt/models/latin-pp-ocrv5-mobile-rec")


def main() -> None:
    snapshot_download(
        repo_id="PaddlePaddle/latin_PP-OCRv5_mobile_rec",
        revision="ab2cd5cc5fa6309be2e5acdfe66eca2c2c127d57",
        local_dir=MODEL_DIR,
    )
    required_files = ("inference.json", "inference.pdiparams", "inference.yml")
    missing_files = [
        file_name for file_name in required_files if not (MODEL_DIR / file_name).is_file()
    ]
    if missing_files:
        raise RuntimeError(f"Pinned OCR model is missing files: {missing_files}")


if __name__ == "__main__":
    main()

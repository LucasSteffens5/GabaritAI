from io import BytesIO

from PIL import Image, UnidentifiedImageError

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 25_000_000
MAX_BATCH_BYTES = 50 * 1024 * 1024
MAX_BATCH_FILES = 20
ALLOWED_FORMATS = {"JPEG", "PNG"}


def validate_photo(data: bytes) -> tuple[str, int, int]:
    if not data:
        raise ValueError("O arquivo está vazio.")
    if len(data) > MAX_FILE_BYTES:
        raise ValueError("A foto excede 10 MiB.")
    try:
        with Image.open(BytesIO(data)) as image:
            if image.format not in ALLOWED_FORMATS:
                raise ValueError("Envie uma imagem JPEG ou PNG.")
            width, height = image.size
            if width * height > MAX_IMAGE_PIXELS:
                raise ValueError("A foto excede 25 megapixels.")
            image.verify()
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("Não foi possível abrir a imagem.") from exc
    return image.format.lower(), width, height

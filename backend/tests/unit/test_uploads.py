from io import BytesIO

import pytest
from PIL import Image

from app.domain.uploads import MAX_IMAGE_PIXELS, validate_photo


def encoded_image(size=(20, 20), image_format="JPEG"):
    image = Image.new("RGB", size, "white")
    output = BytesIO()
    image.save(output, format=image_format)
    return output.getvalue()


def test_photo_validation_allows_only_jpeg_and_png_content():
    assert validate_photo(encoded_image(image_format="PNG")) == ("png", 20, 20)
    with pytest.raises(ValueError, match="JPEG ou PNG"):
        validate_photo(encoded_image(image_format="GIF"))
    with pytest.raises(ValueError, match="abrir a imagem"):
        validate_photo(b"not an image named photo.jpg")


def test_photo_validation_rejects_images_above_the_pixel_limit():
    side = int(MAX_IMAGE_PIXELS**0.5) + 1
    with pytest.raises(ValueError, match="25 megapixels"):
        validate_photo(encoded_image((side, side)))

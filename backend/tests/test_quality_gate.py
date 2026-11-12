from collections.abc import Sequence
from io import BytesIO

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter

from gabaritai.services import ImageInput, OpenCVImageQualityGate, validate_quality_result

PAGE_CORNERS = ((120, 70), (680, 70), (680, 930), (120, 930))


def make_exam_photo(
    corners: Sequence[tuple[int, int]] = PAGE_CORNERS,
    page_color: tuple[int, int, int] = (245, 245, 240),
    background_color: tuple[int, int, int] = (65, 78, 63),
    blur_radius: float = 0,
    dark_region: tuple[int, int, int, int] | None = None,
    include_print: bool = True,
) -> bytes:
    photo = Image.new("RGB", (800, 1000), background_color)
    page_mask = Image.new("L", photo.size, 0)
    ImageDraw.Draw(page_mask).polygon(list(corners), fill=255)
    printed_page = Image.new("RGB", photo.size, page_color)
    draw = ImageDraw.Draw(printed_page)

    left = min(point[0] for point in corners) + 50
    right = max(point[0] for point in corners) - 50
    top = min(point[1] for point in corners) + 65
    if include_print:
        for line in range(7):
            y = top + line * 95
            draw.line((left, y, right, y), fill=(35, 38, 42), width=7)
            draw.line((left, y + 17, right - 90, y + 17), fill=(70, 75, 78), width=3)

        for question in range(4):
            y = top + question * 155 + 40
            for option in range(4):
                x = left + option * 45
                draw.ellipse((x, y, x + 18, y + 18), outline=(20, 20, 20), width=2)

    if blur_radius:
        printed_page = printed_page.filter(ImageFilter.GaussianBlur(blur_radius))
    photo.paste(printed_page, mask=page_mask)
    if dark_region:
        overlay = Image.new("RGB", photo.size, (45, 45, 45))
        region_mask = Image.new("L", photo.size, 0)
        ImageDraw.Draw(region_mask).rectangle(dark_region, fill=170)
        photo = Image.composite(overlay, photo, region_mask)

    buffer = BytesIO()
    photo.save(buffer, format="PNG")
    return buffer.getvalue()


def make_low_contrast_textile_photo() -> bytes:
    size = (900, 1200)
    photo = Image.new("RGB", size, (156, 147, 134))
    background_draw = ImageDraw.Draw(photo)
    for x in range(0, size[0], 14):
        background_draw.line((x, 0, x, size[1]), fill=(157, 148, 135), width=2)
    for y in range(0, size[1], 12):
        background_draw.line((0, y, size[0], y), fill=(155, 146, 133), width=2)

    corners = ((75, 40), (825, 35), (865, 1160), (40, 1175))
    page_mask = Image.new("L", size, 0)
    ImageDraw.Draw(page_mask).polygon(list(corners), fill=255)
    page = Image.new("RGB", size, (174, 164, 150))
    page_draw = ImageDraw.Draw(page)
    for y in (170, 300, 430, 560, 690, 820):
        page_draw.line((115, y, 790, y + 2), fill=(35, 38, 42), width=5)
        page_draw.line((115, y + 13, 720, y + 15), fill=(75, 77, 78), width=2)
    photo.paste(page, mask=page_mask)

    buffer = BytesIO()
    photo.save(buffer, format="PNG")
    return buffer.getvalue()


def evaluate_photo(content: bytes, filename: str = "scan.png") -> tuple[str, ...]:
    result = OpenCVImageQualityGate().evaluate(ImageInput(content, "image/png", "1", filename))
    validate_quality_result(result)
    return result.failure_reasons


def test_gate_approves_clear_complete_page_and_ignores_filename() -> None:
    content = make_exam_photo()

    assert evaluate_photo(content, "ordinary.png") == ()
    assert evaluate_photo(content, "[too_dark][cropped].png") == ()


def test_gate_applies_exif_orientation_before_analysis() -> None:
    source = Image.open(BytesIO(make_exam_photo()))
    exif = source.getexif()
    exif[274] = 6
    buffer = BytesIO()
    source.save(buffer, format="PNG", exif=exif)

    result = OpenCVImageQualityGate().evaluate(ImageInput(buffer.getvalue(), "image/png", "1"))

    assert result.status == "APPROVED"
    assert result.parameters["analysis_size"] == [800, 1000]


def test_gate_marks_an_uncertain_page_outline_as_cropped() -> None:
    buffer = BytesIO()
    Image.new("RGB", (800, 1000), (240, 240, 240)).save(buffer, format="PNG")

    assert evaluate_photo(buffer.getvalue()) == ("CROPPED",)


@pytest.mark.parametrize(
    "corners",
    [
        ((-10, 70), (680, 70), (680, 930), (-10, 930)),
        ((120, 70), (810, 70), (810, 930), (120, 930)),
        ((120, -10), (680, -10), (680, 930), (120, 930)),
        ((120, 70), (680, 70), (680, 1010), (120, 1010)),
    ],
    ids=("left", "right", "top", "bottom"),
)
def test_gate_rejects_a_page_cut_by_each_photo_frame_edge(
    corners: Sequence[tuple[int, int]],
) -> None:
    assert "CROPPED" in evaluate_photo(make_exam_photo(corners))


def test_gate_accepts_a_complete_page_with_a_narrow_visible_frame_margin() -> None:
    content = make_exam_photo(((12, 70), (680, 70), (680, 930), (12, 930)))

    assert evaluate_photo(content) == ()


def test_gate_rejects_a_page_that_nearly_touches_the_photo_frame() -> None:
    content = make_exam_photo(((4, 70), (680, 70), (680, 930), (4, 930)))

    assert "CROPPED" in evaluate_photo(content)


def test_gate_accepts_complete_page_with_low_contrast_edges_and_textured_background() -> None:
    result = OpenCVImageQualityGate().evaluate(
        ImageInput(make_low_contrast_textile_photo(), "image/png", "1")
    )

    assert result.failure_reasons == ()


def test_line_fallback_confirms_a_complete_page_with_boundary_support() -> None:
    with Image.open(BytesIO(make_exam_photo())) as source:
        gray = np.asarray(source.convert("L"))

    corners = OpenCVImageQualityGate._find_page_from_lines(gray)

    assert corners is not None
    assert OpenCVImageQualityGate._has_page_boundary_support(gray, corners)


def test_gate_rejects_a_dark_page_but_not_a_dark_background() -> None:
    dark_page = make_exam_photo(page_color=(60, 60, 60), background_color=(210, 210, 210))
    assert "TOO_DARK" in evaluate_photo(dark_page)
    assert "TOO_DARK" not in evaluate_photo(make_exam_photo())


def test_gate_detects_a_shadow_over_a_large_part_of_the_page() -> None:
    shadowed = make_exam_photo(dark_region=(120, 70, 380, 930))

    assert "TOO_DARK" in evaluate_photo(shadowed)


def test_gate_detects_a_small_shadow_over_printed_text() -> None:
    shadowed = make_exam_photo(dark_region=(170, 130, 260, 260))

    assert "TOO_DARK" in evaluate_photo(shadowed)


def test_gate_rejects_large_rotation_and_perspective() -> None:
    rotated = ((260, 70), (730, 350), (540, 930), (70, 650))
    perspective = ((260, 70), (540, 80), (720, 930), (80, 900))

    assert "BAD_ANGLE" in evaluate_photo(make_exam_photo(rotated))
    assert "BAD_ANGLE" in evaluate_photo(make_exam_photo(perspective))


def test_gate_rejects_blurry_printed_content() -> None:
    assert "DAMAGED_OR_BLURRY" in evaluate_photo(make_exam_photo(blur_radius=4))


def test_gate_reports_sharpness_measured_only_on_printed_regions() -> None:
    gate = OpenCVImageQualityGate()
    clear = gate.evaluate(ImageInput(make_exam_photo(), "image/png", "1"))
    blurred = gate.evaluate(ImageInput(make_exam_photo(blur_radius=4), "image/png", "1"))

    clear_metric = clear.parameters["metrics"]["printed_sharpness_laplacian_variance"]
    blurred_metric = blurred.parameters["metrics"]["printed_sharpness_laplacian_variance"]
    assert clear_metric > blurred_metric
    assert "DAMAGED_OR_BLURRY" not in clear.failure_reasons
    assert "DAMAGED_OR_BLURRY" in blurred.failure_reasons


def test_gate_does_not_infer_blur_when_there_are_no_printed_regions_to_measure() -> None:
    result = OpenCVImageQualityGate().evaluate(
        ImageInput(make_exam_photo(include_print=False), "image/png", "1")
    )

    assert "DAMAGED_OR_BLURRY" not in result.failure_reasons


def test_gate_returns_combined_reasons_in_contract_order() -> None:
    corners = ((2, 70), (300, 80), (780, 930), (2, 900))
    result = evaluate_photo(
        make_exam_photo(
            corners,
            page_color=(100, 100, 100),
            background_color=(210, 210, 210),
            blur_radius=4,
        )
    )

    assert result == ("BAD_ANGLE", "TOO_DARK", "CROPPED", "DAMAGED_OR_BLURRY")

from __future__ import annotations

import numpy as np
from PIL import Image

from omr_pipeline.inference import (
    class_aware_nms,
    letterbox_image,
    postprocess_raw_output,
    restore_boxes,
)


def test_letterbox_produces_normalized_rgb_nchw_tensor() -> None:
    image = Image.new("RGB", (200, 300), (255, 0, 0))

    tensor, transform = letterbox_image(image, image_size=1024)

    assert tensor.shape == (1, 3, 1024, 1024)
    assert tensor.dtype == np.float32
    assert tensor.min() == 0.0
    assert tensor.max() == 1.0
    assert transform.pad_left == 170
    assert transform.pad_top == 0


def test_letterbox_boxes_map_back_to_the_oriented_photo() -> None:
    image = Image.new("RGB", (200, 300), "white")
    _, transform = letterbox_image(image, image_size=1024)
    original = np.array([[170.0, 256.0, 512.0, 768.0]], dtype=np.float32)
    model_boxes = original * transform.scale
    model_boxes[:, [0, 2]] += transform.pad_left
    model_boxes[:, [1, 3]] += transform.pad_top

    restored = restore_boxes(model_boxes, transform)

    np.testing.assert_allclose(restored, original, atol=0.5)


def test_nms_suppresses_same_class_duplicates_and_keeps_nested_classes() -> None:
    kept = class_aware_nms(
        [
            (10, 10, 80, 80, 0.95, 0),
            (11, 11, 79, 79, 0.80, 0),
            (10, 10, 80, 80, 0.90, 2),
        ],
        iou_threshold=0.55,
    )

    assert [(item.class_id, item.confidence) for item in kept] == [(0, 0.95), (2, 0.90)]


def test_raw_outputs_are_decoded_using_per_class_scores() -> None:
    output = np.zeros((1, 8, 2), dtype=np.float32)
    output[0, :4, :] = np.array([[100, 101], [100, 101], [40, 40], [20, 20]])
    output[0, 4 + 3, 0] = 0.91
    output[0, 4 + 0, 1] = 0.88
    transform = letterbox_image(Image.new("RGB", (200, 300)), image_size=1024)[1]

    detections = postprocess_raw_output(output, transform, confidence=0.25, iou_threshold=0.55)

    assert [item.class_id for item in detections] == [3, 0]
    assert all(0 <= item.x1 <= item.x2 <= 200 for item in detections)

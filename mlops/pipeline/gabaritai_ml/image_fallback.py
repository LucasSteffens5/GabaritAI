"""Image-based recovery for answer rows the second YOLO checkpoint cannot read."""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median

from PIL import Image


@dataclass(frozen=True)
class RowBand:
    top: int
    bottom: int

    @property
    def center_y(self) -> float:
        return (self.top + self.bottom) / 2

    @property
    def height(self) -> int:
        return self.bottom - self.top


@dataclass(frozen=True)
class OptionLabelSequence:
    is_valid: bool
    missing_index: int | None


def find_option_row_sequences(
    image: Image.Image, options_count: int
) -> tuple[tuple[RowBand, ...], ...]:
    """Find regularly spaced groups of answer lines in a question crop."""
    import cv2
    import numpy as np

    grayscale = np.asarray(image.convert("L"))
    height, width = grayscale.shape
    if width < 40 or height < 20 or options_count < 2:
        return ()

    roi_width = max(24, int(width * 0.16))
    roi = grayscale[:, :roi_width]
    block_size = min(51, max(15, int(round(width * 0.056)) | 1))
    ink = cv2.adaptiveThreshold(
        roi, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, block_size, 8
    )
    active_rows = np.flatnonzero((ink > 0).sum(axis=1) >= max(3, int(roi_width * 0.025)))
    bands: list[RowBand] = []
    internal_gap = max(3, int(width * 0.006))
    for row in active_rows:
        row_number = int(row)
        if not bands or row_number > bands[-1].bottom + internal_gap:
            bands.append(RowBand(row_number, row_number + 1))
        else:
            previous = bands[-1]
            bands[-1] = RowBand(previous.top, row_number + 1)

    candidates: list[tuple[RowBand, ...]] = []
    for start in range(len(bands) - options_count + 1):
        sequence = tuple(bands[start : start + options_count])
        gaps = [
            current.center_y - previous.center_y
            for previous, current in zip(sequence, sequence[1:], strict=False)
        ]
        typical_height = median(row.height for row in sequence)
        if min(gaps) < max(6, typical_height * 0.9):
            continue
        if max(gaps) - min(gaps) > max(4, median(gaps) * 0.35):
            continue
        candidates.append(sequence)
    return tuple(candidates)


def detect_marked_rows(image: Image.Image, rows: tuple[RowBand, ...]) -> tuple[int, ...]:
    """Find rows with a single ink component that stands out from peer rows."""
    import cv2
    import numpy as np

    grayscale = np.asarray(image.convert("L"))
    height, width = grayscale.shape
    if len(rows) < 2 or width < 40 or height < 20:
        return ()

    block_size = min(51, max(15, int(round(width * 0.056)) | 1))
    ink = cv2.adaptiveThreshold(
        grayscale, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, block_size, 8
    )
    marker_width = max(24, int(width * 0.11))
    padding = max(2, int(round(median(row.height for row in rows) * 0.4)))
    features: list[tuple[int, int, int, int]] = []
    for row in rows:
        top = max(0, row.top - padding)
        bottom = min(height, row.bottom + padding)
        region = ink[top:bottom, :marker_width]
        component_count, _labels, stats, _centroids = cv2.connectedComponentsWithStats(
            (region > 0).astype("uint8"), connectivity=8
        )
        components = [stats[index] for index in range(1, component_count) if stats[index, cv2.CC_STAT_AREA] >= 3]
        if not components:
            features.append((0, 0, 0, int((region > 0).sum())))
            continue
        largest = max(components, key=lambda component: int(component[cv2.CC_STAT_AREA]))
        features.append(
            (
                int(largest[cv2.CC_STAT_AREA]),
                int(largest[cv2.CC_STAT_WIDTH]),
                int(largest[cv2.CC_STAT_HEIGHT]),
                int((region > 0).sum()),
            )
        )

    marked: list[int] = []
    for index, (area, component_width, component_height, ink_count) in enumerate(features):
        peer_features = [feature for peer_index, feature in enumerate(features) if peer_index != index]
        median_area = max(1, median(feature[0] for feature in peer_features))
        median_width = max(1, median(feature[1] for feature in peer_features))
        median_height = max(1, median(feature[2] for feature in peer_features))
        median_ink = max(1, median(feature[3] for feature in peer_features))
        is_large_component = area >= max(32, median_area * 2.0)
        is_tall_component = component_height >= max(8, median_height * 1.35)
        is_wide_component = component_width >= max(8, median_width * 1.4)
        has_local_ink_excess = ink_count >= max(28, median_ink * 1.25)
        if is_large_component and is_tall_component and has_local_ink_excess:
            marked.append(index)
        elif is_large_component and is_wide_component and has_local_ink_excess:
            marked.append(index)
    return tuple(marked)


def validate_option_labels(
    labels: tuple[str | None, ...], options_count: int
) -> OptionLabelSequence:
    """Accept a complete A.. sequence or one unreadable label at its exact slot."""
    if len(labels) != options_count:
        return OptionLabelSequence(False, None)
    missing_indexes = [index for index, label in enumerate(labels) if label is None]
    if len(missing_indexes) > 1:
        return OptionLabelSequence(False, None)
    expected = tuple(chr(ord("A") + index) for index in range(options_count))
    if any(label is not None and label != expected[index] for index, label in enumerate(labels)):
        return OptionLabelSequence(False, None)
    return OptionLabelSequence(True, missing_indexes[0] if missing_indexes else None)

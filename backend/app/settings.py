import math
import os


AUTOMATION_THRESHOLD_ENV = "GABARITAI_AUTOMATION_THRESHOLD"
DEFAULT_AUTOMATION_THRESHOLD = 0.70


def load_automation_threshold(value: str | None = None) -> float:
    configured_value = value
    if configured_value is None:
        configured_value = os.getenv(
            AUTOMATION_THRESHOLD_ENV,
            str(DEFAULT_AUTOMATION_THRESHOLD),
        )
    try:
        threshold = float(configured_value)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"{AUTOMATION_THRESHOLD_ENV} precisa ser um número entre 0.0 e 1.0."
        ) from exc
    if not math.isfinite(threshold) or not 0.0 <= threshold <= 1.0:
        raise ValueError(
            f"{AUTOMATION_THRESHOLD_ENV} precisa estar entre 0.0 e 1.0."
        )
    return threshold


# Loaded during application import so invalid environment values stop startup.
AUTOMATION_THRESHOLD = load_automation_threshold()

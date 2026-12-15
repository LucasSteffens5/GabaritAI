import pytest

from app.settings import load_automation_threshold


@pytest.mark.parametrize("value", ["0.60", "0.75", "0.85"])
def test_loads_supported_alternative_thresholds(value):
    assert load_automation_threshold(value) == float(value)


@pytest.mark.parametrize("value", ["invalid", "-0.01", "1.01", "nan", "inf", "-inf"])
def test_rejects_invalid_thresholds(value):
    with pytest.raises(ValueError, match="GABARITAI_AUTOMATION_THRESHOLD"):
        load_automation_threshold(value)


@pytest.mark.parametrize(("value", "expected"), [("0", 0.0), ("1", 1.0)])
def test_accepts_threshold_endpoints(value, expected):
    assert load_automation_threshold(value) == expected

from app.main import health
from app.settings import AUTOMATION_THRESHOLD


def test_health_reports_the_configured_automation_threshold():
    assert health()["automation_threshold"] == AUTOMATION_THRESHOLD

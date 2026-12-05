from types import SimpleNamespace
import time

from gabaritai_ml.training import _epoch_duration


def test_epoch_duration_measures_current_epoch_when_ultralytics_value_is_none():
    trainer = SimpleNamespace(epoch_time=None, epoch_time_start=time.time() - 1.0)

    assert _epoch_duration(trainer) >= 1.0

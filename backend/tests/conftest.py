import os
import sys

os.environ.setdefault("GPIOZERO_PIN_FACTORY", "mock")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
import schedule
from gpiozero import Device


@pytest.fixture(autouse=True)
def isolated_history_db(tmp_path, monkeypatch):
    """Cada test usa su propia base de datos, nunca la de producción."""
    monkeypatch.setenv("MAYORDOMO_DB", str(tmp_path / "test.db"))


@pytest.fixture(autouse=True)
def clear_schedule():
    schedule.clear()
    yield
    schedule.clear()


@pytest.fixture(autouse=True)
def reset_mock_pins():
    yield
    if Device.pin_factory is not None:
        Device.pin_factory.reset()

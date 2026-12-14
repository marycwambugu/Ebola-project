"""Run with:  python -m pytest   (or plain: python tests/test_logic.py)"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.logic import adjust_for_ambient, alert_level, is_fever


def test_no_ambient_means_no_change():
    assert adjust_for_ambient(37.0, None) == 37.0


def test_cold_weather_raises_reading():
    assert adjust_for_ambient(37.0, 12.0) == 38.0      # 0.1 * (22 - 12) = +1.0


def test_correction_is_capped():
    assert adjust_for_ambient(36.0, -30.0) == 37.5     # capped at +1.5


def test_fever_threshold():
    assert is_fever(38.0) and not is_fever(37.9)


def test_alert_levels():
    assert alert_level([]) is None
    assert alert_level([True, False]) is None
    assert alert_level([False, True]) == "fever"
    assert alert_level([True, True, True]) == "sustained_fever"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name)

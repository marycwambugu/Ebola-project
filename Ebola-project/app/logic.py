"""Core EbolaGuard rules, kept free of FastAPI so they are easy to unit-test."""

# WHO's Ebola case definitions use fever of 38 °C or above.
FEVER_THRESHOLD_C = 38.0

# How many fever readings in a row count as "sustained" (one reading can be noise).
SUSTAINED_COUNT = 3

# --- Ambient correction --------------------------------------------------------
# A skin/wrist sensor reads lower in cold weather and higher in hot sun.
# This is a simple linear correction around a comfortable 22 °C room.
# K = 0.1 is a PLACEHOLDER: fit it from your own paired data
# (wrist reading + outdoor temp + a reference thermometer reading).
REFERENCE_AMBIENT_C = 22.0
AMBIENT_K = 0.1
MAX_CORRECTION_C = 1.5


def adjust_for_ambient(raw_temp_c: float, ambient_temp_c: float | None) -> float:
    """Shift the reading up when it's cold outside and down when it's hot."""
    if ambient_temp_c is None:
        return round(raw_temp_c, 2)
    correction = AMBIENT_K * (REFERENCE_AMBIENT_C - ambient_temp_c)
    correction = max(-MAX_CORRECTION_C, min(MAX_CORRECTION_C, correction))
    return round(raw_temp_c + correction, 2)


def is_fever(adjusted_temp_c: float, threshold_c: float = FEVER_THRESHOLD_C) -> bool:
    return adjusted_temp_c >= threshold_c


def alert_level(recent_flags: list[bool]) -> str | None:
    """recent_flags = is_fever for the latest readings, newest LAST.

    Returns 'sustained_fever', 'fever', or None.
    """
    if not recent_flags or not recent_flags[-1]:
        return None
    tail = recent_flags[-SUSTAINED_COUNT:]
    if len(tail) == SUSTAINED_COUNT and all(tail):
        return "sustained_fever"
    return "fever"

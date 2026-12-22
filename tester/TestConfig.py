from __future__ import annotations

from dataclasses import dataclass, field


def _parse_requires(value, where: str) -> list:
    """Normalise a `requires` setting (calibration ids) to a list of unique strings."""
    if value in (None, ''):
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)) or not all(isinstance(v, str) and v.strip() for v in value):
        raise ValueError(f"{where}: 'requires' must be a list of calibration ids")
    out = []
    for v in value:
        if v.strip() not in out:
            out.append(v.strip())
    return out


def parse_retry(value) -> int:
    """Validate a `retry` setting (number of extra attempts)."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"retry must be a non-negative integer, got {value!r}")
    return value


MAX_DECIMALS = 12


def parse_decimals(value, key: str = 'decimals'):
    """Validate a display precision setting (digits after the decimal point); None = not set."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= MAX_DECIMALS:
        raise ValueError(f"{key} must be a whole number from 0 to {MAX_DECIMALS}, got {value!r}")
    return value


def format_number(value, decimals):
    """*value* with *decimals* digits after the point; unchanged when not a number or not set."""
    if decimals is None or isinstance(value, bool):
        return value
    try:
        return f"{float(value):.{decimals}f}"
    except (TypeError, ValueError):
        return value

@dataclass
class TestConfig:
    attr: dict
    tolerance: dict
    unit: str = ''
    x_unit: str = ''
    name: str = field(default="untitled")
    abortonfailure: bool = field(default=False)
    infoonly: bool = field(default=False)
    skip: bool = field(default=False)
    retry: int = field(default=0)          # extra attempts after FAIL/ERROR
    retry_delay: float = field(default=0.0)  # seconds between attempts
    requires: list = field(default_factory=list)  # calibration ids this test needs (duts.json `calibrations`)
    decimals: int | None = None            # display only: digits after the point for values and limits (Y for 2D)
    x_decimals: int | None = None          # display only: digits after the point for the X axis of 2D results

    @staticmethod
    def from_dict(d):
        tc = TestConfig(attr={}, tolerance={})
        tc.name = d.get("name", tc.name)
        tc.unit = d.get("unit", tc.unit)
        tc.x_unit = d.get("x_unit", tc.x_unit)
        tc.tolerance = d.get("tolerance", tc.tolerance)
        tc.abortonfailure = d.get("abortonfailure", tc.abortonfailure)
        tc.infoonly = d.get("infoonly", tc.infoonly)
        tc.skip = d.get("skip", tc.skip)
        tc.retry = parse_retry(d.get("retry", tc.retry))
        tc.retry_delay = float(d.get("retry_delay", tc.retry_delay))
        tc.attr = d.get("attr", tc.attr)
        tc.requires = _parse_requires(d.get("requires"), f"test '{tc.name}'")
        tc.decimals = parse_decimals(d.get("decimals"))
        tc.x_decimals = parse_decimals(d.get("x_decimals"), 'x_decimals')
        return tc

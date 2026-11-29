from dataclasses import dataclass, field


def parse_retry(value) -> int:
    """Validate a `retry` setting (number of extra attempts)."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"retry must be a non-negative integer, got {value!r}")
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
        return tc

"""Reference (golden) units: registered serial numbers with known values per test.

Declared in ``duts.json`` under the top-level ``reference_units`` list::

    "reference_units": [
        {"serial_number": "SSB-GOLDEN-01", "dut": "Smart Sensor Board", "name": "Golden unit #1",
         "references": [
             {"suite": "Sensor Accuracy", "test": "Temperature", "value": 25.0, "max_diff": 0.3},
             {"test": "Supply current", "value": 42.0, "max_diff_pct": 5}
         ]}
    ]

* A run of a program with ``kind: "verification"`` on a registered reference unit
  (matched by DUT and serial number) compares every numeric test result that has a
  reference entry against its reference value, **in addition to** its normal limits.
  A result outside the allowed difference fails, so the verification fails.
* When reference units are declared for a DUT, its verification programs only run
  on one of them: ``run()`` refuses any other serial number
  (:class:`ReferenceUnitError`). DUTs without reference units behave as before.
* ``max_diff`` is an absolute difference in the test's unit; ``max_diff_pct`` is a
  percentage of the reference value. Set one of them.
* What was compared is stored with the run (``runs.reference``) and shown in its report.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from numbers import Number


class ReferenceUnitError(ValueError):
    """Raised by ``Tester.run()`` when a verification program runs on an unregistered unit."""


def _number(d: dict, key: str, where: str, required: bool = False, non_negative: bool = False):
    v = d.get(key)
    if v is None:
        if required:
            raise ValueError(f"{where}: '{key}' is required")
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(f"{where}: '{key}' must be a number")
    if non_negative and v < 0:
        raise ValueError(f"{where}: '{key}' must not be negative")
    return float(v)


@dataclass
class ReferenceValue:
    test: str
    value: float
    suite: str = ''              # '' matches the test in any suite
    max_diff: float | None = None
    max_diff_pct: float | None = None

    def allowed(self) -> float:
        """The allowed absolute difference."""
        if self.max_diff is not None:
            return self.max_diff
        return abs(self.value) * (self.max_diff_pct or 0.0) / 100.0

    def allowed_str(self) -> str:
        if self.max_diff is not None:
            return f"±{_fmt(self.max_diff)}"
        return f"±{_fmt(self.max_diff_pct)}% (±{_fmt(self.allowed())})"

    @staticmethod
    def from_dict(d: dict, where: str) -> 'ReferenceValue':
        if not isinstance(d, dict):
            raise ValueError(f"{where}: each reference must be an object")
        test = str(d.get('test') or '').strip()
        if not test:
            raise ValueError(f"{where}: reference without a 'test'")
        where = f"{where}, test '{test}'"
        r = ReferenceValue(
            test=test, suite=str(d.get('suite') or '').strip(),
            value=_number(d, 'value', where, required=True),
            max_diff=_number(d, 'max_diff', where, non_negative=True),
            max_diff_pct=_number(d, 'max_diff_pct', where, non_negative=True),
        )
        if (r.max_diff is None) == (r.max_diff_pct is None):
            raise ValueError(f"{where}: set exactly one of 'max_diff' or 'max_diff_pct'")
        return r

    def matches(self, suite: str, test: str) -> bool:
        return self.test == test and (not self.suite or self.suite == suite)


@dataclass
class ReferenceUnit:
    serial_number: str
    dut: str
    name: str = ''
    description: str = ''
    references: list[ReferenceValue] = field(default_factory=list)

    @property
    def label(self) -> str:
        return self.name or self.serial_number

    @staticmethod
    def from_dict(d: dict) -> 'ReferenceUnit':
        if not isinstance(d, dict):
            raise ValueError("each reference unit must be an object")
        sn = str(d.get('serial_number') or '').strip()
        if not sn:
            raise ValueError("reference unit without a 'serial_number'")
        dut = str(d.get('dut') or '').strip()
        if not dut:
            raise ValueError(f"reference unit '{sn}': 'dut' is required")
        items = d.get('references') or []
        if not isinstance(items, list) or not items:
            raise ValueError(f"reference unit '{sn}': 'references' must be a non-empty list")
        refs, seen = [], set()
        for item in items:
            r = ReferenceValue.from_dict(item, f"reference unit '{sn}'")
            key = (r.suite, r.test)
            if key in seen:
                raise ValueError(f"reference unit '{sn}': test '{r.test}' is listed twice")
            seen.add(key)
            refs.append(r)
        return ReferenceUnit(serial_number=sn, dut=dut, name=str(d.get('name') or '').strip(),
                             description=str(d.get('description') or ''), references=refs)

    def reference_for(self, suite: str, test: str) -> ReferenceValue | None:
        # An entry naming the suite wins over one that matches any suite.
        exact = next((r for r in self.references if r.suite and r.matches(suite, test)), None)
        return exact or next((r for r in self.references if not r.suite and r.matches(suite, test)), None)

    def to_dict(self) -> dict:
        return {
            'serial_number': self.serial_number, 'dut': self.dut, 'name': self.name,
            'description': self.description,
            'references': [{k: v for k, v in vars(r).items() if v not in (None, '')} for r in self.references],
        }


def parse_reference_units(doc: dict | None) -> list[ReferenceUnit]:
    """Read the top-level ``reference_units`` list of a duts.json document."""
    items = (doc or {}).get('reference_units') or []
    if not isinstance(items, list):
        raise ValueError("'reference_units' must be a list")
    units, seen = [], set()
    for item in items:
        u = ReferenceUnit.from_dict(item)
        key = (u.dut, u.serial_number)
        if key in seen:
            raise ValueError(f"reference unit '{u.serial_number}' is declared twice for DUT '{u.dut}'")
        seen.add(key)
        units.append(u)
    return units


def units_for_dut(units: list[ReferenceUnit], dut: str) -> list[ReferenceUnit]:
    return [u for u in units or [] if u.dut == dut]


def find_unit(units: list[ReferenceUnit], dut: str, serial_number: str) -> ReferenceUnit | None:
    sn = (serial_number or '').strip()
    return next((u for u in units or [] if u.dut == dut and u.serial_number == sn), None)


def _fmt(v) -> str:
    if v is None:
        return ''
    return f"{v:.6g}"


def check_result(ref: ReferenceValue, result) -> dict | None:
    """Compare one ``TestResult`` against *ref*, failing it when outside the allowed difference.

    Returns the check record stored with the run, or None when the result was not
    evaluated (skipped, info-only, or not executed).
    """
    from .TestResult import TestResult
    E = TestResult.TestEval
    if result.result in (E.SKIPPED, E.UNKNOWN, E.ABORTED) or result.value is None:
        return None
    allowed = ref.allowed()
    rec = {'suite': result.suite, 'test': result.name, 'unit': getattr(result, 'unit', '') or '',
           'reference': ref.value, 'allowed': allowed, 'allowed_str': ref.allowed_str(),
           'value': None, 'diff': None, 'ok': False}
    value = result.value
    if isinstance(value, bool) or not isinstance(value, Number):
        rec['note'] = 'not a numeric result'
        if result.result in (E.PASS, E.INFOONLY):
            result.result = E.ERROR
        _append(result, f"Reference check: result is not numeric (reference {_fmt(ref.value)})")
        return rec
    diff = float(value) - ref.value
    ok = abs(diff) <= allowed + 1e-12 * max(1.0, abs(ref.value))
    rec.update(value=float(value), diff=diff, ok=ok)
    text = f"reference {_fmt(ref.value)} {ref.allowed_str()}, difference {diff:+.6g}"
    if ok:
        if result.result == E.INFOONLY:   # no limits of its own: the reference is the check
            result.result = E.PASS
        _append(result, f"Reference check passed: {text}")
    else:
        if result.result in (E.PASS, E.INFOONLY):
            result.result = E.FAIL
        _append(result, f"Reference check FAILED: {text}")
    return rec


def _append(result, text: str) -> None:
    result.comment = f"{result.comment} | {text}" if result.comment else text

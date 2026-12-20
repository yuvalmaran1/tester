"""Station calibrations, self-tests and verifications: declarations, validity and results.

A *calibration* here is any recurring station maintenance procedure declared in
``duts.json`` under the top-level ``calibrations`` list. Self-tests and reference
verifications use the same model (set ``kind``)::

    "calibrations": [
        {"id": "dmm", "name": "DMM calibration", "kind": "calibration",
         "dut": "Station", "program": "DMM Calibration",
         "valid_days": 90, "valid_runs": 5000, "lead_days": 7}
    ]

* The procedure is an ordinary program (``dut`` + ``program``); its results are
  ordinary test results stored with the run.
* Validity is evaluated from the last passing run of that program **on this
  station**: it expires ``valid_days`` after that run ended and/or after
  ``valid_runs`` production runs. ``lead_days`` / ``lead_runs`` mark it "due soon".
  A completed run that FAILs or ERRORs after the last pass makes it ``failed``.
* Programs, test suites and test cases list what they need with ``requires``;
  requirements bubble upwards and only tests selected for the run count.

Test code reads the latest passing results with :class:`tester.TestUtil.Calibrations`.
"""
from __future__ import annotations

import json as std_json
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta
from typing import Callable, Iterable

from .TestConfig import _parse_requires
from .TestProgram import RUN_KINDS, run_kind_label

CALIBRATION_KINDS = tuple(k for k in RUN_KINDS if k != 'production')

# Validity states. Only ``ok`` and ``due_soon`` satisfy a requirement.
STATE_OK = 'ok'
STATE_DUE_SOON = 'due_soon'
STATE_EXPIRED = 'expired'
STATE_FAILED = 'failed'
STATE_UNKNOWN = 'unknown'          # never passed on this station
VALID_STATES = (STATE_OK, STATE_DUE_SOON)
STATE_LABELS = {
    STATE_OK: 'Valid',
    STATE_DUE_SOON: 'Due soon',
    STATE_EXPIRED: 'Expired',
    STATE_FAILED: 'Failed',
    STATE_UNKNOWN: 'Never done',
}

_PASS = 'PASS'
_FAILED_RESULTS = ('FAIL', 'ERROR')   # ABORTED / INCOMPLETE runs are not a completed attempt


class CalibrationRequiredError(PermissionError):
    """Raised by ``Tester.run()`` when a required calibration is not valid."""

    def __init__(self, message: str, blockers: list[dict]):
        super().__init__(message)
        self.blockers = blockers


def parse_requires(value, where: str = 'requires') -> list[str]:
    """Normalise a ``requires`` setting to a list of unique calibration ids."""
    return _parse_requires(value, where)


def _opt_number(d: dict, key: str, cid: str, integer: bool = False):
    v = d.get(key)
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
        raise ValueError(f"calibration '{cid}': {key} must be a non-negative number")
    if integer and int(v) != v:
        raise ValueError(f"calibration '{cid}': {key} must be a whole number")
    return int(v) if integer else float(v)


@dataclass
class CalibrationDef:
    id: str
    name: str
    kind: str
    dut: str
    program: str
    valid_days: float | None = None
    valid_runs: int | None = None
    lead_days: float | None = None
    lead_runs: int | None = None
    description: str = ''

    @staticmethod
    def from_dict(d: dict) -> 'CalibrationDef':
        if not isinstance(d, dict):
            raise ValueError("each calibration must be an object")
        cid = str(d.get('id') or '').strip()
        if not cid:
            raise ValueError("calibration without an 'id'")
        kind = str(d.get('kind') or 'calibration').strip().lower()
        if kind not in CALIBRATION_KINDS:
            raise ValueError(f"calibration '{cid}': invalid kind '{kind}' "
                             f"(expected one of: {', '.join(CALIBRATION_KINDS)})")
        dut = str(d.get('dut') or '').strip()
        program = str(d.get('program') or '').strip()
        if not dut or not program:
            raise ValueError(f"calibration '{cid}': 'dut' and 'program' name the program that performs it")
        c = CalibrationDef(
            id=cid, name=str(d.get('name') or cid), kind=kind, dut=dut, program=program,
            valid_days=_opt_number(d, 'valid_days', cid),
            valid_runs=_opt_number(d, 'valid_runs', cid, integer=True),
            lead_days=_opt_number(d, 'lead_days', cid),
            lead_runs=_opt_number(d, 'lead_runs', cid, integer=True),
            description=str(d.get('description') or ''),
        )
        if c.valid_days is None and c.valid_runs is None:
            raise ValueError(f"calibration '{cid}': set valid_days and/or valid_runs")
        return c


def parse_calibrations(doc: dict | None) -> list[CalibrationDef]:
    """Read the top-level ``calibrations`` list of a duts.json document."""
    items = (doc or {}).get('calibrations') or []
    if not isinstance(items, list):
        raise ValueError("'calibrations' must be a list")
    defs, seen = [], set()
    for item in items:
        c = CalibrationDef.from_dict(item)
        if c.id in seen:
            raise ValueError(f"duplicate calibration id '{c.id}'")
        seen.add(c.id)
        defs.append(c)
    return defs


@dataclass
class CalibrationStatus:
    id: str
    name: str
    kind: str
    dut: str
    program: str
    state: str = STATE_UNKNOWN
    last_pass_run_id: int | None = None
    last_pass_at: str = ''
    last_pass_operator: str = ''
    last_run_id: int | None = None
    last_result: str = ''
    runs_since: int = 0
    valid_until: str = ''
    days_remaining: float | None = None   # days until expiry (negative once expired)
    runs_remaining: int | None = None
    valid_days: float | None = None
    valid_runs: int | None = None
    reason: str = ''

    @property
    def valid(self) -> bool:
        return self.state in VALID_STATES

    def summary(self) -> str:
        """One line for run metadata, logs and reports."""
        parts = [STATE_LABELS.get(self.state, self.state)]
        if self.last_pass_run_id:
            parts.append(f"run #{self.last_pass_run_id} passed {self.last_pass_at[:16]}")
        if self.valid_until:
            parts.append(f"valid until {self.valid_until[:16]}")
        if self.days_remaining is not None and self.days_remaining >= 0:
            parts.append(f"{self.days_remaining:.1f} days left")
        if self.runs_remaining is not None:
            parts.append(f"{self.runs_remaining} runs left")
        return ' · '.join(parts)

    def to_dict(self) -> dict:
        d = asdict(self)
        d['valid'] = self.valid
        d['state_label'] = STATE_LABELS.get(self.state, self.state)
        d['kind_label'] = run_kind_label(self.kind)
        d['summary'] = self.summary()
        return d


def _parse_dt(value) -> datetime | None:
    if not value or value == 'None':
        return None
    s = str(value)
    for fmt in ('%Y-%m-%d %H:%M:%S.%f', '%Y-%m-%d %H:%M:%S'):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def _result_name(value) -> str:
    s = str(value or '')
    return s.rsplit('.', 1)[-1].upper()


def evaluate(defn: CalibrationDef, runs: list[dict], count_runs_since: Callable[[str], int],
             now: datetime) -> CalibrationStatus:
    """Validity of *defn* from its program's runs on this station (newest first).

    ``count_runs_since(start)`` returns the number of production runs on this
    station that started after *start* (a DB date string).
    """
    st = CalibrationStatus(id=defn.id, name=defn.name, kind=defn.kind, dut=defn.dut, program=defn.program,
                           valid_days=defn.valid_days, valid_runs=defn.valid_runs)
    completed = [r for r in runs if _result_name(r.get('result')) in (_PASS, *_FAILED_RESULTS)
                 and _parse_dt(r.get('end_date'))]
    if completed:
        st.last_run_id = completed[0].get('run_id')
        st.last_result = _result_name(completed[0].get('result'))
    last_pass = next((r for r in completed if _result_name(r.get('result')) == _PASS), None)

    if last_pass is None:
        if completed:
            st.state = STATE_FAILED
            st.reason = f"{defn.name} failed (run #{st.last_run_id}) and has not passed since"
        else:
            st.state = STATE_UNKNOWN
            st.reason = f"{defn.name} has never passed on this station"
        return st

    passed_at = _parse_dt(last_pass.get('end_date'))
    st.last_pass_run_id = last_pass.get('run_id')
    st.last_pass_at = passed_at.strftime('%Y-%m-%d %H:%M:%S')
    st.last_pass_operator = str(last_pass.get('operator') or '')
    st.runs_since = int(count_runs_since(str(last_pass.get('end_date'))) or 0)

    expired, due_soon = [], False
    if defn.valid_days is not None:
        until = passed_at + timedelta(days=defn.valid_days)
        st.valid_until = until.strftime('%Y-%m-%d %H:%M:%S')
        st.days_remaining = round((until - now).total_seconds() / 86400.0, 2)
        if now >= until:
            expired.append(f"expired on {st.valid_until[:16]}")
        elif defn.lead_days and now >= until - timedelta(days=defn.lead_days):
            due_soon = True
    if defn.valid_runs is not None:
        st.runs_remaining = max(0, defn.valid_runs - st.runs_since)
        if st.runs_remaining <= 0:
            expired.append(f"used for {st.runs_since} of {defn.valid_runs} runs")
        elif defn.lead_runs and st.runs_remaining <= defn.lead_runs:
            due_soon = True

    if st.last_result in _FAILED_RESULTS and st.last_run_id != st.last_pass_run_id:
        st.state = STATE_FAILED
        st.reason = f"{defn.name} failed (run #{st.last_run_id}) after its last pass"
    elif expired:
        st.state = STATE_EXPIRED
        st.reason = f"{defn.name} " + ' and '.join(expired)
    elif due_soon:
        st.state = STATE_DUE_SOON
        st.reason = f"{defn.name} is due soon"
    else:
        st.state = STATE_OK
    return st


def required_calibrations(program) -> list[str]:
    """Calibration ids a program needs for this run, in declaration order.

    Program ``requires`` always count; a suite's count when at least one of its
    test cases is selected; a test case's count when it is selected.
    """
    out: list[str] = []

    def add(ids: Iterable[str]):
        for i in ids or []:
            if i not in out:
                out.append(i)

    add(getattr(program, 'requires', []))
    for ts in getattr(program, 'testsuites', []):
        selected = [tc for tc in ts.testcases if not tc.config.skip]
        if selected:
            add(getattr(ts, 'requires', []))
        for tc in selected:
            add(getattr(tc.config, 'requires', []))
    return out


@dataclass
class CalibrationResults:
    """Results of the last passing run of one calibration, as recorded test results."""
    id: str
    run_id: int | None
    passed_at: str
    state: str
    results: list = field(default_factory=list)   # TestResult objects

    def _match(self, name: str, suite: str | None):
        hits = [r for r in self.results
                if r.name == name and (suite is None or r.suite == suite)
                and getattr(r, 'role', 'testcase') == 'testcase']
        if not hits:
            raise KeyError(f"calibration '{self.id}' has no result '{name}'"
                           + (f" in suite '{suite}'" if suite else ''))
        if len(hits) > 1 and suite is None:
            raise KeyError(f"calibration '{self.id}' has several results named '{name}'; pass suite=")
        return hits[0]

    def result(self, name: str, suite: str | None = None):
        """The ``TestResult`` object named *name* (optionally in *suite*)."""
        return self._match(name, suite)

    def value(self, name: str, suite: str | None = None, default=KeyError):
        """The measured value of test *name*; *default* if absent (raises KeyError if not given)."""
        try:
            return self._match(name, suite).value
        except KeyError:
            if default is KeyError:
                raise
            return default

    def values(self) -> dict:
        """``{"Suite/Test": value}`` for every test case result."""
        return {f"{r.suite}/{r.name}": r.value for r in self.results
                if getattr(r, 'role', 'testcase') == 'testcase'}

    def to_dict(self) -> dict:
        return {
            'id': self.id, 'run_id': self.run_id, 'passed_at': self.passed_at, 'state': self.state,
            'results': [{'suite': r.suite, 'name': r.name, 'value': _jsonable(r.value),
                         'unit': getattr(r, 'unit', ''), 'result': str(r.result)}
                        for r in self.results if getattr(r, 'role', 'testcase') == 'testcase'],
        }


def _jsonable(v):
    try:
        std_json.dumps(v)
        return v
    except (TypeError, ValueError):
        return str(v)

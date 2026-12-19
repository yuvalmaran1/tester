import copy
from typing import List
from importlib import import_module, reload
from .TestResult import TestResult
from .TestCase import TestCase
from .TestConfig import TestConfig, parse_retry, _parse_requires
from .TestSuite import TestSuite

# What a program is for. Production runs test units; the others are station
# maintenance activities, recorded with their kind so they can be told apart.
RUN_KINDS = ('production', 'calibration', 'self_test', 'verification')
DEFAULT_RUN_KIND = 'production'
RUN_KIND_LABELS = {
    'production': 'Production',
    'calibration': 'Calibration',
    'self_test': 'Self-test',
    'verification': 'Verification',
}


def run_kind_label(kind) -> str:
    kind = kind or DEFAULT_RUN_KIND
    return RUN_KIND_LABELS.get(kind, str(kind))


def parse_run_kind(value) -> str:
    """Normalise a program/run ``kind``; missing or empty means production."""
    if value is None or value == '':
        return DEFAULT_RUN_KIND
    kind = str(value).strip().lower()
    if kind not in RUN_KINDS:
        raise ValueError(f"invalid program kind '{value}' (expected one of: {', '.join(RUN_KINDS)})")
    return kind


class TestProgram:
    def __init__(self) -> None:
        self.name = "untitled"
        self.description = ""
        self.eval: TestResult.TestEval = TestResult.TestEval.UNKNOWN
        self.testsuites: List[TestSuite] = []
        self.attr = {}
        self.attr_schema = {}
        self.sn_generator = None       # StringTestCase instance, or None for manual UI input
        self.default_serial_number = ''  # pre-filled value when program is selected
        self.admin_only = False          # only operators with the admin role may select/run it
        self.kind = DEFAULT_RUN_KIND     # production | calibration | self_test | verification
        self.require_serial_number = None  # None = default for the kind (production only)
        self.requires = []               # calibration ids this program always needs
        self.retry = 0                   # extra attempts of the whole program after a FAIL/ERROR
        self.retry_delay = 0.0

    @property
    def is_maintenance(self) -> bool:
        return self.kind != DEFAULT_RUN_KIND

    @property
    def needs_serial_input(self) -> bool:
        """True when the operator must type a serial number before running.

        Production programs ask for one unless an ``sn_generator`` supplies it;
        maintenance programs (calibration, self-test, verification) do not,
        unless the program sets ``require_serial_number: true``.
        """
        if self.sn_generator is not None:
            return False
        if self.require_serial_number is not None:
            return self.require_serial_number
        return not self.is_maintenance

    @staticmethod
    def from_dict(d, test_suits: List[TestSuite], assets=None, debug_reload: bool = False):
        p = TestProgram()
        p.name = d.get('name', p.name)
        p.description = d.get('description', p.description)
        p.attr = d.get('attr', {})
        p.attr_schema = d.get('attr_schema', {"type": "object", "properties": {}})
        p.default_serial_number = d.get('default_serial_number', '')
        p.admin_only = bool(d.get('admin_only', False))
        p.kind = parse_run_kind(d.get('kind'))
        if d.get('require_serial_number') is not None:
            p.require_serial_number = bool(d.get('require_serial_number'))
        p.retry = parse_retry(d.get('retry', 0))
        p.retry_delay = float(d.get('retry_delay', 0.0))
        p.requires = _parse_requires(d.get('requires'), f"program '{p.name}'")

        sn_spec = d.get('sn_generator')
        if sn_spec:
            mod = import_module(sn_spec['module'])
            if debug_reload:
                mod = reload(mod)
            cls = getattr(mod, sn_spec['test'])
            cfg = TestConfig.from_dict({'name': sn_spec.get('name', 'SN Generator'), 'attr': sn_spec.get('attr', {})})
            p.sn_generator = cls(cfg, assets or {}, '')


        for ts_item in d.get('testsuites', []):
            # Support both string format (backwards compatible) and object format (new)
            if isinstance(ts_item, str):
                # Backwards compatible: just the testsuite name
                ts_name = ts_item
                ts_attr = {}
                custom_name = None
            else:
                # Object format: support both old and new formats
                # Old format: 'name' for testsuite selection
                # New format: 'testsuite' for selection, 'name' for custom display
                if 'testsuite' in ts_item:
                    # New format
                    ts_name = ts_item.get('testsuite')
                    custom_name = ts_item.get('name')  # Optional custom display name
                else:
                    # Old format (backwards compatible)
                    ts_name = ts_item.get('name')
                    custom_name = None
                ts_attr = ts_item.get('attr', {})

            ts_names = [t for t in test_suits if t.name == ts_name]
            if len(ts_names) == 0:
                raise ValueError(f"Test suite {ts_name} not found")

            # Get the number of repetitions (default to 1 if not specified)
            reps = ts_item.get('reps', 1) if isinstance(ts_item, dict) else 1

            # Create a testsuite for each repetition
            for rep_num in range(1, reps + 1):
                ts = copy.deepcopy(next(iter(ts_names)))

                # Determine the final testsuite name
                if custom_name:
                    if reps > 1:
                        # Append rep number to custom name if there are multiple reps
                        final_name = f"{custom_name} Rep#{rep_num}"
                    else:
                        final_name = custom_name
                else:
                    if reps > 1:
                        # Append rep number to original testsuite name
                        final_name = f"{ts.name} Rep#{rep_num}"
                    else:
                        final_name = ts.name

                # A program's suite entry may override the suite's retry settings
                if isinstance(ts_item, dict):
                    ts.retry = parse_retry(ts_item.get('retry', ts.retry))
                    ts.retry_delay = float(ts_item.get('retry_delay', ts.retry_delay))

                # Set the testsuite name
                ts.name = final_name
                # Update all test case results to use the final suite name
                if ts.setup:
                    ts.setup.suite = final_name
                    ts.setup.result.suite = final_name
                if ts.cleanup:
                    ts.cleanup.suite = final_name
                    ts.cleanup.result.suite = final_name
                for tc in ts.testcases:
                    tc.suite = final_name
                    tc.result.suite = final_name

                # Merge program attr, testsuite attr, and new ts_attr
                # Most specific wins (rightmost in |): ts_attr > ts.attr > p.attr
                ts.attr = p.attr | ts.attr | ts_attr

                if ts.setup:
                    # Program context wins: ts_attr > p.attr > ts.attr > setup defaults
                    ts.setup.config.attr = ts.setup.config.attr | ts.attr | p.attr | ts_attr

                if ts.cleanup:
                    # Program context wins: ts_attr > p.attr > ts.attr > cleanup defaults
                    ts.cleanup.config.attr = ts.cleanup.config.attr | ts.attr | p.attr | ts_attr

                for tc in ts.testcases:
                    # Program context wins: ts_attr > p.attr > ts.attr > testcase defaults
                    tc.config.attr = tc.config.attr | ts.attr | p.attr | ts_attr
                p.testsuites.append(ts)
        return p

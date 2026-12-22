from typing import List
from importlib import import_module, reload
from .TestCase import TestCase
from .TestResult import TestResult
from .TestConfig import TestConfig, parse_retry, _parse_requires

class TestSuite:
    def __init__(self) -> None:
        self.name = "untitled"
        self.eval: TestResult.TestEval = TestResult.TestEval.UNKNOWN
        self.testcases: List[TestCase] = []
        self.setup: TestCase = None
        self.cleanup: TestCase = None
        self.attr = {}
        self.retry = 0          # extra attempts of the whole suite after a FAIL/ERROR
        self.retry_delay = 0.0
        self.requires = []      # calibration ids needed when any of its test cases is selected

    def append_test(self, test: TestCase):
        self.testcases.append(test)

    @staticmethod
    def from_dict(d, assets: dict, debug_reload: bool = False):
        s = TestSuite()
        s.name = d.get('name', s.name)
        s.attr = d.get('attr', {})
        s.retry = parse_retry(d.get('retry', 0))
        s.retry_delay = float(d.get('retry_delay', 0.0))
        s.requires = _parse_requires(d.get('requires'), f"suite '{s.name}'")

        mod = import_module(d.get('module'))
        if debug_reload:
            mod = reload(mod)

        setup_name = d.get('setup', None)
        if setup_name:
            setup_test = getattr(mod, setup_name)
            setup_d = { 'name':  f"Setup" }
            setup_cfg = TestConfig.from_dict(setup_d)
            setup_cfg.attr = s.attr | setup_cfg.attr
            s.setup = setup_test(setup_cfg, assets, s.name)
            s.setup.set_role('setup')

        cleanup_name = d.get('cleanup', None)
        if cleanup_name:
            cleanup_test = getattr(mod, cleanup_name)
            cleanup_d = { 'name':  f"Cleanup" }
            cleanup_cfg = TestConfig.from_dict(cleanup_d)
            cleanup_cfg.attr = s.attr | cleanup_cfg.attr
            s.cleanup = cleanup_test(cleanup_cfg, assets, s.name)
            s.cleanup.set_role('cleanup')

        for tc_d in d.get('testcases', []):
            tc_mod = import_module(tc_d.get('module',d.get('module')))
            if debug_reload:
                tc_mod = reload(tc_mod)
            tc = getattr(tc_mod, tc_d.get('test'))
            if d.get('decimals') is not None and 'decimals' not in tc_d:
                tc_d = {**tc_d, 'decimals': d['decimals']}       # suite default
            if d.get('x_decimals') is not None and 'x_decimals' not in tc_d:
                tc_d = {**tc_d, 'x_decimals': d['x_decimals']}
            tc_cfg = TestConfig.from_dict(tc_d)
            tc_cfg.attr = s.attr | tc_cfg.attr
            s.testcases.append(tc(tc_cfg, assets, s.name))

        return s
    
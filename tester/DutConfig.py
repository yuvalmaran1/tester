"""Support for the DUT editor: load, validate and save duts.json, and discover test classes."""
import ast
import copy
import hashlib
import inspect
import json as std_json
import os
import pathlib
from importlib import import_module
from numbers import Number

import pyjson5 as json

from .StationConfig import write_json_file
from .TestCase import TestCase
from .TestProgram import RUN_KINDS
from .Calibration import CalibrationDef
from .TestConfig import parse_decimals
from .Maintenance import parse_maintenance_categories
from .ReferenceUnits import ReferenceUnit
from .StationHealth import parse_downtime_reasons

# Marks a suite that is stored in its own file (a ``{"path": ...}`` entry in duts.json)
FILE_KEY = '_file'

SCHEMA_DIR = pathlib.Path(__file__).parent / 'schemas'


def get_duts_schema() -> dict:
    """Return the JSON Schema dictionary for duts.json."""
    return std_json.loads((SCHEMA_DIR / 'duts.schema.json').read_text(encoding='utf-8'))


def get_suite_schema() -> dict:
    """Return the JSON Schema dictionary for external test suite JSON files."""
    return std_json.loads((SCHEMA_DIR / 'suite.schema.json').read_text(encoding='utf-8'))

# Framework base classes and the result type their test cases produce
RESULT_TYPE_BASES = {
    'NumericTestCase': 'numeric',
    'StringTestCase': 'string',
    'BoolTestCase': 'bool',
    'PassFailTestCase': 'passfail',
    'Numeric2dTestCase': 'numeric2d',
}
_SKIP_DIRS = {'__pycache__', 'node_modules', 'build', 'dist', 'venv', '.venv', 'env', 'site-packages'}
_MAX_SCAN_FILES = 500


def file_hash(path) -> str:
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def uses_json5(path) -> bool:
    """True when the file needs JSON5 (comments, trailing commas…) — that formatting is lost on save."""
    try:
        std_json.loads(pathlib.Path(path).read_text(encoding='utf-8-sig'))
        return False
    except ValueError:
        return True


def load_dut_config(duts_file) -> dict:
    """Read duts.json, inlining suites stored in external files (marked with ``_file``)."""
    with open(duts_file, 'r', encoding='utf-8-sig') as f:
        data = json.load(f)
    for dut in data.get('duts', []):
        suites = []
        for ts in dut.get('testsuites', []):
            if isinstance(ts, dict) and ts.get('path'):
                with open(ts['path'], 'r', encoding='utf-8-sig') as f:
                    inline = json.load(f)
                inline[FILE_KEY] = ts['path']
                suites.append(inline)
            else:
                suites.append(ts)
        dut['testsuites'] = suites
    return data


def split_external_suites(data: dict):
    """Return (duts.json content, {path: suite}) — external suites become ``{"path": ...}`` entries again."""
    data = copy.deepcopy(data)
    files = {}
    for dut in data.get('duts', []):
        for i, ts in enumerate(dut.get('testsuites', [])):
            if isinstance(ts, dict) and ts.get(FILE_KEY):
                path = ts.pop(FILE_KEY)
                files[path] = ts
                dut['testsuites'][i] = {'path': path}
    return data, files


def write_dut_config(duts_file, data: dict) -> list:
    """Write duts.json and any external suite files. Returns [(path, backup_path_or_None)].

    On failure every file already written is restored before the exception propagates.
    """
    main, files = split_external_suites(data)
    written = []
    try:
        for path, suite in files.items():
            written.append((str(path), write_json_file(path, suite)))
        written.append((str(duts_file), write_json_file(duts_file, main)))
    except BaseException:
        restore_backups(written)
        raise
    return written


def restore_backups(written: list):
    for path, backup in reversed(written):
        if backup:
            pathlib.Path(path).write_bytes(pathlib.Path(backup).read_bytes())


# ── Validation ────────────────────────────────────────────────────────────────

def _suite_ref_name(ref):
    if isinstance(ref, str):
        return ref
    if isinstance(ref, dict):
        return ref.get('testsuite', ref.get('name'))
    return None


def _check_retry(obj, path, errors):
    retry = obj.get('retry', 0)
    if retry is not None and (isinstance(retry, bool) or not isinstance(retry, int) or retry < 0):
        errors.append({'path': path, 'message': f"retry must be a non-negative integer, got {retry!r}"})
    delay = obj.get('retry_delay', 0)
    if delay is not None and (isinstance(delay, bool) or not isinstance(delay, Number) or delay < 0):
        errors.append({'path': path, 'message': f"retry_delay must be a non-negative number, got {delay!r}"})


def _check_decimals(obj, path, errors):
    for key in ('decimals', 'x_decimals'):
        try:
            parse_decimals(obj.get(key), key)
        except ValueError as e:
            errors.append({'path': path, 'message': str(e)})


def _check_class(module, name, path, label, errors, testcase=True):
    if not module:
        errors.append({'path': path, 'message': f"{label}: no module specified"})
        return
    try:
        mod = import_module(module)
    except Exception as e:
        errors.append({'path': path, 'message': f"{label}: cannot import module '{module}': {type(e).__name__}: {e}"})
        return
    cls = getattr(mod, name, None)
    if cls is None:
        errors.append({'path': path, 'message': f"{label}: class '{name}' not found in module '{module}'"})
    elif testcase and not (inspect.isclass(cls) and issubclass(cls, TestCase)):
        errors.append({'path': path, 'message': f"{label}: '{module}.{name}' is not a TestCase"})


def _check_name(obj, path, kind, seen, errors):
    name = str(obj.get('name', '') or '').strip()
    if not name:
        errors.append({'path': path, 'message': f"{kind} name is empty"})
    elif name in seen:
        errors.append({'path': path, 'message': f"Duplicate {kind.lower()} name '{name}'"})
    seen.add(name)
    return name


def _check_requires(obj, path, label, cal_ids, errors):
    req = obj.get('requires')
    if req is None:
        return
    if isinstance(req, str):
        req = [req]
    if not isinstance(req, list) or not all(isinstance(r, str) and r.strip() for r in req):
        errors.append({'path': path + ['requires'], 'message': f"{label}: requires must be a list of calibration ids"})
        return
    for r in req:
        if r.strip() not in cal_ids:
            errors.append({'path': path + ['requires'],
                           'message': f"{label} requires unknown calibration '{r}'"})


def _check_calibrations(data, errors) -> set:
    """Validate the top-level ``calibrations`` list; returns the declared ids."""
    items = data.get('calibrations')
    if items is None:
        return set()
    if not isinstance(items, list):
        errors.append({'path': ['calibrations'], 'message': "calibrations must be a list"})
        return set()
    progs = {}
    for dut in data.get('duts', []):
        for prog in dut.get('programs', []) or []:
            progs[(dut.get('name'), prog.get('name'))] = prog
    ids = set()
    for ci, item in enumerate(items):
        cp = ['calibrations', ci]
        try:
            c = CalibrationDef.from_dict(item)
        except ValueError as e:
            errors.append({'path': cp, 'message': str(e)})
            if isinstance(item, dict) and item.get('id'):
                ids.add(str(item['id']).strip())
            continue
        if c.id in ids:
            errors.append({'path': cp, 'message': f"Duplicate calibration id '{c.id}'"})
        ids.add(c.id)
        prog = progs.get((c.dut, c.program))
        if prog is None:
            errors.append({'path': cp, 'message': f"Calibration '{c.id}': program '{c.program}' "
                                                  f"not found in DUT '{c.dut}'"})
        elif (prog.get('kind') or 'production') != c.kind:
            errors.append({'path': cp, 'message': f"Calibration '{c.id}' is a {c.kind} but program "
                                                  f"'{c.program}' has kind '{prog.get('kind') or 'production'}'"})
    return ids


def _check_reference_units(data, errors) -> None:
    """Validate the top-level ``reference_units`` list against the declared DUTs and tests."""
    items = data.get('reference_units')
    if items is None:
        return
    if not isinstance(items, list):
        errors.append({'path': ['reference_units'], 'message': "reference_units must be a list"})
        return
    duts = {d.get('name'): d for d in data.get('duts', []) if isinstance(d, dict)}
    seen = set()
    for ui, item in enumerate(items):
        up = ['reference_units', ui]
        try:
            u = ReferenceUnit.from_dict(item)
        except ValueError as e:
            errors.append({'path': up, 'message': str(e)})
            continue
        if (u.dut, u.serial_number) in seen:
            errors.append({'path': up, 'message': f"Reference unit '{u.serial_number}' is declared twice "
                                                  f"for DUT '{u.dut}'"})
        seen.add((u.dut, u.serial_number))
        dut = duts.get(u.dut)
        if dut is None:
            errors.append({'path': up, 'message': f"Reference unit '{u.serial_number}': unknown DUT '{u.dut}'"})
            continue
        tests = {(ts.get('name'), tc.get('name')) for ts in dut.get('testsuites', []) or []
                 for tc in ts.get('testcases', []) or []}
        for ri, r in enumerate(u.references):
            if not any(r.matches(s, t) for s, t in tests):
                where = f"suite '{r.suite}', " if r.suite else ''
                errors.append({'path': up + ['references', ri],
                               'message': f"Reference unit '{u.serial_number}': no test {where}'{r.test}' "
                                          f"in DUT '{u.dut}'"})


def validate_dut_config(data) -> list:
    """Check a duts.json structure; returns [{'path': [...], 'message': str}] (empty when valid).

    ``path`` addresses the offending item, e.g. ``['duts', 0, 'testsuites', 2, 'testcases', 1]``.
    Every module/class referenced is imported, so a returned empty list means the
    configuration will load.
    """
    errors = []
    if not isinstance(data, dict) or not isinstance(data.get('duts'), list) or not data['duts']:
        return [{'path': [], 'message': 'The configuration must contain at least one DUT'}]
    cal_ids = _check_calibrations(data, errors)
    _check_reference_units(data, errors)
    try:
        parse_downtime_reasons(data)
    except ValueError as e:
        errors.append({'path': ['downtime_reasons'], 'message': str(e)})
    try:
        parse_maintenance_categories(data)
    except ValueError as e:
        errors.append({'path': ['maintenance_categories'], 'message': str(e)})
    dut_names = set()
    for di, dut in enumerate(data['duts']):
        p = ['duts', di]
        _check_name(dut, p, 'DUT', dut_names, errors)
        for hook in ('setup', 'cleanup'):
            if dut.get(hook):
                _check_class(dut.get('module'), dut[hook], p, f"DUT {hook}", errors)

        suite_names = set()
        for si, ts in enumerate(dut.get('testsuites', [])):
            sp = p + ['testsuites', si]
            sname = _check_name(ts, sp, 'Suite', suite_names, errors)
            if not ts.get('module'):
                errors.append({'path': sp, 'message': f"Suite '{sname}': module is required"})
            for hook in ('setup', 'cleanup'):
                if ts.get(hook):
                    _check_class(ts.get('module'), ts[hook], sp, f"Suite '{sname}' {hook}", errors)
            _check_retry(ts, sp, errors)
            _check_decimals(ts, sp, errors)
            _check_requires(ts, sp, f"Suite '{sname}'", cal_ids, errors)
            for ti, tc in enumerate(ts.get('testcases', [])):
                tp = sp + ['testcases', ti]
                tname = str(tc.get('name', '') or '').strip()
                if not tname:
                    errors.append({'path': tp, 'message': "Test case name is empty"})
                if not tc.get('test'):
                    errors.append({'path': tp, 'message': f"Test case '{tname}': test class is required"})
                else:
                    _check_class(tc.get('module') or ts.get('module'), tc['test'], tp,
                                 f"Test case '{tname}'", errors)
                tol = tc.get('tolerance') or {}
                lo, hi = tol.get('min'), tol.get('max')
                if isinstance(lo, Number) and isinstance(hi, Number) and lo > hi:
                    errors.append({'path': tp, 'message': f"Test case '{tname}': min is greater than max"})
                _check_retry(tc, tp, errors)
                _check_decimals(tc, tp, errors)
                _check_requires(tc, tp, f"Test case '{tname}'", cal_ids, errors)

        programs = dut.get('programs', [])
        if not programs:
            errors.append({'path': p, 'message': f"DUT '{dut.get('name', '')}' has no programs"})
        prog_names = set()
        for pi, prog in enumerate(programs):
            pp = p + ['programs', pi]
            pname = _check_name(prog, pp, 'Program', prog_names, errors)
            kind = prog.get('kind')
            if kind not in (None, '') and kind not in RUN_KINDS:
                errors.append({'path': pp + ['kind'],
                               'message': f"Program '{pname}': invalid kind '{kind}' "
                                          f"(expected one of: {', '.join(RUN_KINDS)})"})
            rsn = prog.get('require_serial_number')
            if rsn is not None and not isinstance(rsn, bool):
                errors.append({'path': pp + ['require_serial_number'],
                               'message': f"Program '{pname}': require_serial_number must be true or false"})
            sn = prog.get('sn_generator')
            if sn:
                _check_class(sn.get('module'), sn.get('test'), pp + ['sn_generator'],
                             f"Program '{pname}' SN generator", errors)
            _check_retry(prog, pp, errors)
            _check_requires(prog, pp, f"Program '{pname}'", cal_ids, errors)
            for ri, ref in enumerate(prog.get('testsuites', [])):
                rp = pp + ['testsuites', ri]
                target = _suite_ref_name(ref)
                if target not in suite_names:
                    errors.append({'path': rp, 'message': f"Program '{pname}' references unknown suite '{target}'"})
                if isinstance(ref, dict):
                    reps = ref.get('reps', 1)
                    if isinstance(reps, bool) or not isinstance(reps, int) or reps < 1:
                        errors.append({'path': rp, 'message': f"reps must be a positive integer, got {reps!r}"})
                    _check_retry(ref, rp, errors)
    return errors


# ── Test class discovery ──────────────────────────────────────────────────────

def result_type_of(cls) -> str:
    try:
        attr = getattr(cls, 'result_class')
        rc = attr.fget(None) if isinstance(attr, property) else attr(None)
        rt = getattr(rc, 'result_type', None)
    except Exception:
        rt = None
    if rt == 'none':
        return 'passfail'
    return rt or 'custom'


def referenced_modules(data) -> dict:
    """{module: {class names}} for every class referenced by a duts.json structure."""
    refs = {}

    def add(module, name):
        if module and name:
            refs.setdefault(module, set()).add(name)

    for dut in (data or {}).get('duts', []):
        for hook in ('setup', 'cleanup'):
            add(dut.get('module'), dut.get(hook))
        for ts in dut.get('testsuites', []):
            if not isinstance(ts, dict):
                continue
            for hook in ('setup', 'cleanup'):
                add(ts.get('module'), ts.get(hook))
            for tc in ts.get('testcases', []):
                add(tc.get('module') or ts.get('module'), tc.get('test'))
        for prog in dut.get('programs', []):
            sn = prog.get('sn_generator') or {}
            add(sn.get('module'), sn.get('test'))
    return refs


def _imported_classes(module, referenced_names) -> dict:
    try:
        mod = import_module(module)
    except Exception:
        return {}
    classes = {}
    for name, obj in vars(mod).items():
        if (inspect.isclass(obj) and issubclass(obj, TestCase) and not inspect.isabstract(obj)
                and (obj.__module__ == mod.__name__ or name in referenced_names)):
            classes[name] = result_type_of(obj)
    return classes


def _scan_sources(base_dir) -> dict:
    """Find TestCase subclasses in .py files below ``base_dir`` without importing them.

    Importing arbitrary files could run their module-level code (e.g. start a tester),
    so unreferenced modules are inspected with ``ast`` only.
    """
    base_dir = pathlib.Path(base_dir)
    parsed = {}  # module -> {class: (base names, defines _execute)}
    count = 0
    for root, dirs, files in os.walk(base_dir):
        dirs[:] = [d for d in dirs if not d.startswith('.') and d not in _SKIP_DIRS]
        for fn in files:
            if not fn.endswith('.py') or fn == '__init__.py':
                continue
            count += 1
            if count > _MAX_SCAN_FILES:
                break
            rel = pathlib.Path(root, fn).relative_to(base_dir).with_suffix('')
            if not all(part.isidentifier() for part in rel.parts):
                continue
            try:
                tree = ast.parse(pathlib.Path(root, fn).read_text(encoding='utf-8-sig'))
            except Exception:
                continue
            classes = {}
            for node in tree.body:
                if isinstance(node, ast.ClassDef):
                    bases = [b.id if isinstance(b, ast.Name) else b.attr if isinstance(b, ast.Attribute) else None
                             for b in node.bases]
                    executes = any(isinstance(n, ast.FunctionDef) and n.name == '_execute' for n in node.body)
                    classes[node.name] = ([b for b in bases if b], executes)
            if classes:
                parsed['.'.join(rel.parts)] = classes

    # Resolve result types through (possibly cross-file) inheritance chains by class name
    types = dict(RESULT_TYPE_BASES)
    concrete = set()
    changed = True
    while changed:
        changed = False
        for classes in parsed.values():
            for name, (bases, executes) in classes.items():
                base_type = next((types[b] for b in bases if b in types), None)
                if base_type and name not in types:
                    types[name] = base_type
                    changed = True
                if base_type and name not in concrete and (executes or any(b in concrete for b in bases)):
                    concrete.add(name)
                    changed = True

    catalog = {}
    for module, classes in parsed.items():
        found = {n: types[n] for n in classes if n in concrete and n not in RESULT_TYPE_BASES}
        if found:
            catalog[module] = found
    return catalog


def discover_test_classes(base_dir, data=None) -> dict:
    """{module: {class: result_type}} of test classes usable in duts.json.

    Modules referenced by the configuration are imported and inspected exactly; other
    ``.py`` files below ``base_dir`` (the duts.json folder) are found by static analysis,
    with module names relative to that folder.
    """
    catalog = {}
    for module, names in referenced_modules(data).items():
        classes = _imported_classes(module, names)
        if classes:
            catalog[module] = classes
    if base_dir:
        for module, classes in _scan_sources(base_dir).items():
            catalog.setdefault(module, classes)
    return {m: dict(sorted(c.items())) for m, c in sorted(catalog.items())}

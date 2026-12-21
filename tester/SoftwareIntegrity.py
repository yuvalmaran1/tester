"""Software integrity: is the installed tester exactly the released software?

The installer build (``tester.package``) writes ``release-manifest.json`` into the
application folder: the SHA-256 of every file of the tester application (``duts.json``,
test modules, assets, the manual, ...) and of the installed ``tester`` framework
package, plus the release version. At runtime the installed files are compared with
it:

* ``verified``    - every file matches the release.
* ``modified``    - files were changed, added or removed after installation. Runs are
  refused (an administrator may override one run, which is then INVALID). Locking the
  station cannot clear this: the reference is fixed by the build, not by the station.
* ``development`` - no release manifest (running from source).

``release_hash`` identifies the released software: two stations running the same
release report the same hash, so it is shown on every report and can be compared
across stations. The station lock only seals the per-station settings
(``station.json``); see :mod:`tester.StationLock`.
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
from typing import Any

MANIFEST_FILE = 'release-manifest.json'
STATE_VERIFIED = 'verified'
STATE_MODIFIED = 'modified'
STATE_DEVELOPMENT = 'development'
STATE_LABELS = {STATE_VERIFIED: 'Verified', STATE_MODIFIED: 'Modified', STATE_DEVELOPMENT: 'Development build'}

_EXCLUDED_DIRS = frozenset({'__pycache__', '.git', '.pytest_cache', '.mypy_cache'})
_EXCLUDED_SUFFIXES = frozenset({'.pyc', '.pyo'})
_MAX_LISTED = 15

# (path, size, mtime_ns) -> sha256, so periodic checks only re-hash changed files
_hash_cache: dict[tuple[str, int, int], str] = {}


def framework_dir() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parent


def _sha256(path: pathlib.Path) -> str:
    try:
        st = path.stat()
    except OSError:
        return ''
    key = (str(path), st.st_size, st.st_mtime_ns)
    cached = _hash_cache.get(key)
    if cached is not None:
        return cached
    h = hashlib.sha256()
    try:
        with open(path, 'rb') as f:
            for chunk in iter(lambda: f.read(65536), b''):
                h.update(chunk)
    except OSError:
        return ''
    _hash_cache[key] = h.hexdigest()
    return _hash_cache[key]


def scan(root: str | os.PathLike, skip_manifest: bool = True) -> dict[str, str]:
    """``{relative/path: sha256}`` of every file under *root* (byte-code caches excluded)."""
    root = pathlib.Path(root)
    files: dict[str, str] = {}
    if not root.is_dir():
        return files
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in _EXCLUDED_DIRS)
        for name in sorted(filenames):
            p = pathlib.Path(dirpath) / name
            if p.suffix.lower() in _EXCLUDED_SUFFIXES:
                continue
            rel = p.relative_to(root).as_posix()
            if skip_manifest and rel == MANIFEST_FILE:
                continue
            files[rel] = _sha256(p)
    return files


def release_hash(app_files: dict, fw_files: dict, version: str = '') -> str:
    raw = json.dumps({'app': app_files, 'framework': fw_files, 'version': version},
                     sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16]


def build_manifest(app_dir, *, version: str, app_id: str = '', framework_version: str = '',
                   fw_dir=None) -> dict[str, Any]:
    """Release manifest of the staged application folder (written by the installer build)."""
    app_files = scan(app_dir)
    fw_files = scan(fw_dir or framework_dir())
    return {
        'app_id': app_id, 'version': version, 'framework_version': framework_version,
        'release_hash': release_hash(app_files, fw_files, version), 'app': app_files, 'framework': fw_files,
    }


def write_manifest(app_dir, **kw) -> dict[str, Any]:
    manifest = build_manifest(app_dir, **kw)
    path = pathlib.Path(app_dir) / MANIFEST_FILE
    path.write_text(json.dumps(manifest, indent=1, sort_keys=True), encoding='utf-8')
    return manifest


def _diff(label: str, expected: dict, actual: dict) -> dict[str, list[str]]:
    return {
        'modified': [f"{label}{p}" for p in sorted(expected) if p in actual and actual[p] != expected[p]],
        'added': [f"{label}{p}" for p in sorted(actual) if p not in expected],
        'removed': [f"{label}{p}" for p in sorted(expected) if p not in actual],
    }


def check(app_dir, fw_dir=None) -> dict[str, Any]:
    """Compare the installed software with its release manifest (see module docstring)."""
    app_dir = pathlib.Path(app_dir)
    path = app_dir / MANIFEST_FILE
    if not path.is_file():
        return {'state': STATE_DEVELOPMENT, 'state_label': STATE_LABELS[STATE_DEVELOPMENT], 'version': '',
                'release_hash': '', 'changed_files': {'modified': [], 'added': [], 'removed': []},
                'deviations': [], 'reason': 'Running from source: not a released installation'}
    try:
        manifest = json.loads(path.read_text(encoding='utf-8'))
        expected_app, expected_fw = dict(manifest['app']), dict(manifest['framework'])
    except (OSError, ValueError, KeyError, TypeError):
        manifest, expected_app, expected_fw = {}, None, None
    version = str(manifest.get('version') or '')
    if expected_app is None:
        changed = {'modified': [MANIFEST_FILE], 'added': [], 'removed': []}
    else:
        a = _diff('', expected_app, scan(app_dir))
        f = _diff('framework/', expected_fw, scan(fw_dir or framework_dir()))
        changed = {k: a[k] + f[k] for k in a}
        if release_hash(expected_app, expected_fw, version) != manifest.get('release_hash'):
            changed['modified'].append(MANIFEST_FILE)
    deviations = ([f"file modified: {p}" for p in changed['modified']]
                  + [f"file added: {p}" for p in changed['added']]
                  + [f"file removed: {p}" for p in changed['removed']])
    state = STATE_MODIFIED if deviations else STATE_VERIFIED
    shown = deviations[:_MAX_LISTED] + ([f"... and {len(deviations) - _MAX_LISTED} more"]
                                        if len(deviations) > _MAX_LISTED else [])
    return {
        'state': state, 'state_label': STATE_LABELS[state], 'version': version,
        'release_hash': str(manifest.get('release_hash') or ''),
        'changed_files': changed, 'deviations': shown,
        'reason': (f"Installed software differs from release {version}: {len(deviations)} file(s) changed"
                   if deviations else f"Release {version}"),
    }

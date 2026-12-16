"""Station configuration/version locking and drift detection.

An administrator seals the station once it is configured and qualified. The seal
captures a deterministic manifest of:
  - ``duts.json`` (SHA-256)
  - ``station.json`` (SHA-256)
  - Tester version, framework version, and Python version
  - Application source files (``.py``) and assets under ``assets/`` (SHA-256)

Subsequent evaluations compare the live station against the sealed manifest and
report one of three states: ``"unlocked"``, ``"locked"``, or ``"drifted"``.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import platform
from typing import Any


_EXCLUDED_DIRS = frozenset({
    ".git",
    "__pycache__",
    ".venv",
    "venv",
    "env",
    "logs",
    ".pytest_cache",
    "node_modules",
    "dist",
    "build",
})
_EXCLUDED_SUFFIXES = frozenset({".pyc", ".pyo", ".db", ".sqlite", ".log", ".bak", ".tmp"})
_MAX_REPORTED_FILE_DIFFS = 15


def _sha256_file(path: pathlib.Path) -> str:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return ""


def _scan_app_files(app_dir: pathlib.Path) -> dict[str, str]:
    """Hash ``.py`` files and ``assets/**`` under *app_dir*, excluding runtime files."""
    if not app_dir.is_dir():
        return {}
    files: dict[str, str] = {}

    def _walk(root: pathlib.Path, include_all_exts: bool) -> None:
        if not root.is_dir():
            return
        for entry in sorted(root.iterdir(), key=lambda p: p.name.lower()):
            if entry.is_dir():
                if entry.name in _EXCLUDED_DIRS or entry.name.startswith("."):
                    continue
                _walk(entry, include_all_exts or entry.name == "assets")
            elif entry.is_file():
                suffix = entry.suffix.lower()
                if suffix in _EXCLUDED_SUFFIXES:
                    continue
                if include_all_exts or suffix == ".py":
                    rel = entry.relative_to(app_dir).as_posix()
                    files[rel] = _sha256_file(entry)

    _walk(app_dir, include_all_exts=False)
    return files


def compute_manifest(
    *,
    duts_file: str | pathlib.Path,
    station_file: str | pathlib.Path,
    tester_version: str,
    framework_version: str,
    app_dir: str | pathlib.Path | None = None,
) -> dict[str, Any]:
    """Build a deterministic fingerprint of the station's config, code, and assets."""
    duts_path = pathlib.Path(duts_file).resolve() if duts_file else None
    station_path = pathlib.Path(station_file).resolve() if station_file else None
    root_dir = pathlib.Path(app_dir).resolve() if app_dir else (duts_path.parent if duts_path else None)

    return {
        "duts_hash": _sha256_file(duts_path) if duts_path else "",
        "station_hash": _sha256_file(station_path) if station_path else "",
        "tester_version": str(tester_version or ""),
        "framework_version": str(framework_version or ""),
        "python_version": platform.python_version(),
        "files": _scan_app_files(root_dir) if root_dir else {},
    }


def manifest_hash(manifest: dict[str, Any]) -> str:
    """Short stable SHA-256 digest of a manifest dict."""
    raw = json.dumps(manifest or {}, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def diff_manifests(old_manifest: dict[str, Any] | None, new_manifest: dict[str, Any] | None) -> dict[str, Any]:
    """Compare two manifests and return exact changed configs, versions, and files."""
    old = old_manifest or {}
    new = new_manifest or {}
    deviations: list[str] = []
    changed_configs: list[str] = []
    changed_versions: list[str] = []
    modified_files: list[str] = []
    added_files: list[str] = []
    removed_files: list[str] = []

    if old.get("duts_hash", "") != new.get("duts_hash", ""):
        deviations.append("duts.json modified")
        changed_configs.append("duts.json")
    if old.get("station_hash", "") != new.get("station_hash", ""):
        deviations.append("station.json modified")
        changed_configs.append("station.json")

    for field, label in (
        ("tester_version", "tester version"),
        ("framework_version", "framework version"),
        ("python_version", "Python version"),
    ):
        old_v = old.get(field, "")
        new_v = new.get(field, "")
        if old_v != new_v:
            msg = f"{label} changed ({old_v or '—'} -> {new_v or '—'})"
            deviations.append(msg)
            changed_versions.append(msg)

    old_files: dict[str, str] = old.get("files") or {}
    new_files: dict[str, str] = new.get("files") or {}
    file_diffs: list[str] = []
    for path in sorted(set(old_files) | set(new_files)):
        if path not in old_files:
            added_files.append(path)
            file_diffs.append(f"file added: {path}")
        elif path not in new_files:
            removed_files.append(path)
            file_diffs.append(f"file removed: {path}")
        elif old_files[path] != new_files[path]:
            modified_files.append(path)
            file_diffs.append(f"file modified: {path}")

    if len(file_diffs) > _MAX_REPORTED_FILE_DIFFS:
        shown = file_diffs[:_MAX_REPORTED_FILE_DIFFS]
        shown.append(f"... and {len(file_diffs) - _MAX_REPORTED_FILE_DIFFS} more file change(s)")
        deviations.extend(shown)
    else:
        deviations.extend(file_diffs)

    return {
        "deviations": deviations,
        "changed_configs": changed_configs,
        "changed_versions": changed_versions,
        "changed_files": {
            "modified": modified_files,
            "added": added_files,
            "removed": removed_files,
        },
    }


def evaluate_lock(lock_record: dict[str, Any] | None, current_manifest: dict[str, Any]) -> dict[str, Any]:
    """Compare *current_manifest* against *lock_record* and return structured lock status."""
    if not lock_record or not lock_record.get("locked"):
        return {
            "status": "unlocked",
            "locked": False,
            "drifted": False,
            "deviations": [],
            "changed_files": {"modified": [], "added": [], "removed": []},
            "locked_by": (lock_record or {}).get("locked_by", ""),
            "locked_at": (lock_record or {}).get("locked_at", ""),
            "note": (lock_record or {}).get("note", ""),
            "manifest_hash": "",
        }

    sealed = lock_record.get("manifest") or {}
    diff = diff_manifests(sealed, current_manifest)
    deviations = diff["deviations"]
    drifted = bool(deviations)
    return {
        "status": "drifted" if drifted else "locked",
        "locked": True,
        "drifted": drifted,
        "deviations": deviations,
        "changed_files": diff["changed_files"],
        "locked_by": lock_record.get("locked_by", ""),
        "locked_at": lock_record.get("locked_at", ""),
        "note": lock_record.get("note", ""),
        "manifest_hash": manifest_hash(sealed)[:16],
    }


def diff_dicts(old: dict[str, Any] | None, new: dict[str, Any] | None) -> list[str]:
    """Return human-readable ``key: old -> new`` entries for changed top-level fields."""
    old = old or {}
    new = new or {}
    changes: list[str] = []
    for key in sorted(set(old) | set(new)):
        ov, nv = old.get(key), new.get(key)
        if ov != nv:
            changes.append(f"{key}: {ov!r} -> {nv!r}")
    return changes

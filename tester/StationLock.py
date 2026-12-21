"""Station configuration locking and drift detection.

An administrator seals the station once its per-station settings are configured and
qualified. The seal is the SHA-256 of ``station.json``; changing the settings afterwards
shows the station as ``"drifted"``. Unlock, change and lock again to qualify new
settings.

The lock deliberately does **not** cover the software (``duts.json``, test code,
assets, framework): locking whatever is installed would let a modified installation
look qualified. The software is verified against its release manifest instead, which
the station cannot re-seal (see :mod:`tester.SoftwareIntegrity`).

States: ``"unlocked"``, ``"locked"``, ``"drifted"``.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
from typing import Any


def _sha256_file(path: pathlib.Path) -> str:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return ""


def compute_manifest(*, station_file: str | pathlib.Path, **_ignored) -> dict[str, Any]:
    """The sealed fingerprint: the hash of the station's settings file."""
    station_path = pathlib.Path(station_file).resolve() if station_file else None
    return {"station_hash": _sha256_file(station_path) if station_path else ""}


def manifest_hash(manifest: dict[str, Any]) -> str:
    """Short stable SHA-256 digest of a manifest dict."""
    raw = json.dumps(manifest or {}, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def diff_manifests(old_manifest: dict[str, Any] | None, new_manifest: dict[str, Any] | None) -> dict[str, Any]:
    """Compare two manifests. Only ``station_hash`` counts, so locks sealed by older
    versions (which also stored software hashes) keep working."""
    old = old_manifest or {}
    new = new_manifest or {}
    changed = old.get("station_hash", "") != new.get("station_hash", "")
    return {
        "deviations": ["station.json modified"] if changed else [],
        "changed_configs": ["station.json"] if changed else [],
        "changed_versions": [],
        "changed_files": {"modified": [], "added": [], "removed": []},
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

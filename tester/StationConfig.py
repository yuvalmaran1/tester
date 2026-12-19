import copy
import hashlib
import json as std_json
import os
import pathlib
import tempfile
from datetime import datetime
from typing import Literal, Optional, Type

import pyjson5 as json
from pydantic import BaseModel, ConfigDict, Field, SecretBytes, SecretStr, ValidationError
from pydantic_core import to_jsonable_python


DEFAULT_MAINTENANCE_CATEGORIES = (
    'Fixture maintenance', 'Pogo pins or contacts', 'Cleaning', 'Instrument swap or repair',
    'Component service or replacement', 'Cable or adapter replacement', 'Software or configuration',
    'Calibration note', 'Downtime reason', 'Other',
)


class StationConfig(BaseModel):
    """Base class for per-station hardware configuration.

    Subclass this in your tester to define station-specific fields
    (e.g. serial port, IP address, calibration offsets).  The JSON
    file specified by TesterConfig.station_config_file is parsed and
    validated against your subclass before being passed to _init().

    Example::

        class MyStationConfig(StationConfig):
            serial_port: str = "COM1"
            ip_address: str = "192.168.1.100"

        cfg = TesterConfig(
            ...
            station_config_file="./station.json",
            station_config_class=MyStationConfig,
        )

    Unknown keys in the JSON file are ignored by default.

    Give fields a ``title``/``description`` with ``pydantic.Field`` — the web UI
    builds the Station Settings form from this model's JSON Schema. Use
    ``SecretStr`` for passwords/tokens; their values are never sent to the browser.

    ``ui_theme`` controls the web UI's initial light/dark mode for every
    station. Operators can still switch modes from the sidebar.

    ``station_id`` identifies the station in the database and reports; it
    defaults to the computer's hostname when left blank.
    """

    model_config = ConfigDict(extra='ignore')

    station_id: str = Field(
        '', title='Station ID',
        description='Unique name of this test station, recorded with every run. '
                    'Leave blank to use the computer name.')
    station_part_number: str = Field(
        '', title='Station Part Number',
        description='Hardware part number of this test station (overrides project default when set).')
    station_revision: str = Field(
        '', title='Station Revision',
        description='Hardware revision of this test station (overrides project default when set).')
    station_serial_number: str = Field(
        '', title='Station Serial Number',
        description='Serial number of this physical test station, recorded with every run.')
    demo_mode: bool = Field(
        False, title='Demo mode',
        description='Run with simulated hardware for development or demonstration. '
                    'Demo runs are marked invalid and watermarked DEMO on every report page.')
    ui_theme: Literal['light', 'dark'] = Field(
        'light', title='UI theme', description='Initial light/dark mode of the web UI')
    upstream_pg_host: str = Field(
        '', title='Upstream PostgreSQL host',
        description='Central PostgreSQL server hostname or IP for syncing runs and audit logs. Leave blank to disable.')
    upstream_pg_port: int = Field(
        5432, ge=1, le=65535, title='Upstream PostgreSQL port',
        description='TCP port of the central PostgreSQL server (default 5432).')
    upstream_pg_database: str = Field(
        '', title='Upstream PostgreSQL database',
        description='Database name on the central PostgreSQL server.')
    upstream_pg_user: str = Field(
        '', title='Upstream PostgreSQL username',
        description='Username for authenticating with the central PostgreSQL server.')
    upstream_pg_password: SecretStr = Field(
        default=SecretStr(''), title='Upstream PostgreSQL password',
        description='Password for the central PostgreSQL server (never sent back to the browser).')
    upstream_sync_interval_s: int = Field(
        300, ge=0, le=86400, title='Upstream sync interval (s)',
        description='Seconds between automatic background syncs to PostgreSQL (0 = manual sync only).')
    maintenance_categories: list[str] = Field(
        default_factory=lambda: list(DEFAULT_MAINTENANCE_CATEGORIES), title='Maintenance log categories',
        description='Categories operators pick from when adding a manual entry to the maintenance log.')


# ── station.json file handling ─────────────────────────────────────────────────

def _resolve(schema: dict, node: dict) -> dict:
    while isinstance(node, dict) and '$ref' in node:
        node = schema.get('$defs', {}).get(node['$ref'].split('/')[-1], {})
    return node


def secret_paths(cls: Type[StationConfig]) -> list:
    """Key paths of all SecretStr/SecretBytes fields, including nested models.

    ``'*'`` in a path stands for every element of a list.
    """
    schema = cls.model_json_schema()
    paths = []

    def walk(node, prefix, seen):
        node = _resolve(schema, node)
        if not isinstance(node, dict) or id(node) in seen:
            return
        if node.get('format') == 'password' or node.get('writeOnly'):
            paths.append(prefix)
            return
        seen = seen | {id(node)}
        for key in ('anyOf', 'oneOf', 'allOf'):
            for sub in node.get(key, []):
                walk(sub, prefix, seen)
        for name, sub in node.get('properties', {}).items():
            walk(sub, prefix + (name,), seen)
        if isinstance(node.get('items'), dict):
            walk(node['items'], prefix + ('*',), seen)
        if isinstance(node.get('additionalProperties'), dict):
            walk(node['additionalProperties'], prefix + ('**',), seen)

    walk(schema, (), frozenset())
    return list(dict.fromkeys(paths))


def _children(obj, key):
    if key == '*' and isinstance(obj, list):
        return list(range(len(obj)))
    if key == '**' and isinstance(obj, dict):
        return list(obj)
    if isinstance(obj, dict) and key in obj:
        return [key]
    return []


def _mask(obj, path):
    if not path:
        return '' if obj not in (None, '') else obj
    for k in _children(obj, path[0]):
        obj[k] = _mask(obj[k], path[1:])
    return obj


def _keep_secret(new, old, path):
    if not path:
        return old if new in ('', None) and old not in ('', None) else new
    for k in _children(new, path[0]):
        prev = None
        try:
            prev = old[k]
        except (KeyError, IndexError, TypeError):
            pass
        new[k] = _keep_secret(new[k], prev, path[1:])
    return new


def _reveal(obj):
    if isinstance(obj, (SecretStr, SecretBytes)):
        return obj.get_secret_value()
    if isinstance(obj, dict):
        return {k: _reveal(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_reveal(v) for v in obj]
    return obj

def load_station_file(path) -> dict:
    """Parse station.json (JSON5). Raises FileNotFoundError if it does not exist."""
    with open(path, 'r', encoding='utf-8-sig') as f:
        raw = json.load(f)
    if not isinstance(raw, dict):
        raise ValueError('top-level value must be an object')
    return raw


def station_file_hash(path) -> str:
    try:
        with open(path, 'rb') as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return ''


def station_schema(cls: Type[StationConfig]) -> dict:
    schema = cls.model_json_schema()
    # The class docstring is aimed at developers, not station admins.
    schema.pop('description', None)
    schema.pop('title', None)
    return schema


def station_form_values(cls: Type[StationConfig], raw: Optional[dict]) -> dict:
    """Values to pre-fill the settings form: field defaults overlaid with the file contents.

    Secret values are blanked and never leave the server.
    """
    values = {}
    for name, f in cls.model_fields.items():
        if not f.is_required():
            values[name] = f.get_default(call_default_factory=True)
    for name in cls.model_fields:
        if raw and name in raw:
            values[name] = copy.deepcopy(raw[name])
    values = to_jsonable_python(_reveal(values), fallback=str)
    for path in secret_paths(cls):
        values = _mask(values, path)
    return values


def merge_station_values(cls: Type[StationConfig], raw: Optional[dict], submitted: dict) -> dict:
    """Apply submitted form values on top of the existing file.

    Unknown keys in the file are preserved; a blank secret keeps its stored value.
    """
    raw = raw or {}
    merged = copy.deepcopy(raw)
    for name in cls.model_fields:
        if name in submitted:
            merged[name] = copy.deepcopy(submitted[name])
    for path in secret_paths(cls):
        merged = _keep_secret(merged, raw, path)
    return merged


def serialize_station_config(cfg: StationConfig, merged: dict) -> dict:
    data = dict(merged)
    data.update(to_jsonable_python(_reveal(cfg.model_dump())))
    return data

def write_station_file(path, data: dict) -> Optional[str]:
    """Atomically replace station.json, keeping a timestamped backup. Returns the backup path."""
    return write_json_file(path, data)


def write_json_file(path, data) -> Optional[str]:
    """Atomically replace a JSON file, keeping a timestamped backup. Returns the backup path."""
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    backup = None
    if path.exists():
        stamp = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        backup = path.with_name(f'{path.name}.{stamp}.bak')
        backup.write_bytes(path.read_bytes())
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f'.{path.name}.', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            std_json.dump(data, f, indent=4, ensure_ascii=False)
            f.write('\n')
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return str(backup) if backup else None


def validation_errors(exc: ValidationError) -> list:
    return [
        {'field': '.'.join(str(p) for p in e['loc']) or None, 'message': e['msg']}
        for e in exc.errors()
    ]

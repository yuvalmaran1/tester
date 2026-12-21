"""Manual control plugin framework for ATE instruments and drivers.

Drivers (or thin adapter classes wrapping standalone drivers) subclass
:class:`ManualControl` and mark methods with :func:`manual_reading`,
:func:`manual_action`, and optionally :func:`manual_console`.  Register
instances on a :class:`~tester.Tester.Tester` via
``self.register_manual_control(control)`` inside ``_init()``.

The framework generates JSON Schemas from Pydantic models or Python type
annotations and exposes them over the REST API and web UI.
"""
from __future__ import annotations

import copy
import dataclasses
import inspect
import re
import threading
import time
from datetime import datetime
from enum import Enum
from typing import Any, Callable, get_type_hints

from pydantic import BaseModel, ConfigDict, Field, ValidationError, create_model
from pydantic.fields import FieldInfo
from pydantic_core import PydanticUndefined, to_jsonable_python


@dataclasses.dataclass(frozen=True)
class ReadingMeta:
    label: str
    unit: str = ""
    group: str = ""
    description: str = ""
    order: int = 0
    hidden: bool = False


@dataclasses.dataclass(frozen=True)
class ActionMeta:
    label: str
    group: str = ""
    description: str = ""
    confirm: str | None = None
    danger: bool = False
    params_model: type[BaseModel] | None = None
    order: int = 0
    ui: dict[str, Any] | None = None


@dataclasses.dataclass(frozen=True)
class ConsoleMeta:
    label: str = "Raw Console"
    placeholder: str = "Enter command..."
    description: str = ""


def manual_reading(
    label: str | None = None,
    *,
    unit: str = "",
    group: str = "",
    description: str = "",
    order: int = 0,
    hidden: bool = False,
) -> Callable:
    """Mark a zero-argument method as a live telemetry/status reading."""
    def decorator(fn: Callable) -> Callable:
        fn._manual_reading = ReadingMeta(
            label=label or _humanize_name(fn.__name__),
            unit=unit,
            group=group,
            description=description or _first_doc_line(fn),
            order=order,
            hidden=hidden,
        )
        return fn
    return decorator


def manual_action(
    label: str | None = None,
    *,
    group: str = "",
    description: str = "",
    confirm: str | None = None,
    danger: bool = False,
    params_model: type[BaseModel] | None = None,
    order: int = 0,
    ui: dict[str, Any] | None = None,
) -> Callable:
    """Mark a method as an invokable manual control action.

    Parameters are validated and turned into a JSON Schema from ``params_model``
    if provided, or inferred from the method's type annotations and defaults.
    """
    def decorator(fn: Callable) -> Callable:
        fn._manual_action = ActionMeta(
            label=label or _humanize_name(fn.__name__),
            group=group,
            description=description or _first_doc_line(fn),
            confirm=confirm,
            danger=danger,
            params_model=params_model,
            order=order,
            ui=copy.deepcopy(ui) if ui is not None else None,
        )
        return fn
    return decorator


def manual_console(
    label: str = "Raw Console",
    *,
    placeholder: str = "Enter command...",
    description: str = "",
) -> Callable:
    """Mark a ``(self, command: str)`` method as an interactive raw console."""
    def decorator(fn: Callable) -> Callable:
        fn._manual_console = ConsoleMeta(
            label=label,
            placeholder=placeholder,
            description=description or _first_doc_line(fn),
        )
        return fn
    return decorator


def _humanize_name(name: str) -> str:
    return name.replace("_", " ").strip().title()


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", name).strip("-").lower()
    return slug or "control"


def _first_doc_line(fn: Callable) -> str:
    doc = inspect.getdoc(fn)
    if not doc:
        return ""
    return doc.splitlines()[0].strip()


def _inline_refs(schema: dict) -> dict:
    """Resolve local ``$defs`` / ``$ref`` entries so JSONForms renders enums and
    nested objects cleanly without external reference resolution."""
    defs = schema.get("$defs") or {}
    if not defs:
        return schema

    def walk(node: Any, seen: frozenset[str]) -> Any:
        if isinstance(node, list):
            return [walk(item, seen) for item in node]
        if not isinstance(node, dict):
            return node
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/$defs/"):
            key = ref.split("/", 2)[2]
            if key in defs and key not in seen:
                target = copy.deepcopy(defs[key])
                # Preserve sibling overrides such as title/description/default.
                merged = walk(target, seen | {key})
                if isinstance(merged, dict):
                    for k, v in node.items():
                        if k != "$ref":
                            merged[k] = walk(v, seen | {key})
                return merged
        return {
            k: walk(v, seen)
            for k, v in node.items()
            if k != "$defs"
        }

    result = walk(copy.deepcopy(schema), frozenset())
    result.pop("$defs", None)
    return result


def _simplify_nullable(schema: dict) -> dict:
    """Convert Pydantic's ``anyOf: [{type: T}, {type: null}]`` into ``{type: T}``
    so JSONForms renders a normal control for optional fields."""
    if not isinstance(schema, dict):
        return schema
    props = schema.get("properties")
    if isinstance(props, dict):
        for name, prop in list(props.items()):
            if isinstance(prop, dict) and "anyOf" in prop:
                non_null = [
                    branch for branch in prop["anyOf"]
                    if not (isinstance(branch, dict) and branch.get("type") == "null")
                ]
                if len(non_null) == 1 and isinstance(non_null[0], dict):
                    merged = dict(non_null[0])
                    for k, v in prop.items():
                        if k != "anyOf":
                            merged[k] = v
                    props[name] = merged
            _simplify_nullable(props[name])
    return schema


def _build_params_model(fn: Callable, meta: ActionMeta) -> type[BaseModel] | None:
    if meta.params_model is not None:
        return meta.params_model

    sig = inspect.signature(fn)
    try:
        hints = get_type_hints(fn, include_extras=True)
    except Exception:
        hints = {}

    fields: dict[str, Any] = {}
    for param_name, param in sig.parameters.items():
        if param_name == "self":
            continue
        if param.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
            continue
        ann = hints.get(param_name, Any)
        default = param.default
        if default is inspect.Parameter.empty:
            field_def = (ann, Field(title=_humanize_name(param_name)))
        elif isinstance(default, FieldInfo):
            if not default.title:
                default = copy.copy(default)
                default.title = _humanize_name(param_name)
            field_def = (ann, default)
        else:
            field_def = (ann, Field(default=default, title=_humanize_name(param_name)))
        fields[param_name] = field_def

    if not fields:
        return None

    model_name = f"_{fn.__name__}Params"
    return create_model(
        model_name,
        __config__=ConfigDict(extra="forbid"),
        **fields,
    )


def _model_defaults(model: type[BaseModel] | None) -> dict[str, Any]:
    if model is None:
        return {}
    defaults: dict[str, Any] = {}
    for name, field_info in model.model_fields.items():
        if field_info.default is not PydanticUndefined:
            val = field_info.default
            defaults[name] = val.value if isinstance(val, Enum) else to_jsonable_python(val)
        elif field_info.default_factory is not None:
            defaults[name] = to_jsonable_python(field_info.default_factory())
    return defaults


def _serialize_value(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Enum):
        return value.value
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {k: _serialize_value(v) for k, v in dataclasses.asdict(value).items()}
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    try:
        return to_jsonable_python(value)
    except Exception:
        return str(value)


def _format_validation_errors(exc: ValidationError) -> list[dict[str, str]]:
    out = []
    for err in exc.errors():
        loc = ".".join(str(p) for p in err.get("loc", ()))
        out.append({"field": loc, "message": err.get("msg", "Invalid value")})
    return out


class ManualControl:
    """Base class for a manually operable ATE component."""

    id: str = ""
    name: str = ""
    description: str = ""
    icon: str = "tune"
    admin_only: bool = True
    poll_interval_s: float = 2.0
    auto_poll: bool = False
    display: dict[str, Any] | None = None

    def __init__(
        self,
        *,
        id: str | None = None,
        name: str | None = None,
        description: str | None = None,
        icon: str | None = None,
        admin_only: bool | None = None,
        poll_interval_s: float | None = None,
        auto_poll: bool | None = None,
        display: dict[str, Any] | None = None,
    ) -> None:
        if id is not None:
            self.id = id
        elif not self.id:
            self.id = _slugify(type(self).__name__)

        if name is not None:
            self.name = name
        elif not self.name:
            self.name = type(self).__name__

        if description is not None:
            self.description = description
        if icon is not None:
            self.icon = icon
        if admin_only is not None:
            self.admin_only = admin_only
        if poll_interval_s is not None:
            self.poll_interval_s = poll_interval_s
        if auto_poll is not None:
            self.auto_poll = auto_poll
        if display is not None:
            self.display = copy.deepcopy(display)

        self._lock = threading.RLock()
        self._readings: dict[str, tuple[str, ReadingMeta]] = {}
        self._actions: dict[str, tuple[str, ActionMeta, type[BaseModel] | None]] = {}
        self._console: tuple[str, ConsoleMeta] | None = None
        self._discover_members()

    def _discover_members(self) -> None:
        readings: list[tuple[int, int, str, ReadingMeta]] = []
        actions: list[tuple[int, int, str, ActionMeta, type[BaseModel] | None]] = []
        seen: set[str] = set()
        seq = 0

        for cls in type(self).__mro__:
            if cls is object:
                continue
            for attr_name, attr in cls.__dict__.items():
                if attr_name in seen or not callable(attr):
                    continue
                seen.add(attr_name)
                if hasattr(attr, "_manual_reading"):
                    meta: ReadingMeta = attr._manual_reading
                    readings.append((meta.order, seq, attr_name, meta))
                    seq += 1
                if hasattr(attr, "_manual_action"):
                    ameta: ActionMeta = attr._manual_action
                    model = _build_params_model(attr, ameta)
                    actions.append((ameta.order, seq, attr_name, ameta, model))
                    seq += 1
                if hasattr(attr, "_manual_console") and self._console is None:
                    self._console = (attr_name, attr._manual_console)

        readings.sort(key=lambda item: (item[0], item[1]))
        actions.sort(key=lambda item: (item[0], item[1]))

        self._readings = {name: (name, meta) for _, _, name, meta in readings}
        self._actions = {name: (name, meta, model) for _, _, name, meta, model in actions}

    def summary(self) -> dict[str, Any]:
        """Compact metadata sent in ``state['tester']['manual_controls']``."""
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "icon": self.icon,
            "admin_only": self.admin_only,
        }

    def describe(self) -> dict[str, Any]:
        """Full component descriptor with JSON Schemas for the web UI."""
        groups: list[str] = []

        def _add_group(g: str) -> None:
            if g and g not in groups:
                groups.append(g)

        readings_desc = []
        for name, (_, meta) in self._readings.items():
            if not meta.hidden:
                _add_group(meta.group)
            readings_desc.append({
                "name": name,
                "label": meta.label,
                "unit": meta.unit,
                "group": meta.group,
                "description": meta.description,
                "hidden": meta.hidden,
            })

        actions_desc = []
        for name, (_, meta, model) in self._actions.items():
            _add_group(meta.group)
            schema = _simplify_nullable(_inline_refs(model.model_json_schema())) if model else None
            actions_desc.append({
                "name": name,
                "label": meta.label,
                "group": meta.group,
                "description": meta.description,
                "confirm": meta.confirm,
                "danger": meta.danger,
                "has_params": model is not None,
                "schema": schema,
                "defaults": _model_defaults(model),
                "ui": copy.deepcopy(meta.ui) if meta.ui is not None else None,
            })

        console_desc = None
        if self._console is not None:
            cname, cmeta = self._console
            console_desc = {
                "name": cname,
                "label": cmeta.label,
                "placeholder": cmeta.placeholder,
                "description": cmeta.description,
            }

        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "icon": self.icon,
            "admin_only": self.admin_only,
            "poll_interval_s": self.poll_interval_s,
            "auto_poll": self.auto_poll,
            "groups": groups,
            "readings": readings_desc,
            "actions": actions_desc,
            "console": console_desc,
            "display": copy.deepcopy(self.display) if self.display is not None else None,
        }

    def read_all(self, names: list[str] | None = None) -> dict[str, Any]:
        """Read all (or selected) telemetry readings, isolating per-reading errors."""
        target_names = list(self._readings.keys()) if names is None else [
            n for n in names if n in self._readings
        ]
        results: dict[str, Any] = {}
        with self._lock:
            for name in target_names:
                _, meta = self._readings[name]
                fn = getattr(self, name)
                try:
                    val = fn()
                    results[name] = {
                        "value": _serialize_value(val),
                        "unit": meta.unit,
                        "ok": True,
                    }
                except Exception as exc:
                    _count_instrument_error(self.id, exc)
                    results[name] = {
                        "value": None,
                        "unit": meta.unit,
                        "ok": False,
                        "error": str(exc),
                    }
        return {
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "readings": results,
        }

    def invoke_action(self, action_name: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Validate ``params`` and invoke ``action_name``."""
        if action_name not in self._actions:
            raise KeyError(f"Unknown action '{action_name}' on control '{self.id}'")

        _, meta, model = self._actions[action_name]
        kwargs: dict[str, Any] = {}
        if model is not None:
            try:
                validated = model.model_validate(params or {})
            except ValidationError as exc:
                return {
                    "success": False,
                    "error": "Invalid parameters",
                    "errors": _format_validation_errors(exc),
                    "duration_ms": 0,
                }
            if meta.params_model is not None:
                # If the method takes a single params_model argument, pass the model;
                # otherwise unpack fields as keyword arguments.
                sig = inspect.signature(getattr(self, action_name))
                pnames = [p for p in sig.parameters if p != "self"]
                if len(pnames) == 1 and pnames[0] not in model.model_fields:
                    kwargs = {pnames[0]: validated}
                else:
                    kwargs = {k: getattr(validated, k) for k in model.model_fields}
            else:
                kwargs = {k: getattr(validated, k) for k in model.model_fields}

        fn = getattr(self, action_name)
        t0 = time.monotonic()
        with self._lock:
            try:
                res = fn(**kwargs)
                return {
                    "success": True,
                    "result": _serialize_value(res),
                    "duration_ms": round((time.monotonic() - t0) * 1000, 1),
                }
            except Exception as exc:
                _count_instrument_error(self.id, exc)
                return {
                    "success": False,
                    "error": str(exc),
                    "duration_ms": round((time.monotonic() - t0) * 1000, 1),
                }

    def invoke_console(self, command: str) -> dict[str, Any]:
        """Invoke the component's raw console handler."""
        if self._console is None:
            raise KeyError(f"Control '{self.id}' does not expose a raw console")
        cname, _ = self._console
        fn = getattr(self, cname)
        t0 = time.monotonic()
        with self._lock:
            try:
                res = fn(command)
                return {
                    "success": True,
                    "command": command,
                    "result": _serialize_value(res),
                    "duration_ms": round((time.monotonic() - t0) * 1000, 1),
                }
            except Exception as exc:
                _count_instrument_error(self.id, exc)
                return {
                    "success": False,
                    "command": command,
                    "error": str(exc),
                    "duration_ms": round((time.monotonic() - t0) * 1000, 1),
                }

    def safe_state(self) -> None:
        """Optional hook to return the instrument to a safe state."""
        pass


def _count_instrument_error(control_id: str, exc: Exception) -> None:
    """Count a failed manual-control operation as an instrument error (station health)."""
    try:
        from .StationHealth import InstrumentError, StationHealth
        name = exc.instrument if isinstance(exc, InstrumentError) else control_id
        StationHealth().instrument_error(name, f"{type(exc).__name__}: {exc}")
    except Exception:
        pass

"""Station health indicators and downtime reasons.

Health indicators are collected locally and stored as daily rollups (table
``health_daily``, one row per station, day, metric and item):

* free disk space on the data drive and the local database size (gauges, sampled
  at start-up, after each run and whenever the snapshot is read);
* the time of the last database backup (``db_backup`` maintenance events);
* unhandled exceptions per day (run thread, test code escaping its protection,
  other threads);
* instrument communication errors per day per instrument.

Instrument errors are counted in three ways, so drivers need no framework code
to be counted:

* a driver or test raises :class:`InstrumentError` (``InstrumentError('dmm', 'timeout')``);
  when it reaches a test case the test is ERROR as usual and the error is counted;
* a :class:`~tester.ManualControl.ManualControl` reading, action or console command
  fails (counted under the control's id);
* code calls ``StationHealth().instrument_error('dmm', 'no response')`` directly.

:meth:`HealthMixin.health_snapshot` returns everything as one JSON-serialisable
dict, ready to be put in a fleet heartbeat later.

**Downtime reason.** When ``duts.json`` declares ``downtime_reasons``, the station
asks for a reason after it was down: after an unclean shutdown (the process ended
without the normal shutdown, detected with a marker file next to the database), and
when it leaves setup mode. Any logged-in operator picks a reason (optionally with a
note) or dismisses the question; the answer is an append-only ``downtime_reason``
maintenance event, synced upstream like other entries.
"""
from __future__ import annotations

import atexit
import os
import shutil
import sys
import threading
from datetime import datetime, timedelta

from .Singleton import Singleton

DOWNTIME_EVENT = 'downtime_reason'
BACKUP_EVENT = 'db_backup'

METRIC_EXCEPTIONS = 'exceptions'
METRIC_INSTRUMENT_ERRORS = 'instrument_errors'
METRIC_DISK_FREE = 'disk_free_bytes'
METRIC_DB_SIZE = 'db_size_bytes'

TRIGGER_UNCLEAN = 'unclean_shutdown'
TRIGGER_SETUP = 'setup_required'
TRIGGER_LABELS = {
    TRIGGER_UNCLEAN: 'The tester did not shut down normally',
    TRIGGER_SETUP: 'The station needed setup',
}

#: Offered when duts.json sets ``"downtime_reasons": []`` (an empty list turns the
#: question on with these defaults; no key at all keeps it off).
DEFAULT_DOWNTIME_REASONS = (
    'Power loss', 'Instrument fault', 'Fixture or cable repair', 'Software or configuration change',
    'Planned maintenance', 'Network or IT problem', 'No operator or no material', 'Other',
)

DISK_WARN_PCT = 10.0          # warn below this much free space
BACKUP_WARN_DAYS = 30         # warn when the last backup is older (SQLite stations)
HISTORY_DAYS = 7


class InstrumentError(Exception):
    """An instrument did not respond or answered wrongly; counted per instrument per day.

    Raise it from instrument drivers (``raise InstrumentError('dmm', 'read timeout')``).
    A test case that lets it through is ERROR, as with any exception.
    """

    def __init__(self, instrument: str, message: str = ''):
        super().__init__(f"{instrument}: {message}" if message else str(instrument))
        self.instrument = str(instrument)
        self.detail = message


class StationHealth(metaclass=Singleton):
    """Count health events from driver or test code: ``StationHealth().instrument_error('dmm', 'timeout')``.

    Does nothing while no tester is running.
    """

    def __init__(self):
        self._provider = None

    def set_provider(self, provider):
        self._provider = provider

    def instrument_error(self, instrument: str, message: str = '') -> None:
        p = self._provider
        if p is not None:
            p.record_instrument_error(instrument, message)

    def exception(self, source: str, message: str = '') -> None:
        p = self._provider
        if p is not None:
            p.record_exception(source, message)

    def snapshot(self) -> dict | None:
        p = self._provider
        return p.health_snapshot() if p is not None else None


def parse_downtime_reasons(doc: dict | None) -> list[str] | None:
    """The ``downtime_reasons`` list of a duts.json document; None when the key is absent (feature off)."""
    if doc is None or 'downtime_reasons' not in doc:
        return None
    items = doc.get('downtime_reasons')
    if items is None:
        return None
    if not isinstance(items, list):
        raise ValueError("'downtime_reasons' must be a list of names")
    out, seen = [], set()
    for item in items:
        name = item.strip() if isinstance(item, str) else ''
        if not name:
            raise ValueError("downtime_reasons: every reason needs a name")
        if name.lower() in seen:
            raise ValueError(f"downtime_reasons: duplicate reason '{name}'")
        seen.add(name.lower())
        out.append(name)
    return out or list(DEFAULT_DOWNTIME_REASONS)


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec='seconds')


def _age_days(ts: str) -> int:
    """Whole days since *ts* (ISO, with or without offset); 0 when it cannot be read."""
    try:
        t = datetime.fromisoformat(str(ts))
    except ValueError:
        return 0
    now = datetime.now(t.tzinfo) if t.tzinfo else datetime.now()
    return (now - t).days


def _today() -> str:
    return datetime.now().strftime('%Y-%m-%d')


class HealthMixin:
    """Tester mixin: health indicators, daily rollups and the downtime-reason question."""

    # ── setup ────────────────────────────────────────────────────────────────

    def _init_health(self, duts_doc: dict) -> None:
        self.downtime_reasons = parse_downtime_reasons(duts_doc)
        self.downtime_prompt: dict | None = None
        self._health_started = datetime.now()
        self._health_lock = threading.Lock()
        self._instrument_last: dict[str, dict] = {}
        self._unclean_shutdown: dict | None = None
        self._health_ready = True
        StationHealth().set_provider(self)
        self._check_unclean_shutdown()
        self._install_thread_excepthook()
        # A station that came up in setup mode was down until it leaves it
        if getattr(self, 'setup_required', False) and getattr(self, '_setup_since', None) is None:
            self._setup_since = _now_iso()
        self._sample_health_gauges()

    def _health_marker_path(self) -> str:
        """Marker file next to a local SQLite DB, else in the data directory."""
        db_cfg = str(getattr(self.config, 'db_config', '') or '')
        if db_cfg and not db_cfg.startswith('postgresql://') and db_cfg != ':memory:':
            p = os.path.abspath(db_cfg)
            return os.path.join(os.path.dirname(p), f".{os.path.basename(p)}.running")
        from .paths import data_path
        return data_path('.tester.running')

    def _check_unclean_shutdown(self) -> None:
        path = self._health_marker_path()
        try:
            if os.path.isfile(path):
                with open(path, 'r', encoding='utf-8') as f:
                    since = f.read().strip()
                self._unclean_shutdown = {'detected': True, 'previous_start': since, 'at': _now_iso()}
                self.logger.warning(f"The tester did not shut down normally last time (started {since})")
                self._open_downtime(TRIGGER_UNCLEAN, since=since)
            os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
            with open(path, 'w', encoding='utf-8') as f:
                f.write(_now_iso())
        except OSError as exc:
            self.logger.warning(f"Could not check for an unclean shutdown: {exc}")
        atexit.register(self._mark_clean_shutdown)

    def _mark_clean_shutdown(self) -> None:
        """Remove the running marker (normal exit, WebUI exit, desktop launcher close)."""
        try:
            os.remove(self._health_marker_path())
        except OSError:
            pass

    def _install_thread_excepthook(self) -> None:
        if getattr(threading, '_tester_health_hook', False):
            return
        previous = threading.excepthook

        def hook(args):
            try:
                if args.exc_type is not SystemExit:
                    StationHealth().exception('thread', f"{args.exc_type.__name__}: {args.exc_value}")
            finally:
                previous(args)

        threading.excepthook = hook
        threading._tester_health_hook = True

    # ── counters and gauges ──────────────────────────────────────────────────

    def _health_add(self, metric: str, item: str = '', delta: float = 1) -> None:
        try:
            self.db.db.health_add(self.station_id, _today(), metric, item, delta)
        except Exception as exc:  # health must never break the station
            try:
                self.logger.debug(f"Health counter not stored: {exc}")
            except Exception:
                pass

    def record_exception(self, source: str, message: str = '') -> None:
        self._health_add(METRIC_EXCEPTIONS, source or 'other')

    def record_instrument_error(self, instrument: str, message: str = '') -> None:
        name = str(instrument or 'unknown')
        with self._health_lock:
            self._instrument_last[name] = {'message': str(message or '')[:500], 'at': _now_iso()}
        self._health_add(METRIC_INSTRUMENT_ERRORS, name)

    def _sample_health_gauges(self) -> None:
        disk = self._disk_usage()
        try:
            if disk:
                self.db.db.health_set(self.station_id, _today(), METRIC_DISK_FREE, '', disk['free_bytes'])
            size = self.db.db.database_size_bytes()
            if size is not None:
                self.db.db.health_set(self.station_id, _today(), METRIC_DB_SIZE, '', size)
        except Exception:
            pass

    def _data_drive(self) -> str:
        db_cfg = str(getattr(self.config, 'db_config', '') or '')
        if db_cfg and not db_cfg.startswith('postgresql://') and db_cfg != ':memory:':
            return os.path.dirname(os.path.abspath(db_cfg)) or '.'
        from .paths import data_dir
        return str(data_dir())

    def _disk_usage(self) -> dict | None:
        path = self._data_drive()
        try:
            u = shutil.disk_usage(path)
        except OSError:
            return None
        return {'path': path, 'free_bytes': u.free, 'total_bytes': u.total,
                'free_pct': round(100.0 * u.free / u.total, 1) if u.total else None}

    def _record_backup(self, destination: str = '') -> None:
        """Note a database backup in the maintenance log (the health panel shows the last one)."""
        try:
            op = self.current_operator or {}
            self.db.append_maintenance_operation(
                station_id=self.station_id, operator=op.get('username', ''), event_type=BACKUP_EVENT,
                summary='Database backup downloaded', details={'destination': destination})
        except Exception as exc:
            self.logger.warning(f"Could not record the database backup: {exc}")

    def _last_backup_at(self) -> str:
        try:
            ops = self.db.list_maintenance_operations(station_id=self.station_id, limit=100000)
        except Exception:
            return ''
        times = [o.get('timestamp') or '' for o in ops if o.get('event_type') == BACKUP_EVENT]
        return max(times) if times else ''

    # ── snapshot ─────────────────────────────────────────────────────────────

    def health_snapshot(self, days: int = HISTORY_DAYS) -> dict:
        """Everything the Health panel (and later a fleet heartbeat) shows, JSON-serialisable."""
        self._sample_health_gauges()
        today = datetime.now().date()
        since = (today - timedelta(days=max(1, days) - 1)).strftime('%Y-%m-%d')
        day_list = [(today - timedelta(days=i)).strftime('%Y-%m-%d') for i in range(max(1, days))]
        try:
            rows = self.db.db.list_health_daily(self.station_id, since)
        except Exception:
            rows = []
        exc_by_day = {d: 0 for d in day_list}
        exc_by_source: dict[str, int] = {}
        instruments: dict[str, dict] = {}
        for r in rows:
            day, metric, item, value = r['day'], r['metric'], r['item'], r['value'] or 0
            if metric == METRIC_EXCEPTIONS:
                exc_by_day[day] = exc_by_day.get(day, 0) + int(value)
                exc_by_source[item] = exc_by_source.get(item, 0) + int(value)
            elif metric == METRIC_INSTRUMENT_ERRORS:
                inst = instruments.setdefault(item, {'instrument': item, 'days': {d: 0 for d in day_list}})
                inst['days'][day] = inst['days'].get(day, 0) + int(value)
        with self._health_lock:
            last = dict(self._instrument_last)
        for name, info in last.items():
            instruments.setdefault(name, {'instrument': name, 'days': {d: 0 for d in day_list}})
        inst_list = []
        for name, inst in sorted(instruments.items()):
            inst['today'] = inst['days'].get(day_list[0], 0)
            inst['total'] = sum(inst['days'].values())
            inst['days'] = [{'day': d, 'count': inst['days'].get(d, 0)} for d in day_list]
            inst['last_error'] = last.get(name, {}).get('message', '')
            inst['last_error_at'] = last.get(name, {}).get('at', '')
            inst_list.append(inst)

        disk = self._disk_usage()
        try:
            db_size = self.db.db.database_size_bytes()
        except Exception:
            db_size = None
        backend = 'postgresql' if str(getattr(self.config, 'db_config', '')).startswith('postgresql://') else 'sqlite'
        try:
            schema = self.db.db.schema_status()
        except Exception:
            schema = None
        last_backup = self._last_backup_at()

        warnings = []
        if disk and disk.get('free_pct') is not None and disk['free_pct'] < DISK_WARN_PCT:
            warnings.append(f"Only {disk['free_pct']:.1f}% disk space left on the data drive")
        if backend == 'sqlite':
            if not last_backup:
                warnings.append("The database has never been backed up from this station")
            else:
                age = _age_days(last_backup)
                if age > BACKUP_WARN_DAYS:
                    warnings.append(f"The last database backup is {age} days old")
        if exc_by_day.get(day_list[0]):
            warnings.append(f"{exc_by_day[day_list[0]]} unhandled exception(s) today")
        failing = [i['instrument'] for i in inst_list if i['today']]
        if failing:
            warnings.append(f"Instrument communication errors today: {', '.join(failing)}")
        if schema and schema.get('state') == 'newer':
            warnings.append("The database schema is newer than this framework; update the tester")

        return {
            'collected_at': _now_iso(),
            'station_id': self.station_id,
            'started_at': self._health_started.astimezone().isoformat(timespec='seconds'),
            'uptime_s': int((datetime.now() - self._health_started).total_seconds()),
            'disk': disk,
            'database': {'backend': backend, 'size_bytes': db_size, 'schema': schema},
            'backup': {'last_at': last_backup},
            'exceptions': {
                'today': exc_by_day.get(day_list[0], 0),
                'days': [{'day': d, 'count': exc_by_day.get(d, 0)} for d in day_list],
                'by_source': exc_by_source,
            },
            'instruments': inst_list,
            'unclean_shutdown': self._unclean_shutdown,
            'downtime': {'enabled': self.downtime_reasons is not None, 'open': self.downtime_prompt},
            'warnings': warnings,
        }

    # ── downtime reason ──────────────────────────────────────────────────────

    def _open_downtime(self, trigger: str, since: str = '', detail: str = '') -> None:
        if getattr(self, 'downtime_reasons', None) is None:
            return
        if self.downtime_prompt is not None:
            return          # one open question at a time; the first trigger names it
        self.downtime_prompt = {
            'trigger': trigger, 'trigger_label': TRIGGER_LABELS.get(trigger, trigger),
            'since': since, 'until': _now_iso(), 'detail': detail,
            'reasons': list(self.downtime_reasons),
        }

    def _note_setup_entered(self) -> None:
        if getattr(self, '_setup_since', None) is None:
            self._setup_since = _now_iso()

    def _note_setup_cleared(self) -> None:
        since = getattr(self, '_setup_since', None)
        self._setup_since = None
        if since and getattr(self, '_health_ready', False):
            self._open_downtime(TRIGGER_SETUP, since=since, detail=getattr(self, '_setup_last_error', '') or '')

    def answer_downtime(self, reason: str = '', note: str = '', dismiss: bool = False) -> dict:
        """Record the operator's answer to the open downtime question (or dismiss it)."""
        prompt = self.downtime_prompt
        if prompt is None:
            raise ValueError("no downtime question is open")
        reason = (reason or '').strip()
        note = (note or '').strip()[:2000]
        if not dismiss:
            if reason not in (self.downtime_reasons or []):
                raise ValueError(f"unknown downtime reason '{reason}'")
        op = self.current_operator or {}
        since, until = prompt.get('since', ''), prompt.get('until', '')
        duration = None
        try:
            duration = int((datetime.fromisoformat(until) - datetime.fromisoformat(since)).total_seconds())
        except (TypeError, ValueError):
            pass
        details = {'trigger': prompt['trigger'], 'since': since, 'until': until, 'duration_s': duration,
                   'reason': '' if dismiss else reason, 'note': note, 'dismissed': bool(dismiss),
                   'detail': prompt.get('detail', '')}
        summary = (f"Downtime ({TRIGGER_LABELS.get(prompt['trigger'], prompt['trigger']).lower()}): "
                   + ('no reason given' if dismiss else reason) + (f" — {note}" if note else ''))
        rec = self.db.append_maintenance_operation(
            station_id=self.station_id, operator=op.get('username', ''), event_type=DOWNTIME_EVENT,
            summary=summary, details=details, category='' if dismiss else reason)
        self.downtime_prompt = None
        return rec

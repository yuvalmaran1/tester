"""Tester mixin: calibration / self-test / verification validity, enforcement and results API.

See :mod:`tester.Calibration` for the duts.json model. This mixin keeps the
evaluated status of every declared calibration, refuses runs whose required
calibrations are not valid (admins can override once, with a reason), records
the calibration state used by each run, and serves the latest passing results
to test code through :class:`tester.TestUtil.Calibrations`.
"""
from __future__ import annotations

import threading
from datetime import datetime

from . import Maintenance, SoftwareIntegrity
from .paths import app_dir
from .Calibration import (
    STATE_LABELS, CalibrationRequiredError, CalibrationResults, evaluate, parse_calibrations,
    required_calibrations,
)


class CalibrationMixin:
    #: Seconds between background re-evaluations (time-based expiry). 0 disables the timer.
    CALIBRATION_REFRESH_S = 60

    # ── setup ────────────────────────────────────────────────────────────────

    def _init_calibrations(self, duts_doc: dict) -> None:
        self.calibrations = parse_calibrations(duts_doc)
        self._maintenance_categories = Maintenance.parse_maintenance_categories(duts_doc)
        self.calibration_status: dict = {}
        self._calibration_override = None         # pending admin override for the next run
        self._run_calibration_override = None     # override consumed by the current run
        self._calibration_results_cache: dict = {}
        self._calibration_timer = None
        if not hasattr(self, '_calibration_clock'):
            self._calibration_clock = datetime.now
        from .TestUtil import Calibrations
        Calibrations().set_provider(self)

    def _start_calibration_timer(self) -> None:
        if not self.calibrations or not self.CALIBRATION_REFRESH_S or self._calibration_timer is not None:
            return

        def tick():
            try:
                self.refresh_calibrations()
            except Exception as exc:  # never let the timer die on a transient DB error
                self.logger.warning(f"Calibration refresh failed: {exc}")
            finally:
                self._calibration_timer = None
                self._start_calibration_timer()

        t = threading.Timer(self.CALIBRATION_REFRESH_S, tick)
        t.daemon = True
        self._calibration_timer = t
        t.start()

    # ── evaluation ───────────────────────────────────────────────────────────

    def refresh_calibrations(self, emit: bool = True) -> dict:
        """Re-evaluate every declared calibration; record state changes in config_history."""
        self._station_faults = None     # re-read faults: they may have been written by another process
        self.refresh_software()
        if not getattr(self, 'calibrations', None):
            self.calibration_status = {}
            return {}
        station = self.station_id
        now = self._calibration_clock()
        statuses = {}
        for c in self.calibrations:
            runs = self.db.get_program_runs(c.dut, c.program, station)
            statuses[c.id] = evaluate(c, runs, lambda since: self.db.count_runs_since(since, station), now)
        self._apply_faults(statuses)
        self.calibration_status = statuses
        self._record_calibration_changes(statuses)
        if emit and getattr(self, 'state', None) is not None and hasattr(self, 'interface'):
            try:
                self._update_tester()
            except Exception:
                pass
        return statuses

    def _record_calibration_changes(self, statuses: dict) -> None:
        station = self.station_id
        try:
            stored = self.db.get_calibration_states(station)
        except Exception as exc:
            self.logger.warning(f"Could not read stored calibration states: {exc}")
            return
        for cid, st in statuses.items():
            prev = stored.get(cid) or {}
            if prev.get('state') == st.state and prev.get('last_pass_run_id') == st.last_pass_run_id:
                continue
            old = prev.get('state')
            if old is None:
                summary = f"{st.name}: {STATE_LABELS.get(st.state, st.state)}"
            elif old == st.state:
                summary = f"{st.name}: renewed by run #{st.last_pass_run_id}"
            else:
                summary = (f"{st.name}: {STATE_LABELS.get(old, old)} \u2192 "
                           f"{STATE_LABELS.get(st.state, st.state)}")
            try:
                self.db.set_calibration_state(station, cid, st.state, st.last_pass_run_id)
                self.db.append_config_history(station, 'system', 'calibration_state', summary,
                                              {'previous_state': old, **st.to_dict()})
                self.logger.info(f"Calibration state: {summary}")
            except Exception as exc:
                self.logger.warning(f"Could not record calibration state for '{cid}': {exc}")

    def calibration_definition(self, cal_id: str):
        return next((c for c in getattr(self, 'calibrations', []) if c.id == cal_id), None)

    def _calibration_blockers(self, program=None) -> list[dict]:
        """Required calibrations that are not valid for *program* (default: the active one)."""
        program = program or getattr(self, 'active_program', None)
        if program is None:
            return []
        dut_name = getattr(getattr(self, 'active_dut', None), 'name', '')
        blockers = []
        software = self._software_blocker()
        if software:
            blockers.append(software)
        for cid in required_calibrations(program):
            defn = self.calibration_definition(cid)
            if defn is not None and defn.dut == dut_name and defn.program == program.name:
                continue  # the program being run is the one that renews this calibration
            st = self.calibration_status.get(cid)
            if defn is None:
                blockers.append({'id': cid, 'name': cid, 'state': 'undeclared',
                                 'reason': f"Calibration '{cid}' is required but not declared in duts.json"})
            elif st is None or not st.valid:
                blockers.append({'id': cid, 'name': defn.name, 'state': st.state if st else 'unknown',
                                 'reason': st.reason if st else f"{defn.name} has not been evaluated"})
        return blockers

    def _check_calibrations_for_run(self) -> None:
        """Called by run(); raises CalibrationRequiredError or consumes a pending override."""
        self._run_calibration_override = None
        self.refresh_software()
        blockers = self._calibration_blockers()
        if not blockers:
            return
        ov = self._calibration_override
        if ov and ov.get('program') == self.active_program.name and ov.get('dut') == self.active_dut.name:
            self._calibration_override = None
            self._run_calibration_override = dict(ov, blockers=blockers)
            return
        reasons = '; '.join(b['reason'] for b in blockers)
        raise CalibrationRequiredError(f"Run blocked: {reasons}", blockers)

    def _record_run_calibrations(self, run) -> None:
        """Store the station's calibration state at run start in ``run.calibrations`` (DB + report).

        Every declared calibration is recorded, flagged ``required`` when this run
        needs it. ``invalid`` is set when a required one was not valid (only
        possible through an admin override); such a run can never PASS.
        """
        program = self.active_program
        required = required_calibrations(program)
        items = []
        for c in getattr(self, 'calibrations', []):
            st = self.calibration_status.get(c.id)
            d = st.to_dict() if st else {'id': c.id, 'name': c.name, 'kind': c.kind, 'state': 'unknown',
                                         'valid': False}
            d['required'] = c.id in required
            items.append(d)
        for cid in required:
            if self.calibration_definition(cid) is None:
                items.append({'id': cid, 'name': cid, 'state': 'undeclared', 'valid': False, 'required': True,
                              'summary': 'not declared in duts.json'})
        ov = self._run_calibration_override
        blockers = ov.get('blockers', []) if ov else []
        if not items and not ov:
            run.calibrations = {}
            return
        run.calibrations = {
            'evaluated_at': self._calibration_clock().strftime('%Y-%m-%d %H:%M:%S'),
            'required': required,
            'invalid': bool(blockers),
            'items': items,
            'override': ({'by': ov.get('by', ''), 'reason': ov.get('reason', ''), 'at': ov.get('at', ''),
                          'blockers': blockers} if ov else None),
        }
        if ov:
            try:
                self.db.append_config_history(
                    self.station_id, ov.get('by', ''), 'calibration_override_used',
                    f"Override used for '{program.name}': {ov.get('reason', '')}",
                    {'program': program.name, 'dut': self.active_dut.name, 'blockers': ov.get('blockers', [])})
            except Exception as exc:
                self.logger.warning(f"Could not record calibration override: {exc}")

    # ── admin override ───────────────────────────────────────────────────────

    def _calibration_override_handler(self, data):
        if not self._is_admin() or self.running or not self.active_program:
            return
        if (data or {}).get('cancel'):
            self._calibration_override = None
            self._update_tester()
            return
        reason = str((data or {}).get('reason') or '').strip()
        if not reason:
            self.logger.warning("Calibration override refused: a reason is required")
            return
        op = self.current_operator or {}
        by = op.get('display_name') or op.get('username', '')
        blockers = self._calibration_blockers()
        self._calibration_override = {
            'dut': self.active_dut.name, 'program': self.active_program.name, 'reason': reason, 'by': by,
            'at': datetime.now().isoformat(timespec='seconds'), 'blockers': blockers,
        }
        self.db.append_config_history(
            self.station_id, by, 'calibration_override',
            f"Calibration override granted for one run of '{self.active_program.name}': {reason}",
            dict(self._calibration_override))
        self.logger.warning(f"Calibration override by {by} for '{self.active_program.name}': {reason}")
        self._update_tester()

    # ── results API ──────────────────────────────────────────────────────────

    def calibration_status_of(self, cal_id: str):
        return self.calibration_status.get(cal_id)

    def calibration_results(self, cal_id: str) -> CalibrationResults:
        """Results of the last passing run of *cal_id* on this station."""
        if self.calibration_definition(cal_id) is None:
            raise KeyError(f"calibration '{cal_id}' is not declared in duts.json")
        st = self.calibration_status.get(cal_id)
        if st is None:
            st = self.refresh_calibrations(emit=False).get(cal_id)
        run_id = st.last_pass_run_id if st else None
        if not run_id:
            return CalibrationResults(id=cal_id, run_id=None, passed_at='', state=st.state if st else 'unknown')
        cached = self._calibration_results_cache.get(run_id)
        if cached is None:
            cached = list(self.db.get_run(run_id).test_results)
            self._calibration_results_cache[run_id] = cached
        return CalibrationResults(id=cal_id, run_id=run_id, passed_at=st.last_pass_at, state=st.state,
                                  results=cached)

    # ── software integrity ───────────────────────────────────────────────────

    def refresh_software(self) -> dict:
        """Compare the installed software with its release manifest; log state changes."""
        try:
            status = SoftwareIntegrity.check(app_dir())
        except Exception as exc:
            self.logger.warning(f"Software integrity check failed: {exc}")
            return getattr(self, 'software_status', None) or {}
        prev = getattr(self, 'software_status', None)
        self.software_status = status
        key = (status['state'], status['release_hash'], tuple(status['deviations']))
        if prev is None:
            prev_key = self._last_logged_software_key()
        else:
            prev_key = (prev['state'], prev['release_hash'], tuple(prev['deviations']))
        if status['state'] != SoftwareIntegrity.STATE_DEVELOPMENT and key != prev_key:
            event = 'software_modified' if status['state'] == SoftwareIntegrity.STATE_MODIFIED else 'software_verified'
            summary = (status['reason'] if status['state'] == SoftwareIntegrity.STATE_MODIFIED
                       else f"Software verified: release {status['version']} ({status['release_hash']})")
            (self.logger.error if event == 'software_modified' else self.logger.info)(summary)
            try:
                self.db.append_config_history(self.station_id, 'system', event, summary, {
                    'state': status['state'], 'version': status['version'],
                    'release_hash': status['release_hash'], 'deviations': status['deviations'],
                    'changed_files': status['changed_files']})
            except Exception as exc:
                self.logger.warning(f"Could not record software state: {exc}")
        return status

    def _last_logged_software_key(self):
        try:
            ops = self.db.list_maintenance_operations(station_id=self.station_id, limit=100000)
        except Exception:
            return None
        last = next((o for o in ops if o.get('event_type') in ('software_modified', 'software_verified')), None)
        if last is None:
            return None
        d = last.get('details') or {}
        return (d.get('state'), d.get('release_hash', ''), tuple(d.get('deviations') or []))

    def software_snapshot(self) -> dict:
        sw = getattr(self, 'software_status', None) or {}
        return {k: sw.get(k) for k in ('state', 'state_label', 'version', 'release_hash', 'deviations', 'reason')}

    def _software_blocker(self):
        sw = getattr(self, 'software_status', None) or {}
        if sw.get('state') != SoftwareIntegrity.STATE_MODIFIED:
            return None
        return {'id': 'software', 'name': 'Released software', 'state': 'modified', 'reason': sw.get('reason', '')}

    # ── faults (out of service) ──────────────────────────────────────────────

    def station_faults(self) -> list[dict]:
        """Every fault reported on this station (open and resolved), oldest first."""
        if getattr(self, '_station_faults', None) is None or getattr(self, '_station_faults_for', None) != self.station_id:
            try:
                ops = self.db.list_maintenance_operations(station_id=self.station_id, limit=100000)
            except Exception as exc:
                self.logger.warning(f"Could not read station faults: {exc}")
                return []
            self._station_faults = Maintenance.collect_faults(ops)
            self._station_faults_for = self.station_id
        return self._station_faults

    def open_faults(self) -> list[dict]:
        return [f for f in self.station_faults() if f['open']]

    def _apply_faults(self, statuses: dict) -> None:
        """A calibration linked to a fault is failed while the fault is open, and after it is
        resolved until its program passes again."""
        for f in self.station_faults():
            st = statuses.get(f['calibration'])
            if st is None:
                continue
            if f['open']:
                st.state = 'failed'
                st.reason = f"Fault #{f['id']} open: {f['asset']} - {f['description']}"
            elif not st.last_pass_run_id or st.last_pass_run_id <= f['after_run_id']:
                # only a run started after the fault was resolved counts as the re-test
                st.state = 'failed'
                st.reason = f"{st.name} must pass again after fault #{f['id']} ({f['asset']}) was resolved"

    def _check_station_faults_for_run(self) -> None:
        """Called by run(): refuses every run while a whole-station fault is open."""
        blocking = [f for f in self.open_faults() if f['scope'] == 'station']
        if blocking:
            what = '; '.join(f"#{f['id']} {f['asset']}: {f['description']}" for f in blocking)
            raise Maintenance.StationFaultError(f"Station out of service (open fault {what})", blocking)

    def _operator_name(self) -> str:
        op = self.current_operator or {}
        return op.get('display_name') or op.get('username', '')

    def _faults_changed(self) -> None:
        self.refresh_calibrations(emit=False)
        if getattr(self, 'state', None) is not None and hasattr(self, 'interface'):
            try:
                self._update_tester()
            except Exception:
                pass

    def report_fault(self, data: dict) -> tuple[dict | None, str]:
        """Record a fault (station out of service, or only tests requiring a calibration)."""
        cals = {c.id: c.name for c in getattr(self, 'calibrations', [])}
        details, err = Maintenance.validate_fault(data, cals)
        if err:
            return None, err
        by = self._operator_name()
        summary = f"Fault: {details['asset']} - {details['description'][:120]}"
        rec = self.db.append_maintenance_operation(
            self.station_id, by, Maintenance.FAULT_REPORTED, summary, details,
            category='Fault', asset=details['asset'], result='open')
        self._station_faults = None
        self.logger.warning(f"Fault #{rec['id']} reported by {by}: {details['asset']} - {details['description']}")
        self._faults_changed()
        return next(f for f in self.station_faults() if f['id'] == rec['id']), ''

    def resolve_fault(self, fault_id, data: dict) -> tuple[dict | None, str, int]:
        """Close an open fault with what was done; returns (fault, error, http status)."""
        try:
            fault_id = int(fault_id)
        except (TypeError, ValueError):
            return None, 'Unknown fault', 404
        fault = next((f for f in self.station_faults() if f['id'] == fault_id), None)
        if fault is None:
            return None, 'Unknown fault', 404
        if not fault['open']:
            return None, f"Fault #{fault_id} is already resolved", 409
        resolution = str((data or {}).get('resolution') or '').strip()
        if not resolution:
            return None, 'Describe how the fault was resolved', 400
        if len(resolution) > Maintenance.MAX_TEXT:
            return None, f'Text is longer than {Maintenance.MAX_TEXT} characters', 400
        by = self._operator_name()
        try:
            after_run_id = int(self.db.get_latest_run_id() or 0)
        except Exception:
            after_run_id = 0
        self.db.append_maintenance_operation(
            self.station_id, by, Maintenance.FAULT_RESOLVED,
            f"Fault #{fault_id} resolved: {fault['asset']} - {resolution[:120]}",
            {'fault_id': fault_id, 'resolution': resolution, 'asset': fault['asset'], 'after_run_id': after_run_id},
            category='Fault', asset=fault['asset'], result='resolved', corrects_id=fault_id)
        self._station_faults = None
        self.logger.info(f"Fault #{fault_id} resolved by {by}: {resolution}")
        self._faults_changed()
        return next(f for f in self.station_faults() if f['id'] == fault_id), '', 200

    def _report_fault_handler(self, body: dict):
        if not self._is_authenticated():
            return {'error': 'Authentication required'}, 401
        fault, err = self.report_fault(body)
        return ({'error': err}, 400) if err else (fault, 201)

    def _resolve_fault_handler(self, fault_id, body: dict):
        if not self._is_authenticated():
            return {'error': 'Authentication required'}, 401
        fault, err, status = self.resolve_fault(fault_id, body)
        return ({'error': err}, status) if err else (fault, 200)

    # ── maintenance log ──────────────────────────────────────────────────────

    def maintenance_categories(self) -> list[str]:
        """Categories for manual maintenance entries: duts.json ``maintenance_categories`` or the defaults."""
        return list(getattr(self, '_maintenance_categories', None) or Maintenance.DEFAULT_MAINTENANCE_CATEGORIES)

    def maintenance_log(self, start: str = '', end: str = '', types=None, category: str = '') -> list[dict]:
        return Maintenance.build_log(self.db, self.station_id, start, end, types, category)

    def add_maintenance_entry(self, data: dict) -> tuple[dict | None, str]:
        """Append a manual maintenance entry by the current operator; returns (entry, error)."""
        details, err = Maintenance.validate_entry(data, self.maintenance_categories())
        if err:
            return None, err
        op = self.current_operator or {}
        by = op.get('display_name') or op.get('username', '')
        summary = f"[{details['category']}] {details['text'][:120]}"
        rec = self.db.append_maintenance_operation(
            self.station_id, by, Maintenance.MANUAL_EVENT, summary, details,
            category=details['category'], asset=details.get('asset', ''),
            corrects_id=details.get('corrects'),
        )
        self.logger.info(f"Maintenance entry by {by}: {summary}")
        return rec, ''

    @staticmethod
    def _log_args(args: dict) -> dict:
        types = [t for t in str(args.get('types') or '').split(',') if t in Maintenance.ENTRY_TYPES]
        return {'start': str(args.get('start') or '')[:10], 'end': str(args.get('end') or '')[:10],
                'types': types or None, 'category': str(args.get('category') or '')}

    def _get_maintenance_log_handler(self, args: dict):
        if not self._is_authenticated():
            return {'error': 'Authentication required'}, 401
        return {
            'station_id': self.station_id,
            'entries': self.maintenance_log(**self._log_args(args)),
            'categories': self.maintenance_categories(),
            'faults': self.open_faults(),
            'software': self.software_snapshot(),
            'types': [{'id': t, 'label': Maintenance.TYPE_LABELS[t]} for t in Maintenance.ENTRY_TYPES],
            'calibration': self.calibration_snapshot(),
        }, 200

    def _add_maintenance_entry_handler(self, body: dict):
        if not self._is_authenticated():
            return {'error': 'Authentication required'}, 401
        rec, err = self.add_maintenance_entry(body)
        if err:
            return {'error': err}, 400
        return {'entry': rec}, 201

    def _report_station_info(self) -> dict:
        """Who and what made a report: shared by the maintenance and the analysis report."""
        info = self.environment_info() if hasattr(self, 'environment_info') else {}
        cfg = self.config
        st = self.station_config
        lock_state = getattr(self, 'station_lock_state', None) or {}
        return {
            'station_id': self.station_id,
            'hostname': info.get('hostname', ''),
            'tester': self.name,
            'tester_version': self.version,
            'framework_version': info.get('framework_version', ''),
            'python_version': info.get('python_version', ''),
            'os': info.get('os', ''),
            'tester_part_number': (
                (getattr(st, 'station_part_number', '') or '').strip()
                or (getattr(cfg, 'tester_part_number', None) or '')
            ),
            'tester_revision': (
                (getattr(st, 'station_revision', '') or '').strip()
                or (getattr(cfg, 'tester_revision', None) or '')
            ),
            'station_serial_number': (getattr(st, 'station_serial_number', '') or '').strip(),
            'tester_sw_name': getattr(cfg, 'tester_sw_name', None) or self.name,
            'tester_sw_part_number': getattr(cfg, 'tester_sw_part_number', None) or '',
            'tester_sw_revision': getattr(cfg, 'tester_sw_revision', None) or self.version,
            'report_form_version': getattr(cfg, 'report_form_version', None) or '',
            'corporate_classification': getattr(cfg, 'corporate_classification', None) or '',
            'security_classification': getattr(cfg, 'security_classification', None) or '',
            'report_footer': getattr(cfg, 'report_footer', None) or '',
            'company_name': getattr(cfg, 'company_name', '') or '',
            'company_logo': str(getattr(cfg, 'company_logo', '') or ''),
            'demo_mode': bool(getattr(self, 'demo_mode', False)),
            'lock_status': lock_state.get('status', ''),
            'lock_details': lock_state,
            'open_faults': self.open_faults(),
            'software': self.software_snapshot(),
        }

    def _maintenance_report_handler(self, args: dict):
        """Returns (pdf bytes, filename) or (error dict, status)."""
        if not self._is_authenticated():
            return {'error': 'Authentication required'}, 401
        a = self._log_args(args)
        entries = self.maintenance_log(**a)
        cfg = self.config
        station_info = self._report_station_info()
        pdf = Maintenance.render_pdf(
            entries=entries,
            calibrations=[s.to_dict() for s in self.calibration_status.values()],
            station=station_info,
            start=a['start'],
            end=a['end'],
            company_name=getattr(cfg, 'company_name', '') or '',
        )
        name = f"maintenance_{self.station_id}_{datetime.now().strftime('%Y%m%d')}.pdf"
        return pdf, name

    # ── snapshot (state, REST, future heartbeat) ─────────────────────────────

    def fill_calibration_operators(self, run):
        """Add ``last_pass_operator`` to calibration items of runs recorded before it was stored."""
        items = (getattr(run, 'calibrations', None) or {}).get('items') or []
        cache = {}
        for it in items:
            run_id = it.get('last_pass_run_id')
            if not run_id or it.get('last_pass_operator') or not it.get('dut') or not it.get('program'):
                continue
            key = (it['dut'], it['program'])
            if key not in cache:
                try:
                    cache[key] = {r['run_id']: r.get('operator') or '' for r in
                                  self.db.get_program_runs(it['dut'], it['program'], run.station_id, limit=500)}
                except Exception:
                    cache[key] = {}
            it['last_pass_operator'] = cache[key].get(run_id, '')
        return run

    def calibration_snapshot(self) -> dict:
        """JSON-serialisable calibration state of this station and the active program."""
        ov = self._calibration_override
        return {
            'calibrations': [s.to_dict() for s in self.calibration_status.values()],
            'required': required_calibrations(self.active_program) if getattr(self, 'active_program', None) else [],
            'blocking': self._calibration_blockers(),
            'override': {k: ov[k] for k in ('by', 'reason', 'at', 'program')} if ov else None,
        }

    def _get_calibrations_handler(self):
        return self.calibration_snapshot(), 200

    def _get_calibration_results_handler(self, cal_id: str):
        try:
            return self.calibration_results(cal_id).to_dict(), 200
        except KeyError as exc:
            return {'error': str(exc)}, 404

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
        if not getattr(self, 'calibrations', None):
            self.calibration_status = {}
            return {}
        station = self.station_id
        now = self._calibration_clock()
        statuses = {}
        for c in self.calibrations:
            runs = self.db.get_program_runs(c.dut, c.program, station)
            statuses[c.id] = evaluate(c, runs, lambda since: self.db.count_runs_since(since, station), now)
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
        blockers = self._calibration_blockers()
        if not blockers:
            return
        ov = self._calibration_override
        if ov and ov.get('program') == self.active_program.name and ov.get('dut') == self.active_dut.name:
            self._calibration_override = None
            self._run_calibration_override = dict(ov, blockers=blockers)
            return
        reasons = '; '.join(b['reason'] for b in blockers)
        raise CalibrationRequiredError(f"Required calibration not valid: {reasons}", blockers)

    def _record_run_calibrations(self, run) -> None:
        """Store the calibration state used by *run* in its metadata (shown in the report)."""
        program = self.active_program
        for cid in required_calibrations(program):
            st = self.calibration_status.get(cid)
            self.metadata.set(f"calibration:{cid}", st.summary() if st else 'not declared')
        ov = self._run_calibration_override
        if ov:
            self.metadata.set('calibration_override',
                              f"{ov.get('by', '')}: {ov.get('reason', '')} "
                              f"(overrode: {', '.join(b['name'] for b in ov.get('blockers', []))})")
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

    # ── snapshot (state, REST, future heartbeat) ─────────────────────────────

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

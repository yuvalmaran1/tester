"""StateManagerMixin — UI state management logic extracted from Tester.

Contains all methods responsible for building and pushing UI state:
  - Tester-level state (_update_tester, _timer_update, _update_status)
  - DUT / program / run slice updates (_update_duts, _update_programs,
    _update_dut, _update_program, _update_run)
  - Full state rebuild (_generate_state)
"""

import threading
import time
from datetime import datetime, timedelta
from importlib.metadata import version

from .TesterIf import TesterRequest


class StateManagerMixin:
    """Mixin providing UI state management for Tester.

    Expects the host class to supply the following attributes on self:
    state, test_run, running, active_dut, active_program, duts,
    run_attr, status_str, test_stats, version, name, description,
    dialog, interface, logger.
    """

    _EMIT_COALESCE_S = 0.1

    def _ensure_emit_coalescer(self):
        if not hasattr(self, '_emit_lock'):
            self._emit_lock = threading.Lock()
            self._last_emit_time = {}
            self._pending_emit_timers = {}

    def _emit_coalesced(self, event_name: str, state_key: str, *, force: bool = False):
        """Emit an idempotent state slice, coalescing rapid bursts during a run.

        Because ``tester`` and ``run`` payloads are full snapshots, dropping
        intermediate frames during a fast run prevents WebSocket / UI backlog
        on slower clients. Idle transitions, forced flushes, and visible
        dialogs always emit immediately.
        """
        self._ensure_emit_coalescer()
        dialog_open = state_key == 'tester' and bool(getattr(getattr(self, 'dialog', None), 'show', False))
        immediate = force or not getattr(self, 'running', False) or dialog_open

        with self._emit_lock:
            now = time.monotonic()
            last = self._last_emit_time.get(event_name, 0.0)
            elapsed = now - last

            if immediate or elapsed >= self._EMIT_COALESCE_S:
                pending = self._pending_emit_timers.pop(event_name, None)
                if pending is not None:
                    pending.cancel()
                self._last_emit_time[event_name] = now
                payload = self.state.get(state_key)
                should_emit = True
            else:
                should_emit = False
                if event_name not in self._pending_emit_timers:
                    delay = max(0.01, self._EMIT_COALESCE_S - elapsed)

                    def _flush():
                        with self._emit_lock:
                            self._pending_emit_timers.pop(event_name, None)
                            self._last_emit_time[event_name] = time.monotonic()
                            latest = self.state.get(state_key)
                        if latest is not None:
                            self.interface.emit_event(event_name, latest)

                    timer = threading.Timer(delay, _flush)
                    timer.daemon = True
                    self._pending_emit_timers[event_name] = timer
                    timer.start()

        if should_emit and payload is not None:
            self.interface.emit_event(event_name, payload)

    def _timer_update(self):
        if self.running:
            self._update_tester()
            timer = threading.Timer(0.5, self._timer_update)
            timer.daemon = True
            timer.start()

    def _update_status(self, status: str):
        self.status_str = status
        self._update_tester()
        self.logger.info(status)

    def _update_tester(self, emit=True):
        if self.test_run and self.test_run.start_date:
            if self.running:
                elapsed = datetime.now() - self.test_run.start_date
            else:
                elapsed = self.test_run.end_date - self.test_run.start_date
        else:
            elapsed = timedelta(seconds=0)

        self.state['tester'] = {
            "version": self.version,
            "fw_version": version("tester"),
            "demo_mode": bool(getattr(self, 'demo_mode', False)),
            "active_test": self.active_test,
            "name": self.name,
            "description": self.description,
            "running": self.running,
            "text": self.status_str,
            "elapsed": str(timedelta(seconds=elapsed.seconds)),
            "total": self.test_stats['total'],
            "done": self.test_stats['done'],
            "pass": self.test_stats['PASS'],
            "fail": self.test_stats['FAIL'],
            "error": self.test_stats['ERROR'],
            "skip": self.test_stats['SKIPPED'],
            "aborted": self.test_stats['ABORTED'],
            "dialog": self.dialog.encode(),
            "operator": self.current_operator,
            "serial_number": self.serial_number,
            "ui_theme": self.station_config.ui_theme,
            "setup_required": self.setup_required,
            "setup_reason": self.setup_reason,
            "setup_error": self.setup_error,
            "setup_errors": self.setup_errors,
            "setup_detail": self.setup_detail,
            "ready": not self.setup_required and not self.station_busy,
            "company_name": self.config.company_name,
            "company_logo": self._get_company_logo_handler() is not None,
            "has_manual": self._get_manual_handler() is not None,
            "manual_controls": self._visible_manual_controls(),
            "station_lock": getattr(self, "station_lock_state", None),
            "system_info": self.system_info() if hasattr(self, "system_info") else None,
            "calibration": self.calibration_snapshot() if hasattr(self, "calibration_snapshot") else None,
            "faults": self.open_faults() if hasattr(self, "open_faults") else [],
            "software": self.software_snapshot() if hasattr(self, "software_snapshot") else None,
            "downtime_prompt": getattr(self, "downtime_prompt", None),
        }
        if emit:
            self._emit_coalesced(TesterRequest.Tester.value, 'tester')

    def _update_duts(self, emit=True):
        self.state['duts'] = [d.name for d in self.duts]
        self._update_tester(emit)
        if emit:
            self.interface.emit_event(TesterRequest.State.value, self.state)

    def _update_programs(self, emit=True):
        if self.active_dut:
            self.state['programs'] = [p.name for p in self.active_dut.programs if self._program_allowed(p)]
            self.state['program_kinds'] = {
                p.name: p.kind for p in self.active_dut.programs if self._program_allowed(p)}
            self._update_tester(emit)
            if emit:
                self.interface.emit_event(TesterRequest.State.value, self.state)

    def _update_dut(self, emit=True):
        if self.active_dut:
            configs = [
                {
                    "name": c.get("name", ""),
                    "part_number": c.get("part_number", ""),
                    "revision": c.get("revision", ""),
                    "description": c.get("description", ""),
                }
                for c in (getattr(self.active_dut, 'configurations', None) or [])
            ]
            active_cfg = getattr(self, 'active_configuration', None) or {}
            self.state['dut'] = {
                "name": self.active_dut.name,
                "description": self.active_dut.description,
                "part_number": getattr(self.active_dut, 'part_number', self.active_dut.product_id),
                "product_id": self.active_dut.product_id,
                "revision": getattr(self.active_dut, 'revision', ''),
                "configurations": configs,
                "active_configuration": active_cfg.get("name", ""),
            }
            self._update_tester(emit)
            self._update_programs(emit)
            if emit:
                self.interface.emit_event(TesterRequest.ActiveDut.value, self.state['dut'])

    def _update_program(self, emit=True):
        if self.active_program:
            test_cases = []
            for ts in self.active_program.testsuites:
                if ts.setup:
                    test_cases.append({
                        "id": f"{ts.name}_setup",
                        "suite": ts.name,
                        "name": ts.setup.config.name,
                        "type": "setup",
                        "execute": not ts.setup.config.skip
                    })
                for tc in ts.testcases:
                    test_cases.append({
                        "id": f"{ts.name}_{tc.config.name}",
                        "suite": ts.name,
                        "name": tc.config.name,
                        "type": "testcase",
                        "execute": not tc.config.skip
                    })
                if ts.cleanup:
                    test_cases.append({
                        "id": f"{ts.name}_cleanup",
                        "suite": ts.name,
                        "name": ts.cleanup.config.name,
                        "type": "cleanup",
                        "execute": not ts.cleanup.config.skip
                    })

            self.state['program'] = {
                "name": self.active_program.name,
                "description": self.active_program.description,
                "attr": self.run_attr,
                "attr_schema": self.active_program.attr_schema,
                "test_cases": test_cases,
                "has_sn_generator": self.active_program.sn_generator is not None,
                "kind": self.active_program.kind,
                "needs_serial_number": self.active_program.needs_serial_input,
                "reference_units": self._program_reference_units(),
            }
            self._update_tester(emit)
            if emit:
                self.interface.emit_event(TesterRequest.ActiveProgram.value, self.state['program'])

    def _program_reference_units(self) -> list:
        """Registered reference units the active verification program can run on."""
        if self.active_program is None or self.active_program.kind != 'verification' or not self.active_dut:
            return []
        from .ReferenceUnits import units_for_dut
        return [{'serial_number': u.serial_number, 'name': u.name, 'description': u.description}
                for u in units_for_dut(getattr(self, 'reference_units', []), self.active_dut.name)]

    def _update_run(self, emit=True):
        if self.test_run:
            self.state['run'] = [t.to_dict() for t in self.test_run.test_results]
            for t in self.state['run']:
                if t['Result'] != 'UNKNOWN' and self.test_run.start_date:
                    t['Time'] = str(timedelta(seconds=(t['Time'] - self.test_run.start_date).seconds))
                else:
                    t['Time'] = str(timedelta(seconds=0))
            if emit:
                self._emit_coalesced(TesterRequest.RunState.value, 'run')
        else:
            self.state['run'] = []
            if emit:
                self._emit_coalesced(TesterRequest.RunState.value, 'run', force=True)

    def _generate_state(self) -> dict:
        self.state = {}
        emit = True
        self._update_duts(emit)
        self._update_programs(emit)
        self._update_dut(emit)
        self._update_program(emit)
        self._update_tester(emit)
        self._update_run(emit=emit)
        self.state['log'] = self.test_run.log if self.test_run else []

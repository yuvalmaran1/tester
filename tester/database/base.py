import json as std_json
from abc import ABC, abstractmethod
from typing import List, Dict, Any
from ..TestResult import TestResult
from ..TestRun import TestRun


def _framework_version() -> str:
    """Installed version of the tester package ('' when not installed)."""
    try:
        from importlib.metadata import PackageNotFoundError, version
        return version('tester')
    except Exception:
        return ''


class DatabaseInterface(ABC):
    """Abstract base class for database implementations."""

    # Text columns of the runs table added for station/environment traceability.
    # Existing databases are migrated by adding any that are missing.
    RUN_TRACE_COLS = ('station_id', 'hostname', 'framework_version', 'python_version', 'os',
                      'metadata', 'abort_reason', 'aborted_by', 'lock_status', 'lock_details',
                      'run_kind', 'calibrations', 'software', 'reference',
                      'run_uuid', 'started_at', 'ended_at')
    # Subset that can change while the run executes; rewritten by update_run_end().
    RUN_END_TRACE_COLS = ('metadata', 'abort_reason', 'aborted_by', 'calibrations', 'reference', 'ended_at')
    RUN_JSON_COLS = ('metadata', 'lock_details', 'calibrations', 'software', 'reference')

    #: Version of the database schema this framework writes, stored in the
    #: ``schema_version`` table. Bump it whenever a table, column or index is added
    #: or changed, and describe the change in doc/DATABASE_SETUP.md ("Schema reference").
    SCHEMA_VERSION = 2
    SCHEMA_VERSION_TABLE = 'schema_version'
    #: Indexes created on start-up (``CREATE INDEX IF NOT EXISTS``) in both backends.
    INDEXES = (
        ('idx_runs_run_uuid', 'runs', 'run_uuid'),
        ('idx_runs_station_start', 'runs', 'station_id, start_date'),
        ('idx_results_run_id', 'results', 'run_id'),
    )

    def _schema_version_to_store(self, stored) -> int | None:
        """The version to write after start-up migration, or None to leave the stored one.

        A database written by a newer framework is never downgraded: this station
        keeps working with the columns it knows (new columns are only ever added),
        and :meth:`schema_status` reports it as ``newer``.
        """
        try:
            stored = int(stored) if stored is not None else None
        except (TypeError, ValueError):
            stored = None
        if stored is not None and stored > self.SCHEMA_VERSION:
            print(f"WARNING: database schema version {stored} is newer than this framework's "
                  f"({self.SCHEMA_VERSION}); not migrating it. Update the tester framework.")
            return None
        return None if stored == self.SCHEMA_VERSION else self.SCHEMA_VERSION

    def schema_status(self) -> dict:
        """``{'database': n | None, 'framework': SCHEMA_VERSION, 'state': 'current' | 'older' | 'newer' | 'unknown'}``."""
        try:
            stored = self._read_schema_version()
        except Exception:
            stored = None
        if stored is None:
            state = 'unknown'
        elif stored == self.SCHEMA_VERSION:
            state = 'current'
        else:
            state = 'newer' if stored > self.SCHEMA_VERSION else 'older'
        return {'database': stored, 'framework': self.SCHEMA_VERSION, 'state': state}

    def _read_schema_version(self) -> int | None:
        """The schema version stored in the database (None when not recorded)."""
        return None

    def find_run_by_uuid(self, run_uuid: str) -> int | None:
        """``run_id`` of the run with this ``run_uuid``, or None."""
        return None

    #: ``runs.abort_reason`` of a run whose process ended before the run did.
    INTERRUPTED_REASON = 'Interrupted: the tester stopped during the run (power loss, crash or forced exit)'

    @staticmethod
    def _interrupted_end(start_date, last_result_date, started_at) -> tuple[str, str]:
        """(end_date, ended_at) for an interrupted run: its last stored result, else its start."""
        end = last_result_date or start_date
        dt = TestRun.parse_db_date(end)
        if dt is None:
            dt = TestRun.parse_db_date(start_date)
            end = start_date
        return str(end), (TestRun.iso_local(dt) if started_at and dt else '')

    def finalize_interrupted_runs(self, station_id: str) -> list:
        """Close this station's runs that never ended (ABORTED, with a reason); returns their ids."""
        return []

    def count_results(self, run_id: int) -> int:
        raise NotImplementedError

    def delete_results(self, run_id: int) -> None:
        raise NotImplementedError

    # Station health daily rollups (table ``health_daily``); see tester/StationHealth.py
    def health_add(self, station_id: str, day: str, metric: str, item: str, delta: float = 1) -> None:
        raise NotImplementedError

    def health_set(self, station_id: str, day: str, metric: str, item: str, value: float) -> None:
        raise NotImplementedError

    def list_health_daily(self, station_id: str, since_day: str = '') -> list:
        return []

    def database_size_bytes(self) -> int | None:
        return None

    @staticmethod
    def _run_trace_values(run: TestRun, cols=RUN_TRACE_COLS) -> tuple:
        values = []
        for col in cols:
            if col in DatabaseInterface.RUN_JSON_COLS:
                values.append(std_json.dumps(getattr(run, col, None) or {}, default=str))
            else:
                values.append(getattr(run, col, '') or '')
        return tuple(values)

    @staticmethod
    def _parse_run_metadata(run_dict: dict) -> None:
        for col in DatabaseInterface.RUN_JSON_COLS:
            try:
                run_dict[col] = std_json.loads(run_dict.get(col) or '{}')
            except (TypeError, ValueError):
                run_dict[col] = {}

    @abstractmethod
    def create_run(self, run: TestRun) -> int:
        """Create a new test run and return the run ID."""
        pass

    @abstractmethod
    def update_run_end(self, run: TestRun) -> None:
        """Update the end time and result of a test run."""
        pass

    @abstractmethod
    def append_result(self, result: TestResult, run_id: int) -> None:
        """Append a test result to a specific run."""
        pass

    @abstractmethod
    def get_run(self, run_id: int) -> TestRun:
        """Get a complete test run with all its results."""
        pass

    @abstractmethod
    def get_runs(self) -> str:
        """Get all test runs as JSON string."""
        pass

    @abstractmethod
    def get_available_tests(self) -> list:
        """Get list of all unique test names."""
        pass

    @abstractmethod
    def get_available_programs(self) -> list:
        """Get list of all unique program names."""
        pass

    @abstractmethod
    def get_available_duts(self) -> list:
        """Get list of all unique DUT names."""
        pass

    @abstractmethod
    def get_available_stations(self) -> list:
        """Get list of all unique station IDs."""
        pass

    @abstractmethod
    def query_test_results(self, query_params: dict) -> list:
        """Query test results with filters."""
        pass

    def _build_query_filters(self, query_params: dict, param_placeholder: str = '?') -> tuple:
        """Build query filters and parameters for test results query.

        Args:
            query_params: Dictionary containing filter parameters
            param_placeholder: Placeholder for parameters ('?' for SQLite, '%s' for PostgreSQL)

        Returns:
            Tuple of (filter_clauses, parameters)
        """
        filters = []
        params = []

        # Handle multiple selections for test names
        if query_params.get('test_names'):
            test_names = query_params['test_names'].split(',')
            placeholders = ', '.join([param_placeholder] * len(test_names))
            filters.append(f'res.name IN ({placeholders})')
            params.extend(test_names)
        elif query_params.get('test_name'):
            filters.append('res.name = ' + param_placeholder)
            params.append(query_params['test_name'])

        # Handle multiple selections for programs
        if query_params.get('programs'):
            programs = query_params['programs'].split(',')
            placeholders = ', '.join([param_placeholder] * len(programs))
            filters.append(f'r.program IN ({placeholders})')
            params.extend(programs)
        elif query_params.get('program'):
            filters.append('r.program = ' + param_placeholder)
            params.append(query_params['program'])

        # Handle multiple selections for DUTs
        if query_params.get('duts'):
            duts = query_params['duts'].split(',')
            placeholders = ', '.join([param_placeholder] * len(duts))
            filters.append(f'r.dut IN ({placeholders})')
            params.extend(duts)
        elif query_params.get('dut'):
            filters.append('r.dut = ' + param_placeholder)
            params.append(query_params['dut'])

        if query_params.get('kinds'):
            kinds = query_params['kinds'].split(',')
            placeholders = ', '.join([param_placeholder] * len(kinds))
            # Runs recorded before run_kind existed are production runs
            filters.append(f"COALESCE(NULLIF(r.run_kind, ''), 'production') IN ({placeholders})")
            params.extend(kinds)

        if query_params.get('stations'):
            stations = query_params['stations'].split(',')
            placeholders = ', '.join([param_placeholder] * len(stations))
            filters.append(f'r.station_id IN ({placeholders})')
            params.extend(stations)

        # Handle multiple selections for results
        if query_params.get('results'):
            results = query_params['results'].split(',')
            placeholders = ', '.join([param_placeholder] * len(results))
            filters.append(f'res.result IN ({placeholders})')
            params.extend(results)
        elif query_params.get('result'):
            filters.append('res.result = ' + param_placeholder)
            params.append(query_params['result'])

        if query_params.get('start_date'):
            filters.append('res.date >= ' + param_placeholder)
            params.append(query_params['start_date'] + ' 00:00:00')

        if query_params.get('end_date'):
            filters.append('res.date <= ' + param_placeholder)
            params.append(query_params['end_date'] + ' 23:59:59')

        # Always exclude setup and cleanup tests (identified by explicit role column)
        filters.append('res.role = ' + param_placeholder)
        params.append('testcase')

        return filters, params

    # ── Operator management ───────────────────────────────────────────────────

    @abstractmethod
    def list_operators(self) -> list:
        """Return all operators as a list of dicts."""
        pass

    @abstractmethod
    def get_operator_by_username(self, username: str) -> dict | None:
        """Return a single operator dict (including password_hash) or None."""
        pass

    @abstractmethod
    def add_operator(self, username: str, display_name: str, password_hash: str, role: str = 'operator') -> dict:
        """Insert a new operator and return it as a dict."""
        pass

    @abstractmethod
    def update_operator(self, operator_id: int, display_name: str, role: str, active: bool) -> dict:
        """Update display_name, role and active flag; return updated dict."""
        pass

    @abstractmethod
    def update_operator_password(self, operator_id: int, password_hash: str) -> None:
        """Replace the password hash for an operator."""
        pass

    @abstractmethod
    def delete_operator(self, operator_id: int) -> None:
        """Permanently delete an operator."""
        pass

    @abstractmethod
    def clear_runs(self) -> None:
        """Permanently delete all test runs and their results. Operators are kept."""
        pass

    @abstractmethod
    def close(self) -> None:
        """Close database connection."""
        pass

    @abstractmethod
    def __enter__(self):
        """Context manager entry."""
        pass

    @abstractmethod
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        pass

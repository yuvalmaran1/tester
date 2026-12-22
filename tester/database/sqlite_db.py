import json as std_json
import os
import pathlib
import sqlite3
from datetime import datetime
import pyjson5 as json
from contextlib import contextmanager
from typing import List, Dict, Any
from .base import DatabaseInterface, _framework_version
from ..TestResult import TestResult
from ..TestRun import TestRun
from ..TestResultFactory import TestResultFactory


class SQLiteDatabase(DatabaseInterface):
    """SQLite database implementation."""

    RUNS_TABLE = "runs"
    RUNS_COLS_DEF = "run_id integer primary key autoincrement, tester text, tester_ver text, dut text, dut_desc text, dut_product_id text, dut_image text, program text, program_desc text, start_date text, end_date text, result text, log text, attachment blob, program_modified integer, program_attr text, operator text, serial_number text, config_hash text, station_config_hash text, station_id text, hostname text, framework_version text, python_version text, os text, metadata text, abort_reason text, aborted_by text, lock_status text, lock_details text, run_kind text, calibrations text, software text, reference text, run_uuid text, started_at text, ended_at text"
    RUNS_COLS = "tester, tester_ver, dut, dut_desc, dut_product_id, dut_image, program, program_desc, start_date, end_date, result, log, attachment, program_modified, program_attr, operator, serial_number, config_hash, station_config_hash, station_id, hostname, framework_version, python_version, os, metadata, abort_reason, aborted_by, lock_status, lock_details, run_kind, calibrations, software, reference, run_uuid, started_at, ended_at"
    RUNS_REPORT_COLS = "run_id, dut, program, start_date, end_date, result, operator, serial_number, station_id, abort_reason, aborted_by, lock_status, run_kind, run_uuid, started_at, ended_at"
    RESULT_TABLE = "results"
    RESULT_COLS_DEF = "result_id integer primary key autoincrement, run_id integer, date text, suite text, name text, tolerance text, value text, unit text, result text, comment text, infoonly integer, skip integer, attr text, result_type text, role text, display text"
    RESULT_COLS = "run_id, date, suite, name, tolerance, value, unit, result, comment, infoonly, skip, attr, result_type, role, display"
    OPERATORS_TABLE = "operators"
    OPERATORS_COLS_DEF = "operator_id integer primary key autoincrement, username text unique not null, display_name text, password_hash text, role text default 'operator', active integer default 1"
    OPERATORS_COLS = "username, display_name, password_hash, role, active"
    STATION_LOCKS_TABLE = "station_locks"
    STATION_LOCKS_COLS_DEF = "station_id text primary key, locked integer not null default 0, locked_by text, locked_at text, note text, manifest text, last_seen_manifest text"
    CONFIG_HISTORY_TABLE = "config_history"
    CONFIG_HISTORY_COLS_DEF = "id integer primary key autoincrement, timestamp text not null, station_id text, operator text, event_type text not null, summary text, details text"
    MAINTENANCE_TABLE = "maintenance_operations"
    MAINTENANCE_COLS_DEF = (
        "id integer primary key autoincrement, timestamp text not null, station_id text, "
        "operator text, event_type text not null, category text, summary text, asset text, "
        "result text, run_id integer, corrects_id integer, details text"
    )
    CALIBRATION_STATE_TABLE = "calibration_state"
    CALIBRATION_STATE_COLS_DEF = "station_id text not null, cal_id text not null, state text, last_pass_run_id integer, updated_at text, primary key (station_id, cal_id)"
    HEALTH_TABLE = "health_daily"
    HEALTH_COLS_DEF = "station_id text NOT NULL, day text NOT NULL, metric text NOT NULL, item text NOT NULL DEFAULT '', value real, updated_at text, PRIMARY KEY (station_id, day, metric, item)"
    SYNC_STATE_TABLE = "sync_state"
    SYNC_STATE_COLS_DEF = "entity_type text primary key, last_synced_id integer not null default 0, last_sync_at text, last_error text"

    def __init__(self, config_string: str):
        """Initialize SQLite database connection.

        Args:
            config_string: SQLite database file path (e.g., "./test.db")
        """
        self.db_file = config_string
        self._init_tables()

    @contextmanager
    def _connect(self):
        con = sqlite3.connect(self.db_file)
        try:
            yield con
        finally:
            con.close()

    def _backup_before_migration(self) -> str | None:
        """Create a timestamped online backup of an existing SQLite DB before migrating it."""
        if not self.db_file or self.db_file == ':memory:' or not os.path.isfile(self.db_file):
            return None
        if os.path.getsize(self.db_file) == 0:
            return None
        src = pathlib.Path(self.db_file)
        ts = datetime.now().strftime('%Y%m%d_%H%M%S')
        dest = src.with_name(f"{src.stem}.pre-migration-{ts}.bak")
        self.backup_to(str(dest))
        return str(dest)

    def backup_to(self, dest_path: str) -> str:
        """Write a consistent online snapshot of the SQLite database to *dest_path*."""
        dest = pathlib.Path(dest_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as src_con:
            dst_con = sqlite3.connect(str(dest))
            try:
                src_con.backup(dst_con)
            finally:
                dst_con.close()
        return str(dest)

    def _init_tables(self):
        """Initialize database tables, backing up existing DBs before any schema migration."""
        with self._connect() as con:
            cursor = con.cursor()
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
            existing_tables = {row[0] for row in cursor.fetchall()}

            needs_migration = False
            if self.RUNS_TABLE in existing_tables:
                cursor.execute(f"PRAGMA table_info({self.RUNS_TABLE})")
                existing_run_cols = {col[1] for col in cursor.fetchall()}
                required_run_cols = {
                    'program_modified', 'program_attr', 'operator',
                    'serial_number', 'config_hash', 'station_config_hash',
                    *self.RUN_TRACE_COLS,
                }
                if not required_run_cols.issubset(existing_run_cols):
                    needs_migration = True
            if self.RESULT_TABLE in existing_tables:
                cursor.execute(f"PRAGMA table_info({self.RESULT_TABLE})")
                if not {'role', 'display'} <= {col[1] for col in cursor.fetchall()}:
                    needs_migration = True
            if self.STATION_LOCKS_TABLE in existing_tables:
                cursor.execute(f"PRAGMA table_info({self.STATION_LOCKS_TABLE})")
                if 'last_seen_manifest' not in {col[1] for col in cursor.fetchall()}:
                    needs_migration = True

        if needs_migration:
            backup_path = self._backup_before_migration()
            if backup_path:
                print(f"Created pre-migration database backup: {backup_path}")

        with self._connect() as con:
            cursor = con.cursor()

            # Create runs table
            cursor.execute(f'CREATE TABLE IF NOT EXISTS {self.RUNS_TABLE}({self.RUNS_COLS_DEF})')

            # Create results table
            cursor.execute(f'CREATE TABLE IF NOT EXISTS {self.RESULT_TABLE}({self.RESULT_COLS_DEF})')

            # Create operators table
            cursor.execute(f'CREATE TABLE IF NOT EXISTS {self.OPERATORS_TABLE}({self.OPERATORS_COLS_DEF})')

            # Create station locks, maintenance operations (unified station & maintenance log), and upstream sync state tables
            cursor.execute(f'CREATE TABLE IF NOT EXISTS {self.STATION_LOCKS_TABLE}({self.STATION_LOCKS_COLS_DEF})')
            cursor.execute(f'CREATE TABLE IF NOT EXISTS {self.MAINTENANCE_TABLE}({self.MAINTENANCE_COLS_DEF})')
            cursor.execute(f'CREATE TABLE IF NOT EXISTS {self.SYNC_STATE_TABLE}({self.SYNC_STATE_COLS_DEF})')
            cursor.execute(f'CREATE TABLE IF NOT EXISTS {self.CALIBRATION_STATE_TABLE}({self.CALIBRATION_STATE_COLS_DEF})')
            cursor.execute(f'CREATE TABLE IF NOT EXISTS {self.HEALTH_TABLE}({self.HEALTH_COLS_DEF})')
            cursor.execute(f'DROP TABLE IF EXISTS {self.CONFIG_HISTORY_TABLE}')

            cursor.execute(f"PRAGMA table_info({self.STATION_LOCKS_TABLE})")
            lock_columns = [column[1] for column in cursor.fetchall()]
            if 'last_seen_manifest' not in lock_columns:
                cursor.execute(f'ALTER TABLE {self.STATION_LOCKS_TABLE} ADD COLUMN last_seen_manifest text')

            # Check if program_modified column exists, add it if not (migration)
            cursor.execute(f"PRAGMA table_info({self.RUNS_TABLE})")
            columns = [column[1] for column in cursor.fetchall()]
            if 'program_modified' not in columns:
                cursor.execute(f'ALTER TABLE {self.RUNS_TABLE} ADD COLUMN program_modified integer')
                print("Added program_modified column to existing database")

            # Check if program_attr column exists, add it if not (migration)
            if 'program_attr' not in columns:
                cursor.execute(f'ALTER TABLE {self.RUNS_TABLE} ADD COLUMN program_attr text')
                print("Added program_attr column to existing database")

            # Check if operator column exists, add it if not (migration)
            if 'operator' not in columns:
                cursor.execute(f'ALTER TABLE {self.RUNS_TABLE} ADD COLUMN operator text')
                print("Added operator column to existing database")

            if 'serial_number' not in columns:
                cursor.execute(f'ALTER TABLE {self.RUNS_TABLE} ADD COLUMN serial_number text')
                print("Added serial_number column to existing database")
            if 'config_hash' not in columns:
                cursor.execute(f'ALTER TABLE {self.RUNS_TABLE} ADD COLUMN config_hash text')
                print("Added config_hash column to existing database")
            if 'station_config_hash' not in columns:
                cursor.execute(f'ALTER TABLE {self.RUNS_TABLE} ADD COLUMN station_config_hash text')
                print("Added station_config_hash column to existing database")
            for col in self.RUN_TRACE_COLS:
                if col not in columns:
                    cursor.execute(f'ALTER TABLE {self.RUNS_TABLE} ADD COLUMN {col} text')
                    print(f"Added {col} column to existing database")

            # Check if role column exists in results table, add it if not (migration)
            cursor.execute(f"PRAGMA table_info({self.RESULT_TABLE})")
            result_columns = [column[1] for column in cursor.fetchall()]
            if 'role' not in result_columns:
                cursor.execute(f"ALTER TABLE {self.RESULT_TABLE} ADD COLUMN role text DEFAULT 'testcase'")
                print("Added role column to existing database")
            if 'display' not in result_columns:
                cursor.execute(f"ALTER TABLE {self.RESULT_TABLE} ADD COLUMN display text")
                print("Added display column to existing database")

            for name, table, cols in self.INDEXES:
                cursor.execute(f"PRAGMA table_info({table})")
                have = {c[1] for c in cursor.fetchall()}
                if all(c.strip() in have for c in cols.split(',')):
                    cursor.execute(f'CREATE INDEX IF NOT EXISTS {name} ON {table}({cols})')

            cursor.execute(f'CREATE TABLE IF NOT EXISTS {self.SCHEMA_VERSION_TABLE}('
                           'id integer primary key check (id = 1), version integer not null, '
                           'framework_version text, updated_at text)')
            cursor.execute(f'SELECT version FROM {self.SCHEMA_VERSION_TABLE} WHERE id = 1')
            row = cursor.fetchone()
            new_version = self._schema_version_to_store(row[0] if row else None)
            if new_version is not None:
                cursor.execute(
                    f'INSERT INTO {self.SCHEMA_VERSION_TABLE}(id, version, framework_version, updated_at) '
                    'VALUES (1, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET version = excluded.version, '
                    'framework_version = excluded.framework_version, updated_at = excluded.updated_at',
                    (new_version, _framework_version(), datetime.now().astimezone().isoformat(timespec='seconds')))

            con.commit()

    def _read_schema_version(self) -> int | None:
        with self._connect() as con:
            try:
                row = con.execute(f'SELECT version FROM {self.SCHEMA_VERSION_TABLE} WHERE id = 1').fetchone()
            except sqlite3.OperationalError:
                return None
        return int(row[0]) if row else None

    def finalize_interrupted_runs(self, station_id: str) -> list:
        with self._connect() as con:
            rows = con.execute(
                f"SELECT r.run_id, r.start_date, r.started_at, (SELECT MAX(date) FROM {self.RESULT_TABLE} "
                "WHERE run_id = r.run_id AND date NOT IN ('None', '')) "
                f"FROM {self.RUNS_TABLE} r WHERE r.station_id = ? "
                "AND (r.end_date IS NULL OR r.end_date IN ('None', '')) ORDER BY r.run_id", (station_id,)).fetchall()
            for run_id, start, started_at, last in rows:
                end, ended_at = self._interrupted_end(start, last, started_at)
                con.execute(f"UPDATE {self.RUNS_TABLE} SET end_date = ?, ended_at = ?, result = 'ABORTED', "
                            "abort_reason = ? WHERE run_id = ?", (end, ended_at, self.INTERRUPTED_REASON, run_id))
            con.commit()
        return [int(r[0]) for r in rows]

    def count_results(self, run_id: int) -> int:
        with self._connect() as con:
            return int(con.execute(f'SELECT COUNT(*) FROM {self.RESULT_TABLE} WHERE run_id = ?', (run_id,)).fetchone()[0])

    def delete_results(self, run_id: int) -> None:
        with self._connect() as con:
            con.execute(f'DELETE FROM {self.RESULT_TABLE} WHERE run_id = ?', (run_id,))
            con.commit()

    def health_add(self, station_id: str, day: str, metric: str, item: str, delta: float = 1) -> None:
        """Add *delta* to a daily health counter."""
        with self._connect() as con:
            con.execute(
                f'INSERT INTO {self.HEALTH_TABLE} (station_id, day, metric, item, value, updated_at) '
                'VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(station_id, day, metric, item) DO UPDATE SET '
                'value = value + excluded.value, updated_at = excluded.updated_at',
                (station_id, day, metric, item or '', float(delta), datetime.now().isoformat(timespec='seconds')))
            con.commit()

    def health_set(self, station_id: str, day: str, metric: str, item: str, value: float) -> None:
        """Set a daily health gauge (the latest sample of the day wins)."""
        with self._connect() as con:
            con.execute(
                f'INSERT INTO {self.HEALTH_TABLE} (station_id, day, metric, item, value, updated_at) '
                'VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(station_id, day, metric, item) DO UPDATE SET '
                'value = excluded.value, updated_at = excluded.updated_at',
                (station_id, day, metric, item or '', float(value), datetime.now().isoformat(timespec='seconds')))
            con.commit()

    def list_health_daily(self, station_id: str, since_day: str = '') -> list:
        with self._connect() as con:
            rows = con.execute(
                f'SELECT day, metric, item, value, updated_at FROM {self.HEALTH_TABLE} '
                'WHERE station_id = ? AND day >= ? ORDER BY day DESC, metric, item',
                (station_id, since_day or '')).fetchall()
        return [{'day': r[0], 'metric': r[1], 'item': r[2], 'value': r[3], 'updated_at': r[4]} for r in rows]

    def database_size_bytes(self) -> int | None:
        if not self.db_file or self.db_file == ':memory:':
            return None
        total = 0
        for suffix in ('', '-wal', '-shm'):
            try:
                total += os.path.getsize(self.db_file + suffix)
            except OSError:
                pass
        return total or None

    def find_run_by_uuid(self, run_uuid: str) -> int | None:
        if not run_uuid:
            return None
        with self._connect() as con:
            row = con.execute(f'SELECT run_id FROM {self.RUNS_TABLE} WHERE run_uuid = ? LIMIT 1',
                              (run_uuid,)).fetchone()
        return int(row[0]) if row else None

    def create_run(self, run: TestRun) -> int:
        """Create a new test run and return the run ID."""
        with self._connect() as con:
            cursor = con.cursor()
            entities = (run.tester, run.tester_ver, run.dut, run.dut_desc, run.dut_product_id,
                       run.dut_image, run.program, run.program_desc, str(run.start_date),
                       str(run.end_date), str(run.result), json.dumps(run.log), run.attachment.getvalue(),
                       int(getattr(run, 'program_modified', False)), json.dumps(getattr(run, 'program_attr', {})),
                       getattr(run, 'operator', ''), getattr(run, 'serial_number', ''),
                       getattr(run, 'config_hash', ''), getattr(run, 'station_config_hash', '')) \
                + self._run_trace_values(run)
            placeholders = ','.join('?' * len(entities))
            cursor.execute(f'INSERT INTO {self.RUNS_TABLE}({self.RUNS_COLS}) VALUES({placeholders})', entities)
            run_id = cursor.lastrowid
            con.commit()
            return run_id

    def update_run_end(self, run: TestRun) -> None:
        """Update the end time and result of a test run."""
        with self._connect() as con:
            cursor = con.cursor()
            end_cols = ''.join(f', {c} = ?' for c in self.RUN_END_TRACE_COLS)
            cursor.execute(f'UPDATE {self.RUNS_TABLE} SET end_date = ?, result = ?, log = ?, attachment = ?, program_modified = ?{end_cols} WHERE run_id = ?',
                          (str(run.end_date), str(run.result), json.dumps(run.log), run.attachment.getvalue(),
                           int(getattr(run, 'program_modified', False)),
                           *self._run_trace_values(run, self.RUN_END_TRACE_COLS), run.run_id))
            con.commit()

    def append_result(self, result: TestResult, run_id: int) -> None:
        """Append a test result to a specific run."""
        with self._connect() as con:
            cursor = con.cursor()
            entities = (run_id, str(result.date), result.suite, result.name, json.dumps(result.tolerance),
                       str(result.value), result.unit, str(result.result), result.comment,
                       result.infoonly, result.skip, str(result.attr), result.result_type,
                       getattr(result, 'role', 'testcase'),
                       json.dumps(getattr(result, 'display', {}) or {}))
            cursor.execute(f'INSERT INTO {self.RESULT_TABLE}({self.RESULT_COLS}) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', entities)
            con.commit()

    def get_run(self, run_id: int) -> TestRun:
        """Get a complete test run with all its results."""
        with self._connect() as con:
            cursor = con.cursor()
            cursor.execute(f'SELECT {self.RUNS_COLS} FROM {self.RUNS_TABLE} WHERE run_id = {run_id}')
            run = cursor.fetchone()
            cursor.execute(f'SELECT {self.RESULT_COLS} FROM {self.RESULT_TABLE} WHERE run_id = {run_id}')
            results = cursor.fetchall()

            if not run:
                raise ValueError(f"Run with ID {run_id} not found")

            run_keys = self.RUNS_COLS.replace(' ', '').split(',')
            run_dict = {run_keys[i]: run[i] for i in range(len(run_keys))}
            try:
                run_dict['log'] = json.loads(run_dict['log']) if run_dict['log'] else []
            except (json.Json5DecoderException, json.Json5Exception, TypeError, ValueError):
                run_dict['log'] = []

            run_dict['program_modified'] = bool(run_dict.get('program_modified', 0))
            self._parse_run_metadata(run_dict)

            try:
                run_dict['program_attr'] = json.loads(run_dict.get('program_attr', '{}'))
            except (json.Json5DecoderException, json.Json5Exception, TypeError, ValueError):
                run_dict['program_attr'] = {}

            result_keys = self.RESULT_COLS.replace(' ', '').split(',')
            result_dicts = []
            for r in results:
                result_dicts.append({result_keys[i]: r[i] for i in range(len(result_keys))})

            test_run = TestRun.from_dict(run_dict, result_dicts)
            test_run.run_id = run_id
            return test_run

    def get_runs(self) -> str:
        """Get all test runs as JSON string."""
        with self._connect() as con:
            cursor = con.cursor()
            cursor.execute(f'SELECT {self.RUNS_REPORT_COLS} FROM {self.RUNS_TABLE}')
            runs = cursor.fetchall()

            run_keys = self.RUNS_REPORT_COLS.replace(' ', '').split(',')
            runs_dict = []
            for r in runs:
                row = {run_keys[i]: r[i] for i in range(len(run_keys))}
                row['run_kind'] = row.get('run_kind') or 'production'  # legacy runs
                runs_dict.append(row)

            return json.dumps(runs_dict)

    def get_available_tests(self) -> list:
        """Get list of all unique test names, excluding setup and cleanup tests."""
        with self._connect() as con:
            cursor = con.cursor()
            cursor.execute(f'''
                SELECT DISTINCT name FROM {self.RESULT_TABLE}
                WHERE role = 'testcase'
                ORDER BY name
            ''')
            tests = cursor.fetchall()
            return [test[0] for test in tests]

    def get_available_programs(self) -> list:
        """Get list of all unique program names."""
        with self._connect() as con:
            cursor = con.cursor()
            cursor.execute(f'SELECT DISTINCT program FROM {self.RUNS_TABLE} ORDER BY program')
            programs = cursor.fetchall()
            return [program[0] for program in programs]

    def get_available_duts(self) -> list:
        """Get list of all unique DUT names."""
        with self._connect() as con:
            cursor = con.cursor()
            cursor.execute(f'SELECT DISTINCT dut FROM {self.RUNS_TABLE} ORDER BY dut')
            duts = cursor.fetchall()
            return [dut[0] for dut in duts]

    def get_available_stations(self) -> list:
        """Get list of all unique station IDs."""
        with self._connect() as con:
            cursor = con.cursor()
            cursor.execute(f"SELECT DISTINCT station_id FROM {self.RUNS_TABLE} "
                           f"WHERE station_id IS NOT NULL AND station_id != '' ORDER BY station_id")
            return [row[0] for row in cursor.fetchall()]

    def _select(self, sql: str, params=()) -> list:
        with self._connect() as con:
            return con.execute(sql, tuple(params)).fetchall()

    def query_test_results(self, query_params: dict) -> list:
        """Query test results with filters."""
        with self._connect() as con:
            cursor = con.cursor()

            # Build the query - join results with runs to get DUT and program info
            query = f'''
                SELECT res.run_id, res.date, res.suite, res.name, res.tolerance, res.value, res.unit, res.result, res.comment, res.infoonly, res.skip, res.attr, res.result_type, res.role, res.display, r.dut, r.program, r.station_id, r.run_kind
                FROM {self.RESULT_TABLE} res
                JOIN {self.RUNS_TABLE} r ON res.run_id = r.run_id
                WHERE 1=1
            '''

            # Build filters using common method
            filters, params = self._build_query_filters(query_params, '?')

            # Add filters to query
            for filter_clause in filters:
                query += ' AND ' + filter_clause

            query += ' ORDER BY res.date DESC'

            cursor.execute(query, params)
            results = cursor.fetchall()

            # Convert to TestResult objects using TestResultFactory
            results_list = []
            result_keys = self.RESULT_COLS.replace(' ', '').split(',')

            for r in results:
                # Map result columns (first N columns are from results table)
                result_dict = {result_keys[i]: r[i] for i in range(len(result_keys))}

                # Extract DUT and program from the additional columns
                dut = r[len(result_keys)]      # DUT is the next column after result columns
                program = r[len(result_keys) + 1]  # Program is the column after DUT
                station = r[len(result_keys) + 2]
                kind = r[len(result_keys) + 3]

                # Reconstruct TestResult object
                try:
                    test_result_dict = TestResultFactory().from_dict(result_dict).to_dict()
                    # Add DUT, program, and run_id info to the result
                    test_result_dict['DUT'] = dut
                    test_result_dict['Program'] = program
                    test_result_dict['Station'] = station or ''
                    test_result_dict['Kind'] = kind or 'production'
                    test_result_dict['run_id'] = result_dict['run_id']
                    results_list.append(test_result_dict)
                except Exception as e:
                    print(f"Warning: Failed to reconstruct TestResult for {result_dict.get('name', 'unknown')}: {e}")
                    # Skip this result if reconstruction fails
                    continue

            return results_list

    # ── Operator management ───────────────────────────────────────────────────

    def list_operators(self) -> list:
        with self._connect() as con:
            cursor = con.cursor()
            cursor.execute(f'SELECT operator_id, username, display_name, role, active FROM {self.OPERATORS_TABLE} ORDER BY username')
            rows = cursor.fetchall()
            return [{'id': r[0], 'username': r[1], 'display_name': r[2], 'role': r[3], 'active': bool(r[4])} for r in rows]

    def get_operator_by_username(self, username: str) -> dict | None:
        with self._connect() as con:
            cursor = con.cursor()
            cursor.execute(f'SELECT operator_id, username, display_name, password_hash, role, active FROM {self.OPERATORS_TABLE} WHERE username = ?', (username,))
            row = cursor.fetchone()
            if not row:
                return None
            return {'id': row[0], 'username': row[1], 'display_name': row[2], 'password_hash': row[3], 'role': row[4], 'active': bool(row[5])}

    def add_operator(self, username: str, display_name: str, password_hash: str, role: str = 'operator') -> dict:
        with self._connect() as con:
            cursor = con.cursor()
            cursor.execute(f'INSERT INTO {self.OPERATORS_TABLE}({self.OPERATORS_COLS}) VALUES(?,?,?,?,?)',
                           (username, display_name, password_hash, role, 1))
            op_id = cursor.lastrowid
            con.commit()
            return {'id': op_id, 'username': username, 'display_name': display_name, 'role': role, 'active': True}

    def update_operator(self, operator_id: int, display_name: str, role: str, active: bool) -> dict:
        with self._connect() as con:
            cursor = con.cursor()
            cursor.execute(f'UPDATE {self.OPERATORS_TABLE} SET display_name=?, role=?, active=? WHERE operator_id=?',
                           (display_name, role, int(active), operator_id))
            con.commit()
            cursor.execute(f'SELECT operator_id, username, display_name, role, active FROM {self.OPERATORS_TABLE} WHERE operator_id=?', (operator_id,))
            row = cursor.fetchone()
            return {'id': row[0], 'username': row[1], 'display_name': row[2], 'role': row[3], 'active': bool(row[4])}

    def update_operator_password(self, operator_id: int, password_hash: str) -> None:
        with self._connect() as con:
            cursor = con.cursor()
            cursor.execute(f'UPDATE {self.OPERATORS_TABLE} SET password_hash=? WHERE operator_id=?', (password_hash, operator_id))
            con.commit()

    def delete_operator(self, operator_id: int) -> None:
        with self._connect() as con:
            cursor = con.cursor()
            cursor.execute(f'DELETE FROM {self.OPERATORS_TABLE} WHERE operator_id=?', (operator_id,))
            con.commit()

    def clear_runs(self) -> None:
        with self._connect() as con:
            cursor = con.cursor()
            cursor.execute(f'DELETE FROM {self.RESULT_TABLE}')
            cursor.execute(f'DELETE FROM {self.RUNS_TABLE}')
            # sqlite_sequence is kept: run ids are never reused, because the upstream sync
            # ledger, fault resolutions and the maintenance log refer to runs by id.
            con.commit()

    # ── Calibration validity ────────────────────────────────────────────────

    def get_program_runs(self, dut: str, program: str, station_id: str, limit: int = 50) -> list:
        """Newest-first summaries (run_id, start_date, end_date, result, operator) of one program's runs on a station."""
        with self._connect() as con:
            cursor = con.cursor()
            cursor.execute(
                f'SELECT run_id, start_date, end_date, result, operator FROM {self.RUNS_TABLE} '
                f'WHERE dut = ? AND program = ? AND station_id = ? ORDER BY run_id DESC LIMIT ?',
                (dut, program, station_id, int(limit)))
            return [dict(zip(('run_id', 'start_date', 'end_date', 'result', 'operator'), r))
                    for r in cursor.fetchall()]

    def count_runs_since(self, since: str, station_id: str, kinds=('production',)) -> int:
        """Number of runs of the given kinds on a station that started after *since*."""
        kinds = list(kinds)
        with self._connect() as con:
            cursor = con.cursor()
            cursor.execute(
                f"SELECT COUNT(*) FROM {self.RUNS_TABLE} WHERE station_id = ? AND start_date > ? "
                f"AND COALESCE(NULLIF(run_kind, ''), 'production') IN ({','.join('?' * len(kinds))})",
                (station_id, since, *kinds))
            return int(cursor.fetchone()[0])

    def get_maintenance_runs(self, station_id: str, start: str = '', end: str = '') -> list:
        """Calibration, self-test and verification runs of a station, newest first."""
        sql = (f"SELECT run_id, dut, program, run_kind, start_date, end_date, result, operator, serial_number FROM {self.RUNS_TABLE} WHERE station_id = ? AND COALESCE(NULLIF(run_kind, ''), 'production') != 'production'")
        params = [station_id]
        if start:
            sql += ' AND start_date >= ?'; params.append(start)
        if end:
            sql += ' AND start_date <= ?'; params.append(end)
        with self._connect() as con:
            cursor = con.cursor()
            cursor.execute(sql + ' ORDER BY run_id DESC', params)
            keys = [c.strip() for c in "run_id, dut, program, run_kind, start_date, end_date, result, operator, serial_number".split(',')]
            return [dict(zip(keys, r)) for r in cursor.fetchall()]

    def get_calibration_states(self, station_id: str) -> dict:
        with self._connect() as con:
            cursor = con.cursor()
            cursor.execute(
                f'SELECT cal_id, state, last_pass_run_id, updated_at FROM {self.CALIBRATION_STATE_TABLE} '
                f'WHERE station_id = ?', (station_id,))
            return {r[0]: {'state': r[1], 'last_pass_run_id': r[2], 'updated_at': r[3]} for r in cursor.fetchall()}

    def set_calibration_state(self, station_id: str, cal_id: str, state: str, last_pass_run_id) -> None:
        with self._connect() as con:
            cursor = con.cursor()
            cursor.execute(
                f'INSERT INTO {self.CALIBRATION_STATE_TABLE} (station_id, cal_id, state, last_pass_run_id, updated_at) '
                f'VALUES (?, ?, ?, ?, ?) ON CONFLICT(station_id, cal_id) DO UPDATE SET '
                f'state = excluded.state, last_pass_run_id = excluded.last_pass_run_id, updated_at = excluded.updated_at',
                (station_id, cal_id, state, last_pass_run_id, datetime.now().isoformat(timespec='seconds')))
            con.commit()

    def get_station_lock(self, station_id: str) -> dict | None:
        with self._connect() as con:
            cursor = con.cursor()
            cursor.execute(
                f'SELECT station_id, locked, locked_by, locked_at, note, manifest, last_seen_manifest '
                f'FROM {self.STATION_LOCKS_TABLE} WHERE station_id = ?',
                (station_id,),
            )
            row = cursor.fetchone()
            if not row:
                return None
            try:
                manifest = std_json.loads(row[5] or '{}')
            except (TypeError, ValueError):
                manifest = {}
            try:
                last_seen = std_json.loads(row[6] or '{}')
            except (TypeError, ValueError):
                last_seen = {}
            return {
                'station_id': row[0],
                'locked': bool(row[1]),
                'locked_by': row[2] or '',
                'locked_at': row[3] or '',
                'note': row[4] or '',
                'manifest': manifest,
                'last_seen_manifest': last_seen,
            }

    def set_station_lock(self, station_id: str, locked: bool, locked_by: str,
                         locked_at: str, note: str, manifest: dict) -> None:
        manifest_json = std_json.dumps(manifest or {}, default=str)
        with self._connect() as con:
            cursor = con.cursor()
            cursor.execute(
                f'INSERT INTO {self.STATION_LOCKS_TABLE} '
                f'(station_id, locked, locked_by, locked_at, note, manifest, last_seen_manifest) '
                f'VALUES (?, ?, ?, ?, ?, ?, ?) '
                f'ON CONFLICT(station_id) DO UPDATE SET '
                f'locked=excluded.locked, locked_by=excluded.locked_by, '
                f'locked_at=excluded.locked_at, note=excluded.note, '
                f'manifest=excluded.manifest, last_seen_manifest=excluded.last_seen_manifest',
                (station_id, int(locked), locked_by, locked_at, note, manifest_json, manifest_json),
            )
            con.commit()

    def update_station_lock_last_seen(self, station_id: str, manifest: dict) -> None:
        with self._connect() as con:
            cursor = con.cursor()
            cursor.execute(
                f'UPDATE {self.STATION_LOCKS_TABLE} SET last_seen_manifest = ? WHERE station_id = ?',
                (std_json.dumps(manifest or {}, default=str), station_id),
            )
            con.commit()

    def append_maintenance_operation(
        self,
        station_id: str,
        operator: str,
        event_type: str,
        summary: str,
        details: dict | None = None,
        *,
        category: str = '',
        asset: str = '',
        result: str = '',
        run_id: int | None = None,
        corrects_id: int | None = None,
        timestamp: str | None = None,
    ) -> dict:
        ts = timestamp or datetime.now().isoformat(timespec='seconds')
        det = dict(details or {})
        cat = category or str(det.get('category') or det.get('name') or '')
        ast = asset or str(det.get('asset') or '')
        res = result or str(det.get('state') or det.get('result') or '')
        rid = run_id if run_id is not None else (det.get('run_id') or det.get('last_pass_run_id'))
        cid = corrects_id if corrects_id is not None else det.get('corrects')
        details_json = std_json.dumps(det, default=str)
        with self._connect() as con:
            cursor = con.cursor()
            cursor.execute(
                f'INSERT INTO {self.MAINTENANCE_TABLE} '
                f'(timestamp, station_id, operator, event_type, category, summary, asset, result, run_id, corrects_id, details) '
                f'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                (ts, station_id, operator, event_type, cat, summary, ast, res, rid, cid, details_json),
            )
            entry_id = cursor.lastrowid
            con.commit()
            return {
                'id': entry_id,
                'timestamp': ts,
                'station_id': station_id,
                'operator': operator,
                'event_type': event_type,
                'category': cat,
                'summary': summary,
                'asset': ast,
                'result': res,
                'run_id': rid,
                'corrects_id': cid,
                'details': det,
            }

    def list_maintenance_operations(self, station_id: str | None = None, limit: int = 100) -> list:
        with self._connect() as con:
            cursor = con.cursor()
            if station_id:
                cursor.execute(
                    f'SELECT id, timestamp, station_id, operator, event_type, category, summary, asset, result, run_id, corrects_id, details '
                    f'FROM {self.MAINTENANCE_TABLE} WHERE station_id = ? '
                    f'ORDER BY id DESC LIMIT ?',
                    (station_id, int(limit)),
                )
            else:
                cursor.execute(
                    f'SELECT id, timestamp, station_id, operator, event_type, category, summary, asset, result, run_id, corrects_id, details '
                    f'FROM {self.MAINTENANCE_TABLE} ORDER BY id DESC LIMIT ?',
                    (int(limit),),
                )
            rows = []
            for r in cursor.fetchall():
                try:
                    det = std_json.loads(r[11] or '{}')
                except (TypeError, ValueError):
                    det = {}
                rows.append({
                    'id': r[0],
                    'timestamp': r[1] or '',
                    'station_id': r[2] or '',
                    'operator': r[3] or '',
                    'event_type': r[4] or '',
                    'category': r[5] or '',
                    'summary': r[6] or '',
                    'asset': r[7] or '',
                    'result': r[8] or '',
                    'run_id': r[9],
                    'corrects_id': r[10],
                    'details': det,
                })
            return rows

    def list_maintenance_operations_after(self, after_id: int) -> list:
        with self._connect() as con:
            cursor = con.cursor()
            cursor.execute(
                f'SELECT id, timestamp, station_id, operator, event_type, category, summary, asset, result, run_id, corrects_id, details '
                f'FROM {self.MAINTENANCE_TABLE} WHERE id > ? ORDER BY id ASC',
                (int(after_id),),
            )
            rows = []
            for r in cursor.fetchall():
                try:
                    det = std_json.loads(r[11] or '{}')
                except (TypeError, ValueError):
                    det = {}
                rows.append({
                    'id': r[0],
                    'timestamp': r[1] or '',
                    'station_id': r[2] or '',
                    'operator': r[3] or '',
                    'event_type': r[4] or '',
                    'category': r[5] or '',
                    'summary': r[6] or '',
                    'asset': r[7] or '',
                    'result': r[8] or '',
                    'run_id': r[9],
                    'corrects_id': r[10],
                    'details': det,
                })
            return rows

    def append_config_history(self, station_id: str, operator: str, event_type: str,
                              summary: str, details: dict | None = None) -> dict:
        return self.append_maintenance_operation(station_id, operator, event_type, summary, details)

    def list_config_history(self, station_id: str | None = None, limit: int = 100) -> list:
        return self.list_maintenance_operations(station_id=station_id, limit=limit)

    def get_sync_cursor(self, entity_type: str) -> dict:
        with self._connect() as con:
            cursor = con.cursor()
            cursor.execute(
                f'SELECT last_synced_id, last_sync_at, last_error '
                f'FROM {self.SYNC_STATE_TABLE} WHERE entity_type = ?',
                (entity_type,),
            )
            row = cursor.fetchone()
            if not row:
                return {'last_synced_id': 0, 'last_sync_at': '', 'last_error': ''}
            return {'last_synced_id': int(row[0] or 0), 'last_sync_at': row[1] or '', 'last_error': row[2] or ''}

    def set_sync_cursor(self, entity_type: str, last_synced_id: int, last_error: str = '') -> None:
        ts = datetime.now().isoformat(timespec='seconds')
        with self._connect() as con:
            cursor = con.cursor()
            cursor.execute(
                f'INSERT INTO {self.SYNC_STATE_TABLE} (entity_type, last_synced_id, last_sync_at, last_error) '
                f'VALUES (?, ?, ?, ?) '
                f'ON CONFLICT(entity_type) DO UPDATE SET '
                f'last_synced_id=excluded.last_synced_id, last_sync_at=excluded.last_sync_at, '
                f'last_error=excluded.last_error',
                (entity_type, int(last_synced_id), ts, last_error),
            )
            con.commit()

    def list_completed_run_ids_after(self, after_run_id: int) -> list:
        with self._connect() as con:
            cursor = con.cursor()
            cursor.execute(
                f"SELECT run_id FROM {self.RUNS_TABLE} "
                f"WHERE run_id > ? AND end_date IS NOT NULL AND end_date NOT IN ('None', '') "
                f"ORDER BY run_id ASC",
                (int(after_run_id),),
            )
            return [int(r[0]) for r in cursor.fetchall()]

    def list_completed_run_keys(self) -> list:
        """``(run_id, run_uuid, start_date)`` of every completed run, to compare with the upstream ledger."""
        with self._connect() as con:
            rows = con.execute(
                f"SELECT run_id, run_uuid, start_date FROM {self.RUNS_TABLE} "
                "WHERE end_date IS NOT NULL AND end_date NOT IN ('None', '') ORDER BY run_id").fetchall()
        return [(int(r[0]), r[1] or '', r[2] or '') for r in rows]

    def max_run_id(self) -> int:
        with self._connect() as con:
            return int(con.execute(f'SELECT COALESCE(MAX(run_id), 0) FROM {self.RUNS_TABLE}').fetchone()[0])

    def list_config_history_after(self, after_id: int) -> list:
        return self.list_maintenance_operations_after(after_id)

    def close(self) -> None:
        """Close database connection (no-op for SQLite as we use context managers)."""
        pass

    def __enter__(self):
        """Context manager entry."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        self.close()

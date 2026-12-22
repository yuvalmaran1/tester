import json as std_json
from datetime import datetime
import psycopg2
import psycopg2.pool
import pyjson5 as json
from urllib.parse import urlparse, parse_qs
from typing import List, Dict, Any, Optional
from .base import DatabaseInterface, _framework_version
from ..TestResult import TestResult
from ..TestRun import TestRun


class PostgreSQLDatabase(DatabaseInterface):
    """PostgreSQL database implementation with connection pooling."""

    RUNS_TABLE = "runs"
    RUNS_COLS_DEF = "run_id SERIAL PRIMARY KEY, tester TEXT, tester_ver TEXT, dut TEXT, dut_desc TEXT, dut_product_id TEXT, dut_image TEXT, program TEXT, program_desc TEXT, start_date TEXT, end_date TEXT, result TEXT, log TEXT, attachment BYTEA, program_modified BOOLEAN, program_attr TEXT, operator TEXT, serial_number TEXT, config_hash TEXT, station_config_hash TEXT, station_id TEXT, hostname TEXT, framework_version TEXT, python_version TEXT, os TEXT, metadata TEXT, abort_reason TEXT, aborted_by TEXT, lock_status TEXT, lock_details TEXT, run_kind TEXT, calibrations TEXT, software TEXT, reference TEXT, run_uuid TEXT, started_at TEXT, ended_at TEXT"
    RUNS_COLS = "tester, tester_ver, dut, dut_desc, dut_product_id, dut_image, program, program_desc, start_date, end_date, result, log, attachment, program_modified, program_attr, operator, serial_number, config_hash, station_config_hash, station_id, hostname, framework_version, python_version, os, metadata, abort_reason, aborted_by, lock_status, lock_details, run_kind, calibrations, software, reference, run_uuid, started_at, ended_at"
    RUNS_REPORT_COLS = "run_id, dut, program, start_date, end_date, result, operator, serial_number, station_id, abort_reason, aborted_by, lock_status, run_kind, run_uuid, started_at, ended_at"
    RESULT_TABLE = "results"
    RESULT_COLS_DEF = "result_id SERIAL PRIMARY KEY, run_id INTEGER, date TEXT, suite TEXT, name TEXT, tolerance TEXT, value TEXT, unit TEXT, result TEXT, comment TEXT, infoonly INTEGER, skip INTEGER, attr TEXT, result_type TEXT, role TEXT, display TEXT"
    RESULT_COLS = "run_id, date, suite, name, tolerance, value, unit, result, comment, infoonly, skip, attr, result_type, role, display"
    OPERATORS_TABLE = "operators"
    OPERATORS_COLS_DEF = "operator_id SERIAL PRIMARY KEY, username TEXT UNIQUE NOT NULL, display_name TEXT, password_hash TEXT, role TEXT DEFAULT 'operator', active BOOLEAN DEFAULT TRUE"
    OPERATORS_COLS = "username, display_name, password_hash, role, active"
    STATION_LOCKS_TABLE = "station_locks"
    STATION_LOCKS_COLS_DEF = "station_id TEXT PRIMARY KEY, locked BOOLEAN NOT NULL DEFAULT FALSE, locked_by TEXT, locked_at TEXT, note TEXT, manifest TEXT, last_seen_manifest TEXT"
    CONFIG_HISTORY_TABLE = "config_history"
    CONFIG_HISTORY_COLS_DEF = "id SERIAL PRIMARY KEY, timestamp TEXT NOT NULL, station_id TEXT, operator TEXT, event_type TEXT NOT NULL, summary TEXT, details TEXT"
    MAINTENANCE_TABLE = "maintenance_operations"
    MAINTENANCE_COLS_DEF = (
        "id SERIAL PRIMARY KEY, timestamp TEXT NOT NULL, station_id TEXT, operator TEXT, "
        "event_type TEXT NOT NULL, category TEXT, summary TEXT, asset TEXT, result TEXT, "
        "run_id INTEGER, corrects_id INTEGER, details TEXT"
    )
    CALIBRATION_STATE_TABLE = "calibration_state"
    CALIBRATION_STATE_COLS_DEF = "station_id TEXT NOT NULL, cal_id TEXT NOT NULL, state TEXT, last_pass_run_id INTEGER, updated_at TEXT, PRIMARY KEY (station_id, cal_id)"
    HEALTH_TABLE = "health_daily"
    HEALTH_COLS_DEF = "station_id TEXT NOT NULL, day TEXT NOT NULL, metric TEXT NOT NULL, item TEXT NOT NULL DEFAULT '', value DOUBLE PRECISION, updated_at TEXT, PRIMARY KEY (station_id, day, metric, item)"

    def __init__(self, config_string: str):
        """Initialize PostgreSQL database connection.

        Args:
            config_string: PostgreSQL connection string (e.g., "postgresql://user:pass@host:port/db")
        """
        self.config = self._parse_connection_string(config_string)
        self.pool = None
        self._init_connection_pool()
        self._init_tables()

    def _parse_connection_string(self, config_string: str) -> Dict[str, Any]:
        """Parse PostgreSQL connection string."""
        parsed = urlparse(config_string)
        query_params = parse_qs(parsed.query)

        config = {
            'host': parsed.hostname,
            'port': parsed.port or 5432,
            'database': parsed.path[1:],  # Remove leading slash
            'user': parsed.username,
            'password': parsed.password,
        }

        # Add query parameters
        for key, value in query_params.items():
            if len(value) == 1:
                config[key] = value[0]
            else:
                config[key] = value

        return config

    def _init_connection_pool(self):
        """Initialize connection pool."""
        try:
            self.pool = psycopg2.pool.SimpleConnectionPool(
                minconn=1,
                maxconn=5,  # Adjust based on your needs
                **self.config
            )
        except psycopg2.Error as e:
            raise ConnectionError(f"Failed to connect to PostgreSQL database: {e}")

    def _get_connection(self):
        """Get a connection from the pool."""
        if not self.pool:
            raise ConnectionError("Database connection pool not initialized")
        return self.pool.getconn()

    def _return_connection(self, conn):
        """Return a connection to the pool."""
        if self.pool:
            self.pool.putconn(conn)

    def _init_tables(self):
        """Initialize database tables."""
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                # Create runs table
                cursor.execute(f'CREATE TABLE IF NOT EXISTS {self.RUNS_TABLE}({self.RUNS_COLS_DEF})')

                # Create results table
                cursor.execute(f'CREATE TABLE IF NOT EXISTS {self.RESULT_TABLE}({self.RESULT_COLS_DEF})')

                # Create operators table
                cursor.execute(f'CREATE TABLE IF NOT EXISTS {self.OPERATORS_TABLE}({self.OPERATORS_COLS_DEF})')

                # Create station locks, maintenance operations, and calibration tables
                cursor.execute(f'CREATE TABLE IF NOT EXISTS {self.STATION_LOCKS_TABLE}({self.STATION_LOCKS_COLS_DEF})')
                cursor.execute(f'CREATE TABLE IF NOT EXISTS {self.MAINTENANCE_TABLE}({self.MAINTENANCE_COLS_DEF})')
                cursor.execute(f'CREATE TABLE IF NOT EXISTS {self.CALIBRATION_STATE_TABLE}({self.CALIBRATION_STATE_COLS_DEF})')
                cursor.execute(f'CREATE TABLE IF NOT EXISTS {self.HEALTH_TABLE}({self.HEALTH_COLS_DEF})')
                cursor.execute(f'DROP TABLE IF EXISTS {self.CONFIG_HISTORY_TABLE}')

                def col_exists(table, col):
                    cursor.execute(f"""
                        SELECT column_name FROM information_schema.columns
                        WHERE table_name = '{table}' AND column_name = '{col}'
                    """)
                    return cursor.fetchone() is not None

                if not col_exists(self.RUNS_TABLE, 'program_modified'):
                    cursor.execute(f'ALTER TABLE {self.RUNS_TABLE} ADD COLUMN program_modified BOOLEAN')
                    print("Added program_modified column to existing PostgreSQL database")

                if not col_exists(self.RUNS_TABLE, 'program_attr'):
                    cursor.execute(f'ALTER TABLE {self.RUNS_TABLE} ADD COLUMN program_attr TEXT')
                    print("Added program_attr column to existing PostgreSQL database")

                if not col_exists(self.RUNS_TABLE, 'operator'):
                    cursor.execute(f'ALTER TABLE {self.RUNS_TABLE} ADD COLUMN operator TEXT')
                    print("Added operator column to existing PostgreSQL database")

                if not col_exists(self.RESULT_TABLE, 'role'):
                    cursor.execute(f"ALTER TABLE {self.RESULT_TABLE} ADD COLUMN role TEXT DEFAULT 'testcase'")
                    print("Added role column to existing PostgreSQL database")

                if not col_exists(self.RESULT_TABLE, 'display'):
                    cursor.execute(f'ALTER TABLE {self.RESULT_TABLE} ADD COLUMN display TEXT')
                    print("Added display column to existing PostgreSQL database")

                if not col_exists(self.RUNS_TABLE, 'serial_number'):
                    cursor.execute(f'ALTER TABLE {self.RUNS_TABLE} ADD COLUMN serial_number TEXT')
                    print("Added serial_number column to existing PostgreSQL database")
                if not col_exists(self.RUNS_TABLE, 'config_hash'):
                    cursor.execute(f'ALTER TABLE {self.RUNS_TABLE} ADD COLUMN config_hash TEXT')
                    print("Added config_hash column to existing PostgreSQL database")
                if not col_exists(self.RUNS_TABLE, 'station_config_hash'):
                    cursor.execute(f'ALTER TABLE {self.RUNS_TABLE} ADD COLUMN station_config_hash TEXT')
                    print("Added station_config_hash column to existing PostgreSQL database")
                for col in self.RUN_TRACE_COLS:
                    if not col_exists(self.RUNS_TABLE, col):
                        cursor.execute(f'ALTER TABLE {self.RUNS_TABLE} ADD COLUMN {col} TEXT')
                        print(f"Added {col} column to existing PostgreSQL database")

                for name, table, cols in self.INDEXES:
                    if all(col_exists(table, c.strip()) for c in cols.split(',')):
                        cursor.execute(f'CREATE INDEX IF NOT EXISTS {name} ON {table}({cols})')

                cursor.execute(f'CREATE TABLE IF NOT EXISTS {self.SCHEMA_VERSION_TABLE}('
                               'id INTEGER PRIMARY KEY CHECK (id = 1), version INTEGER NOT NULL, '
                               'framework_version TEXT, updated_at TEXT)')
                cursor.execute(f'SELECT version FROM {self.SCHEMA_VERSION_TABLE} WHERE id = 1')
                row = cursor.fetchone()
                new_version = self._schema_version_to_store(row[0] if row else None)
                if new_version is not None:
                    # GREATEST: two stations upgrading at once never lower each other's version
                    cursor.execute(
                        f'INSERT INTO {self.SCHEMA_VERSION_TABLE}(id, version, framework_version, updated_at) '
                        'VALUES (1, %s, %s, %s) ON CONFLICT (id) DO UPDATE SET '
                        f'version = GREATEST({self.SCHEMA_VERSION_TABLE}.version, EXCLUDED.version), '
                        'framework_version = EXCLUDED.framework_version, updated_at = EXCLUDED.updated_at',
                        (new_version, _framework_version(), datetime.now().astimezone().isoformat(timespec='seconds')))

                conn.commit()
        finally:
            self._return_connection(conn)

    def _read_schema_version(self) -> int | None:
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT to_regclass(%s)", (self.SCHEMA_VERSION_TABLE,))
                if cursor.fetchone()[0] is None:
                    return None
                cursor.execute(f'SELECT version FROM {self.SCHEMA_VERSION_TABLE} WHERE id = 1')
                row = cursor.fetchone()
                return int(row[0]) if row else None
        finally:
            self._return_connection(conn)

    def finalize_interrupted_runs(self, station_id: str) -> list:
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    f"SELECT r.run_id, r.start_date, r.started_at, (SELECT MAX(date) FROM {self.RESULT_TABLE} "
                    "WHERE run_id = r.run_id AND date NOT IN ('None', '')) "
                    f"FROM {self.RUNS_TABLE} r WHERE r.station_id = %s "
                    "AND (r.end_date IS NULL OR r.end_date IN ('None', '')) ORDER BY r.run_id", (station_id,))
                rows = cursor.fetchall()
                for run_id, start, started_at, last in rows:
                    end, ended_at = self._interrupted_end(start, last, started_at)
                    cursor.execute(f"UPDATE {self.RUNS_TABLE} SET end_date = %s, ended_at = %s, result = 'ABORTED', "
                                   "abort_reason = %s WHERE run_id = %s",
                                   (end, ended_at, self.INTERRUPTED_REASON, run_id))
                conn.commit()
        finally:
            self._return_connection(conn)
        return [int(r[0]) for r in rows]

    def count_results(self, run_id: int) -> int:
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(f'SELECT COUNT(*) FROM {self.RESULT_TABLE} WHERE run_id = %s', (run_id,))
                return int(cursor.fetchone()[0])
        finally:
            self._return_connection(conn)

    def delete_results(self, run_id: int) -> None:
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(f'DELETE FROM {self.RESULT_TABLE} WHERE run_id = %s', (run_id,))
                conn.commit()
        finally:
            self._return_connection(conn)

    def _health_upsert(self, station_id, day, metric, item, value, add: bool) -> None:
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    f'INSERT INTO {self.HEALTH_TABLE} (station_id, day, metric, item, value, updated_at) '
                    'VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (station_id, day, metric, item) DO UPDATE SET '
                    + (f'value = {self.HEALTH_TABLE}.value + EXCLUDED.value' if add else 'value = EXCLUDED.value')
                    + ', updated_at = EXCLUDED.updated_at',
                    (station_id, day, metric, item or '', float(value), datetime.now().isoformat(timespec='seconds')))
                conn.commit()
        finally:
            self._return_connection(conn)

    def health_add(self, station_id: str, day: str, metric: str, item: str, delta: float = 1) -> None:
        """Add *delta* to a daily health counter."""
        self._health_upsert(station_id, day, metric, item, delta, add=True)

    def health_set(self, station_id: str, day: str, metric: str, item: str, value: float) -> None:
        """Set a daily health gauge (the latest sample of the day wins)."""
        self._health_upsert(station_id, day, metric, item, value, add=False)

    def list_health_daily(self, station_id: str, since_day: str = '') -> list:
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    f'SELECT day, metric, item, value, updated_at FROM {self.HEALTH_TABLE} '
                    'WHERE station_id = %s AND day >= %s ORDER BY day DESC, metric, item',
                    (station_id, since_day or ''))
                rows = cursor.fetchall()
        finally:
            self._return_connection(conn)
        return [{'day': r[0], 'metric': r[1], 'item': r[2], 'value': r[3], 'updated_at': r[4]} for r in rows]

    def database_size_bytes(self) -> int | None:
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute('SELECT pg_database_size(current_database())')
                return int(cursor.fetchone()[0])
        except Exception:
            return None
        finally:
            self._return_connection(conn)

    def find_run_by_uuid(self, run_uuid: str) -> int | None:
        if not run_uuid:
            return None
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(f'SELECT run_id FROM {self.RUNS_TABLE} WHERE run_uuid = %s LIMIT 1', (run_uuid,))
                row = cursor.fetchone()
                return int(row[0]) if row else None
        finally:
            self._return_connection(conn)

    def create_run(self, run: TestRun) -> int:
        """Create a new test run and return the run ID."""
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                entities = (run.tester, run.tester_ver, run.dut, run.dut_desc, run.dut_product_id,
                           run.dut_image, run.program, run.program_desc, run.start_date,
                           run.end_date, str(run.result), json.dumps(run.log), run.attachment.getvalue(),
                           getattr(run, 'program_modified', False), json.dumps(getattr(run, 'program_attr', {})),
                           getattr(run, 'operator', ''), getattr(run, 'serial_number', ''),
                           getattr(run, 'config_hash', ''), getattr(run, 'station_config_hash', '')) \
                    + self._run_trace_values(run)
                placeholders = ','.join(['%s'] * len(entities))
                cursor.execute(f'INSERT INTO {self.RUNS_TABLE}({self.RUNS_COLS}) VALUES({placeholders}) RETURNING run_id', entities)
                run_id = cursor.fetchone()[0]
                conn.commit()
                return run_id
        finally:
            self._return_connection(conn)

    def update_run_end(self, run: TestRun) -> None:
        """Update the end time and result of a test run."""
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                end_cols = ''.join(f', {c} = %s' for c in self.RUN_END_TRACE_COLS)
                cursor.execute(f'UPDATE {self.RUNS_TABLE} SET end_date = %s, result = %s, log = %s, attachment = %s, program_modified = %s{end_cols} WHERE run_id = %s',
                              (run.end_date, str(run.result), json.dumps(run.log), run.attachment.getvalue(),
                               getattr(run, 'program_modified', False),
                               *self._run_trace_values(run, self.RUN_END_TRACE_COLS), run.run_id))
                conn.commit()
        finally:
            self._return_connection(conn)

    def append_result(self, result: TestResult, run_id: int) -> None:
        """Append a test result to a specific run."""
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                entities = (run_id, result.date, result.suite, result.name, json.dumps(result.tolerance),
                           str(result.value), result.unit, str(result.result), result.comment,
                           result.infoonly, result.skip, str(result.attr), result.result_type,
                           getattr(result, 'role', 'testcase'),
                       json.dumps(getattr(result, 'display', {}) or {}))
                cursor.execute(f'INSERT INTO {self.RESULT_TABLE}({self.RESULT_COLS}) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)', entities)
                conn.commit()
        finally:
            self._return_connection(conn)

    def get_run(self, run_id: int) -> TestRun:
        """Get a complete test run with all its results."""
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(f'SELECT {self.RUNS_COLS} FROM {self.RUNS_TABLE} WHERE run_id = %s', (run_id,))
                run = cursor.fetchone()
                cursor.execute(f'SELECT {self.RESULT_COLS} FROM {self.RESULT_TABLE} WHERE run_id = %s', (run_id,))
                results = cursor.fetchall()

                if not run:
                    raise ValueError(f"Run with ID {run_id} not found")

                run_keys = self.RUNS_COLS.replace(' ', '').split(',')
                run_dict = {run_keys[i]: run[i] for i in range(len(run_keys))}
                try:
                    run_dict['log'] = json.loads(run_dict['log']) if run_dict['log'] else []
                except (json.Json5DecoderException, json.Json5Exception, TypeError, ValueError):
                    run_dict['log'] = []

                run_dict['program_modified'] = bool(run_dict.get('program_modified', False))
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
        finally:
            self._return_connection(conn)

    def get_runs(self) -> str:
        """Get all test runs as JSON string."""
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(f'SELECT {self.RUNS_REPORT_COLS} FROM {self.RUNS_TABLE}')
                runs = cursor.fetchall()

                run_keys = self.RUNS_REPORT_COLS.replace(' ', '').split(',')
                runs_dict = []
                for r in runs:
                    row = {run_keys[i]: r[i] for i in range(len(run_keys))}
                    row['run_kind'] = row.get('run_kind') or 'production'  # legacy runs
                    runs_dict.append(row)

                return json.dumps(runs_dict)
        finally:
            self._return_connection(conn)

    def get_available_tests(self) -> list:
        """Get list of all unique test names, excluding setup and cleanup tests."""
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(f'''
                    SELECT DISTINCT name FROM {self.RESULT_TABLE}
                    WHERE role = 'testcase'
                    ORDER BY name
                ''')
                tests = cursor.fetchall()
                return [test[0] for test in tests]
        finally:
            self._return_connection(conn)

    def get_available_programs(self) -> list:
        """Get list of all unique program names."""
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(f'SELECT DISTINCT program FROM {self.RUNS_TABLE} ORDER BY program')
                programs = cursor.fetchall()
                return [program[0] for program in programs]
        finally:
            self._return_connection(conn)

    def get_available_duts(self) -> list:
        """Get list of all unique DUT names."""
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(f'SELECT DISTINCT dut FROM {self.RUNS_TABLE} ORDER BY dut')
                duts = cursor.fetchall()
                return [dut[0] for dut in duts]
        finally:
            self._return_connection(conn)

    def get_available_stations(self) -> list:
        """Get list of all unique station IDs."""
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(f"SELECT DISTINCT station_id FROM {self.RUNS_TABLE} "
                               f"WHERE station_id IS NOT NULL AND station_id != '' ORDER BY station_id")
                return [row[0] for row in cursor.fetchall()]
        finally:
            self._return_connection(conn)

    def _select(self, sql: str, params=()) -> list:
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(sql.replace('%', '%%').replace('?', '%s'), tuple(params))
                rows = cursor.fetchall()
            conn.commit()
            return rows
        except Exception:
            conn.rollback()
            raise
        finally:
            self._return_connection(conn)

    def query_test_results(self, query_params: dict) -> list:
        """Query test results with filters."""
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                # Build the query - join results with runs to get DUT and program info
                query = f'''
                    SELECT res.run_id, res.date, res.suite, res.name, res.tolerance, res.value, res.unit, res.result, res.comment, res.infoonly, res.skip, res.attr, res.result_type, res.role, res.display, r.dut, r.program, r.station_id, r.run_kind
                    FROM {self.RESULT_TABLE} res
                    JOIN {self.RUNS_TABLE} r ON res.run_id = r.run_id
                    WHERE 1=1
                '''

                # Build filters using common method
                filters, params = self._build_query_filters(query_params, '%s')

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
                        from ..TestResultFactory import TestResultFactory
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
        finally:
            self._return_connection(conn)

    # ── Operator management ───────────────────────────────────────────────────

    def list_operators(self) -> list:
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(f'SELECT operator_id, username, display_name, role, active FROM {self.OPERATORS_TABLE} ORDER BY username')
                rows = cursor.fetchall()
                return [{'id': r[0], 'username': r[1], 'display_name': r[2], 'role': r[3], 'active': bool(r[4])} for r in rows]
        finally:
            self._return_connection(conn)

    def get_operator_by_username(self, username: str) -> dict | None:
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(f'SELECT operator_id, username, display_name, password_hash, role, active FROM {self.OPERATORS_TABLE} WHERE username = %s', (username,))
                row = cursor.fetchone()
                if not row:
                    return None
                return {'id': row[0], 'username': row[1], 'display_name': row[2], 'password_hash': row[3], 'role': row[4], 'active': bool(row[5])}
        finally:
            self._return_connection(conn)

    def add_operator(self, username: str, display_name: str, password_hash: str, role: str = 'operator') -> dict:
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(f'INSERT INTO {self.OPERATORS_TABLE}({self.OPERATORS_COLS}) VALUES(%s,%s,%s,%s,%s) RETURNING operator_id',
                               (username, display_name, password_hash, role, True))
                op_id = cursor.fetchone()[0]
                conn.commit()
                return {'id': op_id, 'username': username, 'display_name': display_name, 'role': role, 'active': True}
        finally:
            self._return_connection(conn)

    def update_operator(self, operator_id: int, display_name: str, role: str, active: bool) -> dict:
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(f'UPDATE {self.OPERATORS_TABLE} SET display_name=%s, role=%s, active=%s WHERE operator_id=%s',
                               (display_name, role, active, operator_id))
                cursor.execute(f'SELECT operator_id, username, display_name, role, active FROM {self.OPERATORS_TABLE} WHERE operator_id=%s', (operator_id,))
                row = cursor.fetchone()
                conn.commit()
                return {'id': row[0], 'username': row[1], 'display_name': row[2], 'role': row[3], 'active': bool(row[4])}
        finally:
            self._return_connection(conn)

    def update_operator_password(self, operator_id: int, password_hash: str) -> None:
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(f'UPDATE {self.OPERATORS_TABLE} SET password_hash=%s WHERE operator_id=%s', (password_hash, operator_id))
                conn.commit()
        finally:
            self._return_connection(conn)

    def delete_operator(self, operator_id: int) -> None:
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(f'DELETE FROM {self.OPERATORS_TABLE} WHERE operator_id=%s', (operator_id,))
                conn.commit()
        finally:
            self._return_connection(conn)

    def clear_runs(self) -> None:
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(f'TRUNCATE {self.RESULT_TABLE}, {self.RUNS_TABLE} CONTINUE IDENTITY')
                conn.commit()
        finally:
            self._return_connection(conn)

    # ── Calibration validity ────────────────────────────────────────────────

    def _calib_fetch(self, sql: str, params: tuple):
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(sql, params)
                return cursor.fetchall()
        finally:
            self._return_connection(conn)

    def get_program_runs(self, dut: str, program: str, station_id: str, limit: int = 50) -> list:
        """Newest-first summaries (run_id, start_date, end_date, result, operator) of one program's runs on a station."""
        rows = self._calib_fetch(
            f'SELECT run_id, start_date, end_date, result, operator FROM {self.RUNS_TABLE} '
            f'WHERE dut = %s AND program = %s AND station_id = %s ORDER BY run_id DESC LIMIT %s',
            (dut, program, station_id, int(limit)))
        return [dict(zip(('run_id', 'start_date', 'end_date', 'result', 'operator'), r)) for r in rows]

    def count_runs_since(self, since: str, station_id: str, kinds=('production',)) -> int:
        """Number of runs of the given kinds on a station that started after *since*."""
        kinds = list(kinds)
        rows = self._calib_fetch(
            f"SELECT COUNT(*) FROM {self.RUNS_TABLE} WHERE station_id = %s AND start_date > %s "
            f"AND COALESCE(NULLIF(run_kind, ''), 'production') IN ({','.join(['%s'] * len(kinds))})",
            (station_id, since, *kinds))
        return int(rows[0][0])

    def get_maintenance_runs(self, station_id: str, start: str = '', end: str = '') -> list:
        """Calibration, self-test and verification runs of a station, newest first."""
        sql = (f"SELECT run_id, dut, program, run_kind, start_date, end_date, result, operator, serial_number FROM {self.RUNS_TABLE} WHERE station_id = %s AND COALESCE(NULLIF(run_kind, ''), 'production') != 'production'")
        params = [station_id]
        if start:
            sql += ' AND start_date >= %s'; params.append(start)
        if end:
            sql += ' AND start_date <= %s'; params.append(end)
        rows = self._calib_fetch(sql + ' ORDER BY run_id DESC', tuple(params))
        keys = [c.strip() for c in "run_id, dut, program, run_kind, start_date, end_date, result, operator, serial_number".split(',')]
        return [dict(zip(keys, r)) for r in rows]

    def get_calibration_states(self, station_id: str) -> dict:
        rows = self._calib_fetch(
            f'SELECT cal_id, state, last_pass_run_id, updated_at FROM {self.CALIBRATION_STATE_TABLE} '
            f'WHERE station_id = %s', (station_id,))
        return {r[0]: {'state': r[1], 'last_pass_run_id': r[2], 'updated_at': r[3]} for r in rows}

    def set_calibration_state(self, station_id: str, cal_id: str, state: str, last_pass_run_id) -> None:
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    f'INSERT INTO {self.CALIBRATION_STATE_TABLE} (station_id, cal_id, state, last_pass_run_id, updated_at) '
                    f'VALUES (%s, %s, %s, %s, %s) ON CONFLICT (station_id, cal_id) DO UPDATE SET '
                    f'state = EXCLUDED.state, last_pass_run_id = EXCLUDED.last_pass_run_id, updated_at = EXCLUDED.updated_at',
                    (station_id, cal_id, state, last_pass_run_id, datetime.now().isoformat(timespec='seconds')))
                conn.commit()
        finally:
            self._return_connection(conn)

    def get_station_lock(self, station_id: str) -> dict | None:
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    f'SELECT station_id, locked, locked_by, locked_at, note, manifest, last_seen_manifest '
                    f'FROM {self.STATION_LOCKS_TABLE} WHERE station_id = %s',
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
        finally:
            self._return_connection(conn)

    def set_station_lock(self, station_id: str, locked: bool, locked_by: str,
                         locked_at: str, note: str, manifest: dict) -> None:
        manifest_json = std_json.dumps(manifest or {}, default=str)
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    f'INSERT INTO {self.STATION_LOCKS_TABLE} '
                    f'(station_id, locked, locked_by, locked_at, note, manifest, last_seen_manifest) '
                    f'VALUES (%s, %s, %s, %s, %s, %s, %s) '
                    f'ON CONFLICT (station_id) DO UPDATE SET '
                    f'locked=EXCLUDED.locked, locked_by=EXCLUDED.locked_by, '
                    f'locked_at=EXCLUDED.locked_at, note=EXCLUDED.note, '
                    f'manifest=EXCLUDED.manifest, last_seen_manifest=EXCLUDED.last_seen_manifest',
                    (station_id, bool(locked), locked_by, locked_at, note, manifest_json, manifest_json),
                )
                conn.commit()
        finally:
            self._return_connection(conn)

    def update_station_lock_last_seen(self, station_id: str, manifest: dict) -> None:
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    f'UPDATE {self.STATION_LOCKS_TABLE} SET last_seen_manifest = %s WHERE station_id = %s',
                    (std_json.dumps(manifest or {}, default=str), station_id),
                )
                conn.commit()
        finally:
            self._return_connection(conn)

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
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    f'INSERT INTO {self.MAINTENANCE_TABLE} '
                    f'(timestamp, station_id, operator, event_type, category, summary, asset, result, run_id, corrects_id, details) '
                    f'VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id',
                    (ts, station_id, operator, event_type, cat, summary, ast, res, rid, cid, details_json),
                )
                entry_id = cursor.fetchone()[0]
                conn.commit()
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
        finally:
            self._return_connection(conn)

    def list_maintenance_operations(self, station_id: str | None = None, limit: int = 100) -> list:
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                if station_id:
                    cursor.execute(
                        f'SELECT id, timestamp, station_id, operator, event_type, category, summary, asset, result, run_id, corrects_id, details '
                        f'FROM {self.MAINTENANCE_TABLE} WHERE station_id = %s '
                        f'ORDER BY id DESC LIMIT %s',
                        (station_id, int(limit)),
                    )
                else:
                    cursor.execute(
                        f'SELECT id, timestamp, station_id, operator, event_type, category, summary, asset, result, run_id, corrects_id, details '
                        f'FROM {self.MAINTENANCE_TABLE} ORDER BY id DESC LIMIT %s',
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
        finally:
            self._return_connection(conn)

    def append_config_history(self, station_id: str, operator: str, event_type: str,
                              summary: str, details: dict | None = None) -> dict:
        return self.append_maintenance_operation(station_id, operator, event_type, summary, details)

    def list_config_history(self, station_id: str | None = None, limit: int = 100) -> list:
        return self.list_maintenance_operations(station_id=station_id, limit=limit)

    def close(self) -> None:
        """Close database connection pool."""
        if self.pool:
            self.pool.closeall()
            self.pool = None

    def __enter__(self):
        """Context manager entry."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        self.close()

# Database Configuration Guide

The test framework now supports both SQLite and PostgreSQL databases, including cloud-hosted solutions like Supabase.

## Configuration

The framework uses a single configuration string to specify the database connection. This string is passed to the `TesterConfig` as the `db_config` parameter.

### SQLite Configuration

For SQLite databases, simply provide the file path:

```python
from tester import TesterConfig

cfg = TesterConfig(
    name="MyTester",
    description="Test Framework",
    version="1.0.0",
    db_config="./test_results.db",  # SQLite file path
    setup_file="./setup.json",
    duts_file="./duts.json"
)
```

### PostgreSQL Configuration

For PostgreSQL databases, use a connection string:

```python
from tester import TesterConfig

cfg = TesterConfig(
    name="MyTester",
    description="Test Framework",
    version="1.0.0",
    db_config="postgresql://user:password@localhost:5432/database_name",
    setup_file="./setup.json",
    duts_file="./duts.json"
)
```

### Supabase Configuration

Supabase is built on PostgreSQL, so you can use it with the same connection string format:

```python
from tester import TesterConfig

cfg = TesterConfig(
    name="MyTester",
    description="Test Framework",
    version="1.0.0",
    db_config="postgresql://postgres:your_password@db.abcdefghijklmnop.supabase.co:5432/postgres",
    setup_file="./setup.json",
    duts_file="./duts.json"
)
```

## Environment Variables

For security, it's recommended to use environment variables for database configuration:

```python
import os
from tester import TesterConfig

cfg = TesterConfig(
    name="MyTester",
    description="Test Framework",
    version="1.0.0",
    db_config=os.getenv('DATABASE_URL', './test_results.db'),  # Fallback to SQLite
    setup_file="./setup.json",
    duts_file="./duts.json"
)
```

Set the environment variable:

```bash
# For Supabase
export DATABASE_URL="postgresql://postgres:password@db.project.supabase.co:5432/postgres"

# For local PostgreSQL
export DATABASE_URL="postgresql://user:password@localhost:5432/test_framework"
```

## Examples

### Basic SQLite Example

```python
from tester import Tester, TesterConfig

class MyTester(Tester):
    def __init__(self):
        cfg = TesterConfig(
            name="MyTester",
            description="My Test Framework",
            version="1.0.0",
            db_config="./my_tests.db",  # SQLite
            setup_file="./setup.json",
            duts_file="./duts.json"
        )
        super().__init__(cfg)

    def _init(self, setup):
        return {}

if __name__ == '__main__':
    MyTester()
```

### PostgreSQL/Supabase Example

```python
import os
from tester import Tester, TesterConfig

class MyTester(Tester):
    def __init__(self):
        cfg = TesterConfig(
            name="MyTester",
            description="My Test Framework",
            version="1.0.0",
            db_config=os.getenv('DATABASE_URL', './my_tests.db'),
            setup_file="./setup.json",
            duts_file="./duts.json"
        )
        super().__init__(cfg)

    def _init(self, setup):
        return {}

if __name__ == '__main__':
    MyTester()
```

## Database Setup

### SQLite
No setup required. The database file will be created automatically if it doesn't exist.

### PostgreSQL
1. Install PostgreSQL on your system
2. Create a database for the test framework
3. Create a user with appropriate permissions
4. Use the connection string in your configuration

### Supabase
1. Create a Supabase project at https://supabase.com
2. Go to Settings > Database
3. Copy the connection string
4. Use it in your configuration

## Multiple Stations Sharing One Database

Several test stations can write to the same **PostgreSQL** database. Every run records the station's `station_id` (from `station.json`, defaulting to the computer's hostname), its hostname and software versions, so the Runs and Analysis pages can filter by station.

- Give each station a unique `station_id` in `station.json` (or in **Admin → Station Settings**).
- Don't share a **SQLite** file between stations (e.g. on a network drive) — SQLite is not safe for concurrent writers over a network share.
- Operator accounts live in the same database, so they are shared by all stations. **Admin → Clear database** deletes the runs of *all* stations.
- Stations can be upgraded one at a time: the first station running a newer framework version adds any new columns automatically, and stations on older versions keep working with the extra columns.

## Schema Reference

Both backends create the same tables on start-up and add missing columns and indexes automatically. The fleet monitor and other readers can rely on the tables below; columns are only ever **added**, never renamed or removed. Dates in `start_date`, `end_date` and `results.date` are the station's local time with no offset (`YYYY-MM-DD HH:MM:SS.ffffff`); use `started_at` / `ended_at` for comparisons across stations.

### Schema version

The `schema_version` table holds a single row (`id = 1`): `version` (integer), `framework_version` and `updated_at`. The framework's version is `DatabaseInterface.SCHEMA_VERSION` (currently **2**); `db.schema_status()` returns `{"database", "framework", "state"}` where `state` is `current`, `older`, `newer` or `unknown`.

- A new database is created at the framework's version; an older one is migrated and raised to it.
- A database written by a **newer** framework is never lowered or migrated back: a station with an older framework keeps working with the columns it knows, logs a warning and reports `state: newer`. Update that station.
- The upstream schema state from the last sync is in `GET /api/station/sync` (`upstream_schema`).
- Bump `SCHEMA_VERSION` whenever a table, column or index is added or changed, and add a line to the history below.

| Version | Change |
|---|---|
| 1 | First versioned schema: adds `runs.run_uuid`, `runs.started_at`, `runs.ended_at`, `runs.reference`, the `schema_version` table and the indexes below. |
| 2 | Adds the `health_daily` table (station health rollups). |
| 3 | Adds `results.display` (JSON: `decimals`, `x_decimals`, `x_unit`) so reports show values as configured when the run was made. |

### Tables

| Table | Key | Columns |
|---|---|---|
| `runs` | `run_id` | `tester`, `tester_ver`, `dut`, `dut_desc`, `dut_product_id`, `dut_image`, `program`, `program_desc`, `start_date`, `end_date`, `result`, `log` (JSON list, large), `attachment` (zip, large), `program_modified`, `program_attr` (JSON), `operator`, `serial_number`, `config_hash`, `station_config_hash`, `station_id`, `hostname`, `framework_version`, `python_version`, `os`, `metadata` (JSON), `abort_reason`, `aborted_by`, `lock_status`, `lock_details` (JSON), `run_kind`, `calibrations` (JSON), `software` (JSON), `reference` (JSON), `run_uuid`, `started_at`, `ended_at` |
| `results` | `result_id` | `run_id`, `date`, `suite`, `name`, `tolerance` (JSON text), `value` (text; parse with `TestResultFactory`), `unit`, `result`, `comment`, `infoonly`, `skip`, `attr` (JSON), `result_type`, `role` (`testcase`, `setup`, `cleanup`), `display` (JSON display settings: `decimals`, `x_decimals`, `x_unit`) |
| `operators` | `operator_id` | `username` (unique), `display_name`, `password_hash`, `role`, `active` |
| `station_locks` | `station_id` | `locked`, `locked_by`, `locked_at`, `note`, `manifest` (JSON), `last_seen_manifest` (JSON) |
| `maintenance_operations` | `id` | `timestamp`, `station_id`, `operator`, `event_type`, `category`, `summary`, `asset`, `result`, `run_id`, `corrects_id`, `details` (JSON). Audit history and the maintenance log (append-only); includes `downtime_reason` and `db_backup` events. |
| `calibration_state` | `station_id`, `cal_id` | `state`, `last_pass_run_id`, `updated_at` |
| `schema_version` | `id` (always 1) | `version`, `framework_version`, `updated_at` |
| `health_daily` | `station_id`, `day`, `metric`, `item` | `value` (counter or latest gauge sample), `updated_at`. Metrics: `exceptions` (item: source), `instrument_errors` (item: instrument), `disk_free_bytes`, `db_size_bytes`. Not synced upstream. |
| `sync_state` | `entity_type` | `last_synced_id`, `last_sync_at`, `last_error` (local SQLite only) |
| `sync_ledger` | `source_station_id`, `entity_type`, `source_id` | `upstream_id`, `synced_at` (upstream PostgreSQL only) |

Indexes: `idx_runs_run_uuid` (`runs.run_uuid`), `idx_runs_station_start` (`runs.station_id, start_date`), `idx_results_run_id` (`results.run_id`). On a large existing database the first start-up after upgrading builds them once, which can take a while.

**Run ids** are never reused, also after **Clear Database**: the sync ledger, fault resolutions and the maintenance log refer to runs by id. On the first sync after start-up the station compares its runs with the upstream ledger and sends any that are missing, such as runs skipped by versions that did reuse ids. A new, empty upstream database only receives new runs. Every run that has ended is synced, including runs with only info-only tests (`UNKNOWN`) and interrupted ones (`ABORTED`).

**Run identity and time.** `run_uuid` is a random UUID created when the run starts; it is the same in the local and upstream databases (the upstream `run_id` differs) and links a run to anything that refers to it from outside. Upstream sync links a run that is already upstream under its `run_uuid` instead of inserting it again (for example after the local DB was restored from a backup). `started_at` / `ended_at` are ISO 8601 with the station's UTC offset at that moment, e.g. `2026-12-21T15:04:05.123456+02:00`, so they stay correct across sites and daylight-saving changes. Runs recorded before schema version 1 have these three columns empty; for them only the local `start_date` / `end_date` are known.

Analytic queries should never select `runs.log` or `runs.attachment`.

## Migration from SQLite to PostgreSQL

If you have existing SQLite data that you want to migrate to PostgreSQL:

1. Export your SQLite data to SQL format
2. Create the PostgreSQL database
3. Import the data using the PostgreSQL client
4. Update your configuration to use the PostgreSQL connection string

## Connection String Parameters

### PostgreSQL Connection String Format
```
postgresql://[user[:password]@][host][:port][/database][?param1=value1&...]
```

### Common Parameters
- `sslmode`: SSL connection mode (require, prefer, disable)
- `connect_timeout`: Connection timeout in seconds
- `application_name`: Application name for logging

### Example with Parameters
```
postgresql://user:password@host:5432/database?sslmode=require&connect_timeout=10
```

## Troubleshooting

### Connection Issues
- Verify the connection string format
- Check network connectivity
- Ensure the database server is running
- Verify user permissions

### SSL Issues (Supabase)
- Ensure `sslmode=require` is included in the connection string
- Check if your system has the required SSL certificates

### Performance
- For PostgreSQL, consider using connection pooling for high-load scenarios
- Monitor database performance and adjust connection limits as needed

## Security Considerations

- Never commit database credentials to version control
- Use environment variables for sensitive information
- Enable SSL for remote database connections
- Regularly rotate database passwords
- Use least-privilege database users

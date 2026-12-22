"""Simulated production data with known problems, written straight into a SQLite database.

Used to check that ``tester.Analysis`` finds what is really there, and nothing else.
"""
import json
import sqlite3
from datetime import datetime, timedelta

import numpy as np

#: (suite, name, type, unit, limits, decimals, seconds)
TESTS = [
    ('Power', '3V3 Rail', 'numeric', 'V', {'min': 3.2, 'max': 3.4}, 3, 1.2),       # batch C is shifted
    ('Power', '1V8 Rail', 'numeric', 'V', {'min': 1.75, 'max': 1.85}, 3, 1.1),     # nothing wrong
    ('Power', '5V Rail', 'numeric', 'V', {'min': 4.8, 'max': 5.2}, 3, 1.1),
    ('Power', '5V Loaded', 'numeric', 'V', {'min': 4.7, 'max': 5.1}, 3, 2.4),      # follows 5V Rail
    ('Power', 'Idle Current', 'numeric', 'mA', {'max': 60}, 1, 3.0),               # drifts up
    ('Power', 'Ripple', 'numeric', 'mV', {'min': 0, 'max': 60}, 1, 2.0),           # station ST-2 is noisy
    ('RF', 'TX Power', 'numeric', 'dBm', {'min': 18, 'max': 22}, 2, 4.0),          # off centre, little margin
    ('RF', 'Frequency Error', 'numeric', 'ppm', {'min': -20, 'max': 20}, 2, 4.0),  # one unusual unit
    ('IO', 'Button', 'passfail', '', {}, None, 1.5),                               # flaky contact
    ('IO', 'Flash ID', 'string', '', {}, None, 12.0),                              # never fails, slow
    ('IO', 'Temperature Sensor', 'numeric', 'C', {'min': 15, 'max': 35}, 1, 0.8),  # stuck reading
]


def seed(db, units=360, days=80, faults=True, rng_seed=7, dut='Widget', now=None):
    """Fill *db* (an initialised SQLiteDatabase) with *units* units over the last *days* days."""
    rng = np.random.default_rng(rng_seed)
    now = now or datetime.now()
    start = now - timedelta(days=days)
    runs, results = [], []
    run_id = (db._select('SELECT COALESCE(MAX(run_id), 0) FROM runs')[0][0] or 0)
    f = 1.0 if faults else 0.0

    def one_run(serial, batch, when, base, retest):
        nonlocal run_id
        run_id += 1
        station = 'ST-2' if rng.random() < 0.5 else 'ST-1'
        progress = (when - start) / timedelta(days=days)
        v = {
            '3V3 Rail': base['3V3'] + f * (0.03 if batch == 'C' else 0) + rng.normal(0, 0.002),
            '1V8 Rail': base['1V8'] + rng.normal(0, 0.001),
            '5V Rail': base['5V'],
            '5V Loaded': (base['5V'] - 0.1 + rng.normal(0, 0.002)) if faults else 4.9 + rng.normal(0, 0.03),
            'Idle Current': base['idle'] + f * 14 * progress,
            'Ripple': max(0, 30 + base['ripple'] * (1 + f * 2 * (station == 'ST-2'))),
            'TX Power': base['tx'] - f * 1.35 + rng.normal(0, 0.05),
            'Frequency Error': base['freq'],
            'Temperature Sensor': 25.0 if faults else 25 + rng.normal(0, 0.7),
        }
        t = when
        bad = False
        for suite, name, kind, unit, limits, decimals, seconds in TESTS:
            started, t = t, t + timedelta(seconds=seconds)       # results carry their start time
            if kind == 'numeric':
                ok = limits.get('min', 0) <= v[name] <= limits['max']
                value = repr(float(v[name]))
            elif name == 'Button':
                ok, value = not (f and rng.random() < (0.02 if retest else 0.09)), ''
            else:
                ok, value = True, 'W25Q128'
            bad |= not ok
            results.append((run_id, str(started), suite, name, json.dumps(limits), value, unit, 'PASS' if ok else 'FAIL', '',
                            0, 0, '{}', kind, 'testcase', json.dumps({'decimals': decimals} if decimals else {})))
        runs.append((run_id, 'Demo Line', '1.0', dut, 'Final Test', str(when), str(t), 'FAIL' if bad else 'PASS', '[]', 0,
                     '{}', 'dana', serial, station, json.dumps({'batch': batch}), 'production', 'locked'))
        return bad

    for i in range(units):
        when = start + timedelta(days=days * (i + 0.5) / units)
        batch = 'ABCD'[min(3, i * 4 // units)]
        base = {'3V3': 3.3 + rng.normal(0, 0.006), '1V8': 1.8 + rng.normal(0, 0.007), '5V': 5 + rng.normal(0, 0.03),
                'idle': 38 + rng.normal(0, 1.5), 'ripple': rng.normal(0, 3), 'tx': 20 + rng.normal(0, 0.3),
                'freq': rng.normal(0, 2)}
        if faults and i == units // 3:
            base['freq'] = 17.5
        serial = f'{batch}{i:05d}'
        if one_run(serial, batch, when, base, False):
            one_run(serial, batch, when + timedelta(minutes=10), base, True)
    with sqlite3.connect(db.db_file) as con:
        con.executemany('INSERT INTO runs (run_id, tester, tester_ver, dut, program, start_date, end_date, result, log, '
                        'program_modified, program_attr, operator, serial_number, station_id, metadata, run_kind, lock_status) '
                        f"VALUES ({', '.join('?' * 17)})", runs)
        con.executemany('INSERT INTO results (run_id, date, suite, name, tolerance, value, unit, result, comment, infoonly, '
                        f"skip, attr, result_type, role, display) VALUES ({', '.join('?' * 15)})", results)
    return len(runs)

'use client';
import axios from 'axios';
import * as React from 'react';

/** Admin → Health: disk, database, backup, exceptions and instrument errors (`GET /api/health`). */

export const formatBytes = (n) => {
    if (n === null || n === undefined) return '—';
    const units = ['B', 'KB', 'MB', 'GB', 'TB'];
    let v = Number(n);
    let i = 0;
    while (v >= 1024 && i < units.length - 1) { v /= 1024; i += 1; }
    return `${v.toFixed(v >= 100 || i === 0 ? 0 : 1)} ${units[i]}`;
};

export const formatUptime = (s) => {
    if (!s && s !== 0) return '—';
    const d = Math.floor(s / 86400);
    const h = Math.floor((s % 86400) / 3600);
    const m = Math.floor((s % 3600) / 60);
    return d ? `${d} d ${h} h` : h ? `${h} h ${m} min` : `${m} min`;
};

const Tile = ({ label, value, sub, bad }) => (
    <div style={{ background: 'var(--bg-base)', border: `1px solid ${bad ? 'rgba(239,68,68,0.45)' : 'var(--border)'}`, borderRadius: 8, padding: '0.6rem 0.75rem', minWidth: 0 }}>
        <div style={{ fontSize: '0.68rem', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.06em', fontWeight: 700 }}>{label}</div>
        <div style={{ fontSize: '1.05rem', fontWeight: 600, color: bad ? 'var(--fail)' : 'var(--text-primary)', marginTop: 2 }}>{value}</div>
        {sub && <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)', marginTop: 2 }}>{sub}</div>}
    </div>
);

const cell = { padding: '0.3rem 0.5rem', borderBottom: '1px solid var(--border)', textAlign: 'right', fontVariantNumeric: 'tabular-nums' };

export default function HealthPanel() {
    const [health, setHealth] = React.useState(null);
    const [error, setError] = React.useState('');

    const load = React.useCallback(async () => {
        try {
            const resp = await axios.get('/api/health', { validateStatus: () => true });
            if (resp.status < 400 && resp.data) { setHealth(resp.data); setError(''); }
            else setError(resp.data?.error || `Could not load station health (${resp.status})`);
        } catch {
            setError('Could not load station health');
        }
    }, []);

    React.useEffect(() => { load(); }, [load]);

    const days = health?.exceptions?.days || [];
    const disk = health?.disk;
    const db = health?.database;
    const lastBackup = health?.backup?.last_at;
    const unclean = health?.unclean_shutdown;

    return (
        <div style={{ marginTop: '2rem' }}>
            <div style={{ display: 'flex', alignItems: 'baseline', gap: 12, marginBottom: '0.25rem' }}>
                <div style={{ color: 'var(--text-primary)', fontWeight: 700, fontSize: '1.1rem' }}>Station Health</div>
                <button type="button" onClick={load} style={{ fontSize: '0.75rem', color: 'var(--accent)', background: 'none', border: 'none', cursor: 'pointer', padding: 0 }}>Refresh</button>
            </div>
            <div style={{ color: 'var(--text-secondary)', fontSize: '0.8rem', marginBottom: '1rem' }}>
                Disk space, database, backups, unhandled exceptions and instrument communication errors on this station, per day.
            </div>
            {error && <div role="alert" style={{ color: 'var(--fail)', fontSize: '0.8rem', marginBottom: '0.75rem' }}>{error}</div>}
            {health && (
                <>
                    {health.warnings?.length > 0 && (
                        <ul role="status" aria-label="Health warnings" style={{ margin: '0 0 0.75rem', padding: '0.5rem 0.75rem', listStyle: 'none', background: 'rgba(245,158,11,0.08)', border: '1px solid rgba(245,158,11,0.35)', borderRadius: 6, color: 'var(--text-secondary)', fontSize: '0.8rem' }}>
                            {health.warnings.map((w) => <li key={w}>⚠ {w}</li>)}
                        </ul>
                    )}
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: '0.6rem', marginBottom: '1rem' }}>
                        <Tile label="Free disk" value={disk ? `${formatBytes(disk.free_bytes)}` : '—'}
                            sub={disk ? `${disk.free_pct}% of ${formatBytes(disk.total_bytes)}` : 'not available'}
                            bad={disk && disk.free_pct !== null && disk.free_pct < 10} />
                        <Tile label="Database" value={formatBytes(db?.size_bytes)}
                            sub={`${db?.backend === 'postgresql' ? 'PostgreSQL' : 'SQLite'}${db?.schema?.database ? ` · schema v${db.schema.database}` : ''}`}
                            bad={db?.schema?.state === 'newer'} />
                        <Tile label="Last backup" value={lastBackup ? lastBackup.replace('T', ' ').slice(0, 16) : 'Never'}
                            sub={db?.backend === 'sqlite' ? 'Admin → Download backup' : 'Managed with the database server'}
                            bad={db?.backend === 'sqlite' && !lastBackup} />
                        <Tile label="Exceptions today" value={health.exceptions?.today ?? 0}
                            sub={`${days.reduce((a, d) => a + d.count, 0)} in ${days.length} days`}
                            bad={(health.exceptions?.today ?? 0) > 0} />
                        <Tile label="Up since" value={(health.started_at || '').replace('T', ' ').slice(0, 16)}
                            sub={formatUptime(health.uptime_s)} />
                    </div>
                    {unclean?.detected && (
                        <div style={{ fontSize: '0.78rem', color: 'var(--text-secondary)', marginBottom: '0.75rem' }}>
                            The tester did not shut down normally before this start (previous start {String(unclean.previous_start || '').replace('T', ' ').slice(0, 16)}).
                        </div>
                    )}
                    <div style={{ overflowX: 'auto' }}>
                        <table aria-label="Errors per day" style={{ borderCollapse: 'collapse', fontSize: '0.78rem', color: 'var(--text-secondary)', minWidth: 420 }}>
                            <thead>
                                <tr>
                                    <th style={{ ...cell, textAlign: 'left' }}>Per day</th>
                                    {days.map((d) => <th key={d.day} style={cell}>{d.day.slice(5)}</th>)}
                                    <th style={{ ...cell, textAlign: 'left' }}>Last error</th>
                                </tr>
                            </thead>
                            <tbody>
                                <tr>
                                    <td style={{ ...cell, textAlign: 'left', color: 'var(--text-primary)' }}>Unhandled exceptions</td>
                                    {days.map((d) => <td key={d.day} style={{ ...cell, color: d.count ? 'var(--fail)' : undefined }}>{d.count}</td>)}
                                    <td style={{ ...cell, textAlign: 'left' }}>
                                        {Object.entries(health.exceptions?.by_source || {}).map(([k, v]) => `${k}: ${v}`).join(' · ') || '—'}
                                    </td>
                                </tr>
                                {(health.instruments || []).map((inst) => (
                                    <tr key={inst.instrument}>
                                        <td style={{ ...cell, textAlign: 'left', color: 'var(--text-primary)' }}>{inst.instrument}</td>
                                        {inst.days.map((d) => <td key={d.day} style={{ ...cell, color: d.count ? 'var(--fail)' : undefined }}>{d.count}</td>)}
                                        <td style={{ ...cell, textAlign: 'left' }} title={inst.last_error || ''}>
                                            {inst.last_error ? `${inst.last_error_at.replace('T', ' ').slice(11, 16)} ${inst.last_error}`.slice(0, 80) : '—'}
                                        </td>
                                    </tr>
                                ))}
                                {!(health.instruments || []).length && (
                                    <tr><td colSpan={days.length + 2} style={{ ...cell, textAlign: 'left', color: 'var(--text-muted)' }}>No instrument communication errors recorded.</td></tr>
                                )}
                            </tbody>
                        </table>
                    </div>
                </>
            )}
        </div>
    );
}

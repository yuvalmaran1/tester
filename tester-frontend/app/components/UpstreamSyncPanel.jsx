'use client';
import axios from 'axios';
import * as React from 'react';
import { socket } from '../socket';

const fieldInputStyle = {
    width: '100%',
    padding: '0.4rem 0.6rem',
    background: 'var(--bg-base)',
    border: '1px solid var(--border)',
    borderRadius: 6,
    color: 'var(--text-primary)',
    fontSize: '0.82rem',
    outline: 'none',
    boxSizing: 'border-box',
};

const fieldLabelStyle = {
    display: 'block',
    fontSize: '0.72rem',
    fontWeight: 600,
    color: 'var(--text-secondary)',
    marginBottom: '0.25rem',
};

export default function UpstreamSyncPanel() {
    const [status, setStatus] = React.useState(null);
    const [host, setHost] = React.useState('');
    const [port, setPort] = React.useState('5432');
    const [database, setDatabase] = React.useState('');
    const [user, setUser] = React.useState('');
    const [password, setPassword] = React.useState('');
    const [intervalS, setIntervalS] = React.useState('300');
    const [savingCfg, setSavingCfg] = React.useState(false);
    const [busy, setBusy] = React.useState(false);
    const [message, setMessage] = React.useState(null);

    const loadStatus = React.useCallback(async () => {
        try {
            const resp = await axios.get('/api/station/sync', { validateStatus: () => true });
            if (resp.status < 400 && resp.data) {
                setStatus(resp.data);
                setHost(resp.data.host || '');
                setPort(String(resp.data.port || 5432));
                setDatabase(resp.data.database || '');
                setUser(resp.data.user || '');
                setIntervalS(String(resp.data.interval_s ?? 300));
            }
        } catch {
            // ignore transient network errors on initial load
        }
    }, []);

    React.useEffect(() => {
        loadStatus();
    }, [loadStatus]);

    React.useEffect(() => {
        const onSaveResult = (data) => {
            if (!savingCfg) return;
            setSavingCfg(false);
            if (data?.success) {
                setPassword('');
                setMessage({ ok: true, text: 'Upstream PostgreSQL settings saved.' });
                loadStatus();
            } else {
                setMessage({ ok: false, text: data?.error || 'Failed to save upstream settings' });
            }
        };
        socket.on('save_station_config_result', onSaveResult);
        return () => socket.off('save_station_config_result', onSaveResult);
    }, [savingCfg, loadStatus]);

    const handleSaveConfig = (e) => {
        e.preventDefault();
        setSavingCfg(true);
        setMessage(null);
        const values = {
            upstream_pg_host: host.trim(),
            upstream_pg_port: Number(port) || 5432,
            upstream_pg_database: database.trim(),
            upstream_pg_user: user.trim(),
            upstream_sync_interval_s: Math.max(0, Number(intervalS) || 0),
        };
        if (password) {
            values.upstream_pg_password = password;
        }
        socket.emit('save_station_config', { values });
    };

    const runEndpoint = async (url, label) => {
        setBusy(true);
        setMessage(null);
        try {
            const resp = await axios.post(url, {}, { validateStatus: () => true });
            const data = resp.data || {};
            if (data.status) setStatus(data.status);
            if (resp.status >= 400 || !data.success) {
                setMessage({ ok: false, text: data.error || `${label} failed (HTTP ${resp.status})` });
            } else if (url.endsWith('/init')) {
                setMessage({
                    ok: true,
                    text: data.database_created
                        ? `Created database "${data.database}" and initialized all tables.`
                        : `Connected to "${data.database}" and verified/initialized all tables.`,
                });
            } else {
                setMessage({
                    ok: true,
                    text: `Synced ${data.runs_pushed || 0} run(s), ${data.history_pushed || 0} history event(s)` +
                        (data.runs_skipped ? ` (${data.runs_skipped} already synced)` : '') + '.',
                });
            }
        } catch (err) {
            setMessage({ ok: false, text: err?.message || `${label} failed` });
        } finally {
            setBusy(false);
        }
    };

    const enabled = Boolean(status?.enabled);
    const target = status?.host ? `${status.host}:${status.port || 5432}/${status.database || '—'}` : 'Not configured';

    return (
        <div style={{ marginTop: '2rem' }}>
            <div style={{ color: 'var(--text-primary)', fontWeight: 700, fontSize: '1.1rem', marginBottom: '0.25rem' }}>
                Database Operations
            </div>
            <div style={{ color: 'var(--text-secondary)', fontSize: '0.8rem', marginBottom: '1rem' }}>
                Configure a central PostgreSQL upstream server for multi-station sync, or download a local SQLite backup.
            </div>

            <div style={{
                background: 'var(--bg-card)',
                border: '1px solid var(--border)',
                borderRadius: 8,
                padding: '1rem',
                marginBottom: '1rem',
            }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.75rem', marginBottom: '0.9rem' }}>
                    <div>
                        <div style={{ color: 'var(--text-primary)', fontWeight: 600, fontSize: '0.9rem' }}>
                            Central PostgreSQL Upstream
                        </div>
                        <div style={{ color: 'var(--text-secondary)', fontSize: '0.76rem', marginTop: '0.15rem', fontFamily: 'monospace' }}>
                            {target}
                            {enabled && (
                                <> · {status.interval_s > 0 ? `every ${status.interval_s}s` : 'manual only'} · {status.pending_runs || 0} pending run(s)</>
                            )}
                        </div>
                        {status?.last_sync_at && (
                            <div style={{ color: 'var(--text-secondary)', fontSize: '0.73rem', marginTop: '0.15rem' }}>
                                Last sync: {status.last_sync_at}
                            </div>
                        )}
                    </div>

                    <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
                        <button
                            type="button"
                            disabled={busy || savingCfg || !enabled}
                            onClick={() => runEndpoint('/api/station/sync/init', 'Initialize')}
                            style={{
                                padding: '0.4rem 0.85rem',
                                borderRadius: 6,
                                fontSize: '0.8rem',
                                fontWeight: 600,
                                cursor: busy || savingCfg || !enabled ? 'not-allowed' : 'pointer',
                                opacity: busy || savingCfg || !enabled ? 0.5 : 1,
                                background: 'transparent',
                                color: 'var(--text-primary)',
                                border: '1px solid var(--border)',
                            }}
                        >
                            Initialize Upstream DB
                        </button>
                        <button
                            type="button"
                            disabled={busy || savingCfg || !enabled}
                            onClick={() => runEndpoint('/api/station/sync', 'Sync')}
                            style={{
                                padding: '0.4rem 0.9rem',
                                borderRadius: 6,
                                fontSize: '0.8rem',
                                fontWeight: 600,
                                cursor: busy || savingCfg || !enabled ? 'not-allowed' : 'pointer',
                                opacity: busy || savingCfg || !enabled ? 0.5 : 1,
                                background: '#4f46e5',
                                color: '#fff',
                                border: 'none',
                            }}
                        >
                            {busy ? 'Working…' : 'Sync Now'}
                        </button>
                    </div>
                </div>

                <form onSubmit={handleSaveConfig} style={{ borderTop: '1px solid var(--border)', paddingTop: '0.85rem' }}>
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '0.65rem' }}>
                        <div>
                            <label style={fieldLabelStyle}>PostgreSQL Host</label>
                            <input style={fieldInputStyle} value={host} onChange={(e) => setHost(e.target.value)} placeholder="db.company.local (blank = disabled)" />
                        </div>
                        <div>
                            <label style={fieldLabelStyle}>Port</label>
                            <input style={fieldInputStyle} type="number" min={1} max={65535} value={port} onChange={(e) => setPort(e.target.value)} />
                        </div>
                        <div>
                            <label style={fieldLabelStyle}>Database Name</label>
                            <input style={fieldInputStyle} value={database} onChange={(e) => setDatabase(e.target.value)} placeholder="pcm_tester" />
                        </div>
                        <div>
                            <label style={fieldLabelStyle}>Username</label>
                            <input style={fieldInputStyle} value={user} onChange={(e) => setUser(e.target.value)} placeholder="tester_sync" />
                        </div>
                        <div>
                            <label style={fieldLabelStyle}>Password</label>
                            <input
                                style={fieldInputStyle}
                                type="password"
                                value={password}
                                onChange={(e) => setPassword(e.target.value)}
                                placeholder={status?.has_password ? '•••••• (leave blank to keep)' : 'Enter password'}
                            />
                        </div>
                        <div>
                            <label style={fieldLabelStyle}>Sync Interval (s, 0 = manual)</label>
                            <input style={fieldInputStyle} type="number" min={0} max={86400} value={intervalS} onChange={(e) => setIntervalS(e.target.value)} />
                        </div>
                    </div>
                    <div style={{ marginTop: '0.75rem', display: 'flex', justifyContent: 'flex-end' }}>
                        <button
                            type="submit"
                            disabled={savingCfg || busy}
                            style={{
                                padding: '0.4rem 0.9rem',
                                borderRadius: 6,
                                fontSize: '0.8rem',
                                fontWeight: 600,
                                cursor: savingCfg || busy ? 'not-allowed' : 'pointer',
                                opacity: savingCfg || busy ? 0.6 : 1,
                                background: '#059669',
                                color: '#fff',
                                border: 'none',
                            }}
                        >
                            {savingCfg ? 'Saving…' : 'Save Upstream Settings'}
                        </button>
                    </div>
                </form>

                {(message || status?.last_error) && (
                    <div style={{
                        marginTop: '0.75rem',
                        padding: '0.5rem 0.75rem',
                        borderRadius: 6,
                        fontSize: '0.78rem',
                        color: message ? (message.ok ? '#10b981' : '#f87171') : '#f87171',
                        background: message
                            ? (message.ok ? 'rgba(16,185,129,0.1)' : 'rgba(239,68,68,0.1)')
                            : 'rgba(239,68,68,0.1)',
                    }}>
                        {message ? message.text : `Last sync error: ${status.last_error}`}
                    </div>
                )}
            </div>

            {status?.local_sqlite !== false && (
                <div style={{
                    background: 'var(--bg-card)',
                    border: '1px solid var(--border)',
                    borderRadius: 8,
                    padding: '1rem',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: '1rem',
                    flexWrap: 'wrap',
                }}>
                    <div>
                        <div style={{ color: 'var(--text-primary)', fontWeight: 600, fontSize: '0.9rem' }}>
                            Local SQLite Database Backup
                        </div>
                        <div style={{ color: 'var(--text-secondary)', fontSize: '0.78rem', marginTop: '0.15rem' }}>
                            Download a consistent online snapshot of the station database before upgrades or archiving.
                        </div>
                    </div>
                    <a
                        href="/api/admin/db-backup"
                        style={{
                            padding: '0.42rem 0.9rem',
                            borderRadius: 6,
                            fontSize: '0.8rem',
                            fontWeight: 600,
                            background: 'rgba(79,70,229,0.12)',
                            color: '#6366f1',
                            border: '1px solid rgba(79,70,229,0.35)',
                            textDecoration: 'none',
                        }}
                    >
                        Download DB Backup
                    </a>
                </div>
            )}
        </div>
    );
}

'use client';
import axios from 'axios';
import * as React from 'react';

const EVENT_BADGES = {
    locked: { label: 'LOCKED', color: '#059669', bg: 'rgba(5,150,105,0.12)', border: 'rgba(5,150,105,0.35)' },
    unlocked: { label: 'UNLOCKED', color: '#d97706', bg: 'rgba(217,119,6,0.12)', border: 'rgba(217,119,6,0.35)' },
    drift_detected: { label: 'DRIFT', color: '#dc2626', bg: 'rgba(220,38,38,0.14)', border: 'rgba(220,38,38,0.4)' },
    station_config_updated: { label: 'STATION CFG', color: '#4f46e5', bg: 'rgba(79,70,229,0.12)', border: 'rgba(79,70,229,0.35)' },
    dut_config_updated: { label: 'DUT CFG', color: '#0284c7', bg: 'rgba(2,132,199,0.12)', border: 'rgba(2,132,199,0.35)' },
};

const STATUS_STYLE = {
    locked: { label: 'LOCKED (VERIFIED)', color: '#059669', bg: 'rgba(5,150,105,0.1)', border: 'rgba(5,150,105,0.4)' },
    unlocked: { label: 'UNLOCKED', color: '#d97706', bg: 'rgba(217,119,6,0.1)', border: 'rgba(217,119,6,0.4)' },
    drifted: { label: 'DEVIATION DETECTED', color: '#dc2626', bg: 'rgba(220,38,38,0.12)', border: 'rgba(220,38,38,0.5)' },
};

export default function StationLockPanel({ showHistory = true, onChanged = null } = {}) {
    const [lock, setLock] = React.useState(null);
    const [history, setHistory] = React.useState([]);
    const [note, setNote] = React.useState('');
    const [busy, setBusy] = React.useState(false);
    const [error, setError] = React.useState('');

    const loadAll = React.useCallback(async () => {
        setError('');
        try {
            const requests = [axios.get('/api/station/lock', { validateStatus: () => true })];
            if (showHistory) {
                requests.push(axios.get('/api/station/history?limit=100', { validateStatus: () => true }));
            }
            const [lockResp, histResp] = await Promise.all(requests);
            if (lockResp.status < 400) setLock(lockResp.data);
            else setError(lockResp.data?.error || `Failed to load lock state (HTTP ${lockResp.status})`);
            if (showHistory && histResp && histResp.status < 400) setHistory(histResp.data?.entries || []);
        } catch (err) {
            setError(err?.message || 'Failed to reach backend');
        }
    }, [showHistory]);

    React.useEffect(() => {
        loadAll();
    }, [loadAll]);

    const handleAction = async (endpoint) => {
        setBusy(true);
        setError('');
        try {
            const resp = await axios.post(endpoint, { note }, { validateStatus: () => true });
            if (resp.status >= 400) {
                setError(resp.data?.error || `Request failed (HTTP ${resp.status})`);
            } else {
                setLock(resp.data);
                setNote('');
                if (showHistory) {
                    const histResp = await axios.get('/api/station/history?limit=100', { validateStatus: () => true });
                    if (histResp.status < 400) setHistory(histResp.data?.entries || []);
                }
                if (onChanged) onChanged();
            }
        } catch (err) {
            setError(err?.message || 'Request failed');
        } finally {
            setBusy(false);
        }
    };

    const st = STATUS_STYLE[lock?.status] || STATUS_STYLE.unlocked;
    const isLocked = Boolean(lock?.locked);
    const isDrifted = Boolean(lock?.drifted);

    return (
        <div style={{ marginTop: showHistory ? '2rem' : 0 }}>
            <div style={{ color: 'var(--text-primary)', fontWeight: 700, fontSize: showHistory ? '1.1rem' : '0.875rem', marginBottom: '0.25rem' }}>
                {showHistory ? 'Station Lock & Audit History' : 'Station Lock'}
            </div>
            <div style={{ color: 'var(--text-secondary)', fontSize: '0.8rem', marginBottom: '1rem' }}>
                Locking seals this station&apos;s settings (<code>station.json</code>) once they are qualified; any later
                change is highlighted across the UI and stamped on every report. The software itself (tests,
                <code>duts.json</code>, framework) is checked against its release, which locking cannot change.
            </div>

            <div style={{
                background: 'var(--bg-card)',
                border: `1px solid ${st.border}`,
                borderRadius: 8,
                padding: '1rem',
                marginBottom: '1rem',
            }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.75rem' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem', flexWrap: 'wrap' }}>
                        <span style={{
                            padding: '0.2rem 0.65rem',
                            borderRadius: 999,
                            fontSize: '0.72rem',
                            fontWeight: 700,
                            letterSpacing: '0.04em',
                            color: st.color,
                            background: st.bg,
                            border: `1px solid ${st.border}`,
                        }}>
                            {st.label}
                        </span>
                        {lock?.locked_by && (
                            <span style={{ color: 'var(--text-secondary)', fontSize: '0.78rem' }}>
                                {isLocked ? 'Sealed' : 'Last updated'} by <strong>{lock.locked_by}</strong>
                                {lock.locked_at ? ` at ${lock.locked_at}` : ''}
                                {lock.manifest_hash ? ` · ${lock.manifest_hash}` : ''}
                            </span>
                        )}
                    </div>
                    <button
                        type="button"
                        disabled={busy}
                        onClick={async () => { await loadAll(); if (onChanged) onChanged(); }}
                        style={{
                            padding: '0.3rem 0.7rem',
                            borderRadius: 6,
                            fontSize: '0.75rem',
                            fontWeight: 600,
                            cursor: 'pointer',
                            background: 'transparent',
                            color: 'var(--text-secondary)',
                            border: '1px solid var(--border)',
                        }}
                    >
                        Re-verify
                    </button>
                </div>

                {lock?.note && (
                    <div style={{ marginTop: '0.5rem', fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
                        Note: <em style={{ color: 'var(--text-primary)' }}>{lock.note}</em>
                    </div>
                )}

                {isDrifted && lock?.deviations?.length > 0 && (
                    <div style={{
                        marginTop: '0.75rem',
                        padding: '0.65rem 0.85rem',
                        borderRadius: 6,
                        background: 'rgba(220,38,38,0.08)',
                        border: '1px solid rgba(220,38,38,0.35)',
                        color: '#dc2626',
                        fontSize: '0.78rem',
                    }}>
                        <strong>Detected deviations from locked baseline:</strong>
                        <ul style={{ margin: '0.35rem 0 0 1.2rem', padding: 0 }}>
                            {lock.deviations.map((d, idx) => (
                                <li key={idx} style={{ fontFamily: 'monospace' }}>{d}</li>
                            ))}
                        </ul>
                    </div>
                )}

                {error && (
                    <div style={{ marginTop: '0.6rem', color: '#ef4444', fontSize: '0.8rem' }}>
                        {error}
                    </div>
                )}

                <div style={{ display: 'flex', gap: '0.6rem', marginTop: '0.9rem', flexWrap: 'wrap', alignItems: 'center' }}>
                    <input
                        type="text"
                        value={note}
                        onChange={(e) => setNote(e.target.value)}
                        placeholder={isLocked ? 'Reason for unlock / re-lock (optional)…' : 'Qualification / ECO note (optional)…'}
                        disabled={busy}
                        style={{
                            flex: 1,
                            minWidth: 200,
                            padding: '0.4rem 0.65rem',
                            background: 'var(--bg-base)',
                            border: '1px solid var(--border)',
                            borderRadius: 6,
                            color: 'var(--text-primary)',
                            fontSize: '0.82rem',
                            outline: 'none',
                        }}
                    />
                    {(!isLocked || isDrifted) && (
                        <button
                            type="button"
                            disabled={busy}
                            onClick={() => handleAction('/api/station/lock')}
                            style={{
                                padding: '0.42rem 0.9rem',
                                borderRadius: 6,
                                fontSize: '0.8rem',
                                fontWeight: 600,
                                cursor: 'pointer',
                                background: '#059669',
                                color: '#fff',
                                border: 'none',
                            }}
                        >
                            {isDrifted ? 'Re-lock Current State' : 'Lock Station'}
                        </button>
                    )}
                    {isLocked && (
                        <button
                            type="button"
                            disabled={busy}
                            onClick={() => handleAction('/api/station/unlock')}
                            style={{
                                padding: '0.42rem 0.9rem',
                                borderRadius: 6,
                                fontSize: '0.8rem',
                                fontWeight: 600,
                                cursor: 'pointer',
                                background: 'rgba(217,119,6,0.15)',
                                color: '#d97706',
                                border: '1px solid rgba(217,119,6,0.45)',
                            }}
                        >
                            Unlock Station
                        </button>
                    )}
                </div>
            </div>

            {/* Configuration & Drift History Table */}
            {showHistory && (
            <div style={{
                background: 'var(--bg-card)',
                border: '1px solid var(--border)',
                borderRadius: 8,
                overflow: 'hidden',
            }}>
                <div style={{
                    padding: '0.65rem 1rem',
                    borderBottom: '1px solid var(--border)',
                    fontSize: '0.8rem',
                    fontWeight: 700,
                    color: 'var(--text-primary)',
                    display: 'flex',
                    justifyContent: 'space-between',
                }}>
                    <span>Configuration &amp; Deviation History</span>
                    <span style={{ color: 'var(--text-secondary)', fontWeight: 500 }}>
                        {history.length} event{history.length !== 1 ? 's' : ''}
                    </span>
                </div>
                {history.length === 0 ? (
                    <div style={{ padding: '1rem', fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
                        No configuration or lock events recorded yet.
                    </div>
                ) : (
                    <div style={{ maxHeight: 320, overflowY: 'auto' }}>
                        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.78rem' }}>
                            <thead>
                                <tr style={{ borderBottom: '1px solid var(--border)', color: 'var(--text-secondary)', textAlign: 'left' }}>
                                    <th style={{ padding: '0.45rem 0.75rem', whiteSpace: 'nowrap' }}>Time</th>
                                    <th style={{ padding: '0.45rem 0.75rem', whiteSpace: 'nowrap' }}>Event</th>
                                    <th style={{ padding: '0.45rem 0.75rem', whiteSpace: 'nowrap' }}>User</th>
                                    <th style={{ padding: '0.45rem 0.75rem' }}>Details</th>
                                </tr>
                            </thead>
                            <tbody>
                                {history.map((entry) => {
                                    const badge = EVENT_BADGES[entry.event_type] || {
                                        label: entry.event_type,
                                        color: 'var(--text-secondary)',
                                        bg: 'transparent',
                                        border: 'var(--border)',
                                    };
                                    const cf = entry.details?.changed_files;
                                    const fileTags = cf
                                        ? [
                                            ...(cf.modified || []).map((f) => `M ${f}`),
                                            ...(cf.added || []).map((f) => `+ ${f}`),
                                            ...(cf.removed || []).map((f) => `- ${f}`),
                                        ]
                                        : [];
                                    return (
                                        <tr key={entry.id} style={{ borderBottom: '1px solid var(--border)' }}>
                                            <td style={{ padding: '0.45rem 0.75rem', fontFamily: 'monospace', whiteSpace: 'nowrap', color: 'var(--text-secondary)' }}>
                                                {entry.timestamp}
                                            </td>
                                            <td style={{ padding: '0.45rem 0.75rem', whiteSpace: 'nowrap' }}>
                                                <span style={{
                                                    padding: '0.12rem 0.45rem',
                                                    borderRadius: 4,
                                                    fontSize: '0.68rem',
                                                    fontWeight: 700,
                                                    color: badge.color,
                                                    background: badge.bg,
                                                    border: `1px solid ${badge.border}`,
                                                }}>
                                                    {badge.label}
                                                </span>
                                            </td>
                                            <td style={{ padding: '0.45rem 0.75rem', whiteSpace: 'nowrap', color: 'var(--text-primary)' }}>
                                                {entry.operator || '—'}
                                            </td>
                                            <td style={{ padding: '0.45rem 0.75rem', color: 'var(--text-primary)', wordBreak: 'break-word' }}>
                                                <div>{entry.summary}</div>
                                                {fileTags.length > 0 && (
                                                    <div style={{ marginTop: '0.2rem', fontFamily: 'monospace', fontSize: '0.72rem', color: 'var(--text-secondary)' }}>
                                                        {fileTags.join(' · ')}
                                                    </div>
                                                )}
                                            </td>
                                        </tr>
                                    );
                                })}
                            </tbody>
                        </table>
                    </div>
                )}
            </div>
            )}
        </div>
    );
}

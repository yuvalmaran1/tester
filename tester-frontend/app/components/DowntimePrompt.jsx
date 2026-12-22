'use client';
import axios from 'axios';
import * as React from 'react';

/**
 * Asks why the station was down (`state.tester.downtime_prompt`): after an unclean
 * shutdown, or when the station leaves setup mode. Only shown when duts.json declares
 * `downtime_reasons`. The answer (or "Skip") is a maintenance log entry.
 */
export default function DowntimePrompt({ prompt }) {
    const [reason, setReason] = React.useState('');
    const [note, setNote] = React.useState('');
    const [busy, setBusy] = React.useState(false);
    const [error, setError] = React.useState('');
    if (!prompt) return null;

    const send = async (body) => {
        setBusy(true);
        setError('');
        try {
            const resp = await axios.post('/api/health/downtime', body, { validateStatus: () => true });
            if (resp.status >= 400) setError(resp.data?.error || 'Could not save the answer');
        } catch {
            setError('Could not save the answer');
        } finally {
            setBusy(false);
        }
    };
    const fmt = (s) => String(s || '').replace('T', ' ').slice(0, 16);
    return (
        <div role="region" aria-label="Downtime reason" className="rounded-lg px-3 py-2 text-sm"
            style={{ background: 'rgba(245,158,11,0.08)', border: '1px solid rgba(245,158,11,0.35)' }}>
            <div className="font-semibold" style={{ color: '#d97706' }}>{prompt.trigger_label} — why was the station down?</div>
            <div className="text-xs mt-1" style={{ color: 'var(--text-secondary)' }}>
                {prompt.since ? `Down from ${fmt(prompt.since)} to ${fmt(prompt.until)}.` : `Back up at ${fmt(prompt.until)}.`}
                {prompt.detail ? ` ${prompt.detail}` : ''}
            </div>
            <div className="flex items-center gap-2 mt-2 flex-wrap">
                <select aria-label="Downtime reason" value={reason} onChange={(e) => setReason(e.target.value)} disabled={busy}
                    style={{ padding: '0.35rem 0.5rem', background: 'var(--bg-base)', border: '1px solid var(--border)', borderRadius: 6, color: 'var(--text-primary)', fontSize: '0.82rem' }}>
                    <option value="">Select a reason…</option>
                    {(prompt.reasons || []).map((r) => <option key={r} value={r}>{r}</option>)}
                </select>
                <input aria-label="Downtime note" value={note} onChange={(e) => setNote(e.target.value)} disabled={busy}
                    placeholder="Note (optional)" maxLength={2000}
                    style={{ flex: 1, minWidth: 160, padding: '0.35rem 0.5rem', background: 'var(--bg-base)', border: '1px solid var(--border)', borderRadius: 6, color: 'var(--text-primary)', fontSize: '0.82rem' }} />
                <button type="button" disabled={busy || !reason} onClick={() => send({ reason, note })}
                    className="px-3 py-1 rounded text-xs font-semibold disabled:opacity-40"
                    style={{ background: '#d97706', color: '#fff' }}>Save</button>
                <button type="button" disabled={busy} onClick={() => send({ dismiss: true, note })}
                    className="px-2 py-1 text-xs" style={{ color: 'var(--text-muted)', background: 'none' }}>Skip</button>
            </div>
            {error && <div role="alert" className="text-xs mt-1" style={{ color: 'var(--fail)' }}>{error}</div>}
        </div>
    );
}

'use client';
import { Dialog, DialogActions, DialogContent, DialogTitle } from '@mui/material';
import * as React from 'react';
import { socket } from '../socket';
import { fmtDays } from './CalibrationStatusCards';

const TONE = {
    block: { bg: 'rgba(239,68,68,0.08)', border: 'rgba(239,68,68,0.35)', color: 'var(--fail)' },
    warn: { bg: 'rgba(245,158,11,0.08)', border: 'rgba(245,158,11,0.35)', color: '#d97706' },
};
const STATE_COLOR = {
    ok: '#10b981', due_soon: '#d97706', expired: '#ef4444', failed: '#ef4444', unknown: '#94a3b8',
};

const btn = (color) => ({
    fontSize: '0.75rem', fontWeight: 600, padding: '4px 10px', borderRadius: 6, cursor: 'pointer',
    color, border: `1px solid ${color}`, background: 'transparent', minHeight: 28,
});

/**
 * Calibration / self-test status for the dashboard: what blocks the selected
 * program, what is due soon, and (for admins) a one-run override with a reason.
 * `calibration` is `state.tester.calibration` from the backend.
 */
export default function CalibrationPanel({ calibration, isAdmin, running }) {
    const [open, setOpen] = React.useState(false);
    const [reason, setReason] = React.useState('');
    if (!calibration) return null;
    const all = calibration.calibrations || [];
    const blocking = calibration.blocking || [];
    const override = calibration.override;
    const required = new Set(calibration.required || []);
    if (!blocking.length && !all.length && !override) return null;
    const remaining = (c) => {
        if (c.state === 'unknown') return 'never done';
        if (c.state === 'failed') return 'failed';
        const parts = [];
        if (c.days_remaining != null) parts.push(fmtDays(c.days_remaining));
        if (c.runs_remaining != null) parts.push(`${c.runs_remaining} runs`);
        return parts.join(' · ') || c.state_label;
    };

    const submit = () => {
        if (!reason.trim()) return;
        socket.emit('calibration_override', { reason: reason.trim() });
        setOpen(false);
        setReason('');
    };

    return (
        <div className="space-y-2">
            {blocking.length > 0 && (
                <div role="alert" className="rounded-lg px-3 py-2 text-sm"
                    style={{ background: override ? TONE.warn.bg : TONE.block.bg, border: `1px solid ${override ? TONE.warn.border : TONE.block.border}` }}>
                    <div className="flex items-start justify-between gap-3 flex-wrap">
                        <div style={{ minWidth: 0 }}>
                            <div className="font-semibold" style={{ color: override ? TONE.warn.color : TONE.block.color }}>
                                {override ? 'Calibration override granted for the next run' : 'Run blocked: required calibration not valid'}
                            </div>
                            <ul className="mt-1 text-xs" style={{ color: 'var(--text-secondary)' }}>
                                {blocking.map((b) => <li key={b.id}>• {b.reason}</li>)}
                            </ul>
                            {override && (
                                <div className="mt-1 text-xs" style={{ color: 'var(--text-secondary)' }}>
                                    By {override.by}: “{override.reason}”. The run will be marked in its report.
                                </div>
                            )}
                        </div>
                        {isAdmin && !running && (
                            override
                                ? <button type="button" style={btn('var(--text-muted)')}
                                    onClick={() => socket.emit('calibration_override', { cancel: true })}>Cancel override</button>
                                : <button type="button" style={btn(TONE.block.color)} onClick={() => setOpen(true)}>Override once…</button>
                        )}
                    </div>
                </div>
            )}
            {all.length > 0 && (
                <a href="/maintenance" className="rounded-lg px-3 py-2 text-xs flex flex-wrap items-center gap-x-4 gap-y-1"
                    title="Open the Maintenance page"
                    style={{ background: 'var(--bg-base)', border: '1px solid var(--border)', color: 'var(--text-secondary)', textDecoration: 'none' }}>
                    <span style={{ color: 'var(--text-muted)', fontWeight: 600 }}>Calibration</span>
                    {all.map((c) => (
                        <span key={c.id} title={c.summary}>
                            <span style={{ color: STATE_COLOR[c.state] || '#94a3b8', fontWeight: 600 }}>● {c.name}</span>
                            {' '}{remaining(c)}{required.has(c.id) ? ' (needed)' : ''}
                        </span>
                    ))}
                </a>
            )}
            <Dialog open={open} onClose={() => setOpen(false)} maxWidth="xs" fullWidth>
                <DialogTitle sx={{ fontSize: '1rem', fontWeight: 600 }}>Override calibration for one run</DialogTitle>
                <DialogContent>
                    <p className="text-sm mb-2" style={{ color: 'var(--text-secondary)' }}>
                        The next run of this program starts despite the invalid calibration. Your name and reason are
                        recorded in the audit history and in the run report.
                    </p>
                    <textarea
                        id="calibration-override-reason"
                        autoFocus rows={3} value={reason} onChange={(e) => setReason(e.target.value)}
                        placeholder="Reason (required)"
                        style={{ width: '100%', padding: 8, fontSize: 16, borderRadius: 6, border: '1px solid var(--border)', background: 'var(--bg-base)', color: 'var(--text-primary)' }}
                    />
                </DialogContent>
                <DialogActions>
                    <button type="button" style={btn('var(--text-muted)')} onClick={() => setOpen(false)}>Cancel</button>
                    <button type="button" style={btn(TONE.block.color)} disabled={!reason.trim()} onClick={submit}>Override</button>
                </DialogActions>
            </Dialog>
        </div>
    );
}

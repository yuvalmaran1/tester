'use client';
import * as React from 'react';

export const STATE_STYLE = {
    ok: { color: '#10b981', bg: 'rgba(16,185,129,0.12)' },
    due_soon: { color: '#d97706', bg: 'rgba(245,158,11,0.14)' },
    expired: { color: '#ef4444', bg: 'rgba(239,68,68,0.12)' },
    failed: { color: '#ef4444', bg: 'rgba(239,68,68,0.12)' },
    unknown: { color: '#94a3b8', bg: 'rgba(148,163,184,0.14)' },
};

export const fmtDays = (d) => {
    if (d === null || d === undefined) return null;
    if (d < 0) return `expired ${Math.abs(d).toFixed(1)} d ago`;
    return d >= 10 ? `${Math.floor(d)} days` : `${d.toFixed(1)} days`;
};

/** Share of the validity window still left (0..1), by days or runs, whichever is lower. */
const leftFraction = (c) => {
    const parts = [];
    if (c.valid_days && c.days_remaining != null) parts.push(Math.max(0, c.days_remaining) / c.valid_days);
    if (c.valid_runs && c.runs_remaining != null) parts.push(c.runs_remaining / c.valid_runs);
    return parts.length ? Math.min(1, Math.min(...parts)) : null;
};

/** One card per declared calibration / self-test / verification. */
export default function CalibrationStatusCards({ calibrations }) {
    if (!calibrations?.length) {
        return (
            <p className="text-sm" style={{ color: 'var(--text-muted)' }}>
                No calibrations or self-tests are declared for this tester. Add them in the DUT Editor.
            </p>
        );
    }
    return (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(min(100%, 280px), 1fr))', gap: 12 }}>
            {calibrations.map((c) => {
                const st = STATE_STYLE[c.state] || STATE_STYLE.unknown;
                const frac = leftFraction(c);
                const big = c.state === 'unknown' ? 'Never done'
                    : c.state === 'failed' ? 'Failed'
                        : (fmtDays(c.days_remaining) || (c.runs_remaining != null ? `${c.runs_remaining} runs` : c.state_label));
                return (
                    <div key={c.id} className="card" style={{ padding: 14, borderTop: `3px solid ${st.color}` }}>
                        <div className="flex items-start justify-between gap-2">
                            <div style={{ minWidth: 0 }}>
                                <div className="font-semibold" style={{ color: 'var(--text-primary)' }}>{c.name}</div>
                                <div className="text-xs" style={{ color: 'var(--text-muted)' }}>{c.kind_label} · {c.program}</div>
                            </div>
                            <span className="text-xs font-semibold" style={{ color: st.color, background: st.bg, padding: '2px 8px', borderRadius: 4, whiteSpace: 'nowrap' }}>
                                {c.state_label}
                            </span>
                        </div>
                        <div className="mt-3" style={{ fontSize: '1.6rem', fontWeight: 700, lineHeight: 1.1, color: st.color }}>{big}</div>
                        <div className="text-xs" style={{ color: 'var(--text-muted)' }}>
                            {c.state === 'unknown' || c.state === 'failed' ? (c.reason || '') : 'remaining'}
                        </div>
                        {frac !== null && (
                            <div style={{ height: 6, borderRadius: 3, background: 'var(--border)', marginTop: 8, overflow: 'hidden' }}>
                                <div style={{ width: `${Math.round(frac * 100)}%`, height: '100%', background: st.color }} />
                            </div>
                        )}
                        <dl className="mt-3 text-xs" style={{ display: 'grid', gridTemplateColumns: 'auto 1fr', gap: '3px 10px', color: 'var(--text-secondary)' }}>
                            <dt style={{ color: 'var(--text-muted)' }}>Last pass</dt>
                            <dd>{c.last_pass_run_id
                                ? <><a href={`/show_report/${c.last_pass_run_id}`} style={{ color: '#818cf8' }}>run #{c.last_pass_run_id}</a> · {String(c.last_pass_at).slice(0, 16)}</>
                                : '—'}</dd>
                            <dt style={{ color: 'var(--text-muted)' }}>Valid until</dt>
                            <dd>{c.valid_until ? String(c.valid_until).slice(0, 16) : '—'}</dd>
                            <dt style={{ color: 'var(--text-muted)' }}>Runs left</dt>
                            <dd>{c.runs_remaining != null ? `${c.runs_remaining} of ${c.valid_runs} (${c.runs_since} used)` : '—'}</dd>
                            <dt style={{ color: 'var(--text-muted)' }}>Validity</dt>
                            <dd>{[c.valid_days != null ? `${c.valid_days} days` : null, c.valid_runs != null ? `${c.valid_runs} runs` : null].filter(Boolean).join(' / ') || '—'}</dd>
                            {c.last_result && c.last_run_id !== c.last_pass_run_id && (
                                <>
                                    <dt style={{ color: 'var(--text-muted)' }}>Last attempt</dt>
                                    <dd><a href={`/show_report/${c.last_run_id}`} style={{ color: '#818cf8' }}>run #{c.last_run_id}</a> · {c.last_result}</dd>
                                </>
                            )}
                        </dl>
                    </div>
                );
            })}
        </div>
    );
}

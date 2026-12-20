'use client';

/**
 * Open faults for the dashboard (`state.tester.faults`). A whole-station fault means the
 * station is out of service and every run is refused; a fault limited to a calibration
 * only blocks the tests that require it. Faults are reported and resolved on the
 * Maintenance page.
 */
export default function FaultBanner({ faults }) {
    if (!faults?.length) return null;
    const station = faults.filter((f) => f.scope === 'station');
    const limited = faults.filter((f) => f.scope !== 'station');
    const line = (f) => (
        <li key={f.id}>
            • <strong>#{f.id} {f.asset}</strong>: {f.description}
            <span style={{ color: 'var(--text-muted)' }}> (reported by {f.reported_by || 'unknown'}, {f.reported_at.slice(0, 16)}
                {f.scope !== 'station' ? `; blocks tests requiring ${f.calibration_name || f.calibration}` : ''})</span>
        </li>
    );
    const box = (tone, title, items) => (
        <div role="alert" className="rounded-lg px-3 py-2 text-sm"
            style={{ background: tone.bg, border: `1px solid ${tone.border}` }}>
            <div className="flex items-start justify-between gap-3 flex-wrap">
                <div style={{ minWidth: 0 }}>
                    <div className="font-semibold" style={{ color: tone.color }}>{title}</div>
                    <ul className="mt-1 text-xs" style={{ color: 'var(--text-secondary)' }}>{items.map(line)}</ul>
                </div>
                <a href="/maintenance" className="text-xs font-semibold" style={{ color: tone.color, whiteSpace: 'nowrap' }}>
                    Resolve on Maintenance page →
                </a>
            </div>
        </div>
    );
    return (
        <div className="space-y-2">
            {station.length > 0 && box(
                { bg: 'rgba(239,68,68,0.10)', border: 'rgba(239,68,68,0.45)', color: 'var(--fail)' },
                'Station out of service: no tests can run until the fault is resolved', station)}
            {limited.length > 0 && box(
                { bg: 'rgba(245,158,11,0.08)', border: 'rgba(245,158,11,0.35)', color: '#d97706' },
                'Instrument fault reported', limited)}
        </div>
    );
}

'use client';

const TONE = {
    verified: { color: '#059669', bg: 'rgba(16,185,129,0.08)', border: 'rgba(16,185,129,0.35)' },
    modified: { color: 'var(--fail)', bg: 'rgba(239,68,68,0.08)', border: 'rgba(239,68,68,0.4)' },
    development: { color: '#d97706', bg: 'rgba(245,158,11,0.08)', border: 'rgba(245,158,11,0.35)' },
};

/**
 * Release check of the installed software (`state.tester.software`): verified against the
 * release manifest written by the installer, modified (runs are blocked), or a development build.
 */
export default function SoftwareStatus({ software }) {
    if (!software?.state) return null;
    const tone = TONE[software.state] || TONE.development;
    const title = {
        verified: `Software release ${software.version || ''} verified`,
        modified: `Software modified: not identical to release ${software.version || ''}`,
        development: 'Development build: not a released installation',
    }[software.state];
    return (
        <div role={software.state === 'modified' ? 'alert' : undefined} className="rounded-lg px-3 py-2 text-sm"
            style={{ background: tone.bg, border: `1px solid ${tone.border}` }}>
            <span className="font-semibold" style={{ color: tone.color }}>{title}</span>
            {software.release_hash && (
                <span className="text-xs" style={{ color: 'var(--text-muted)' }}> · release hash <code>{software.release_hash}</code></span>
            )}
            {software.state === 'modified' && (
                <>
                    <div className="text-xs mt-1" style={{ color: 'var(--text-secondary)' }}>
                        Runs are blocked until the released software is reinstalled. Locking the station does not clear this.
                    </div>
                    <ul className="text-xs mt-1" style={{ color: 'var(--text-secondary)', fontFamily: 'monospace' }}>
                        {(software.deviations || []).map((d) => <li key={d}>{d}</li>)}
                    </ul>
                </>
            )}
        </div>
    );
}

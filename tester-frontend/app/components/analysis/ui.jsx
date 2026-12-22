'use client';
import * as React from 'react';
import { fmt, pct } from './format';

export const CONTROL = {
    background: 'var(--bg-base)', border: '1px solid var(--border)', borderRadius: 8, color: 'var(--text-primary)',
    fontSize: '0.85rem', padding: '0.45rem 0.6rem', width: '100%', minHeight: 38, fontFamily: 'inherit',
};
export const BUTTON = {
    display: 'inline-flex', alignItems: 'center', border: '1px solid var(--border)', borderRadius: 8, padding: '0.4rem 0.8rem',
    fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-primary)', background: 'var(--bg-card)', cursor: 'pointer', minHeight: 36,
};

export const Field = ({ label, children, width = 160 }) => (
    <label style={{ display: 'block', flex: `1 1 ${width}px`, minWidth: 0, maxWidth: 280 }}>
        <span className="text-xs font-semibold" style={{ color: 'var(--text-secondary)', display: 'block', marginBottom: 4 }}>{label}</span>
        {children}
    </label>
);

/** Compact multiple choice: a button that opens a list of checkboxes. Nothing checked means all. */
export function MultiChoice({ label, options, value, onChange, labelOf = (o) => o, all = 'All' }) {
    const [open, setOpen] = React.useState(false);
    const box = React.useRef(null);
    React.useEffect(() => {
        if (!open) return undefined;
        const close = (e) => { if (e.key === 'Escape' || (e.type === 'pointerdown' && !box.current?.contains(e.target))) setOpen(false); };
        document.addEventListener('pointerdown', close);
        document.addEventListener('keydown', close);
        return () => { document.removeEventListener('pointerdown', close); document.removeEventListener('keydown', close); };
    }, [open]);
    const text = value.length === 0 ? all : value.map(labelOf).join(', ');
    return (
        <div ref={box} style={{ position: 'relative', flex: '1 1 160px', minWidth: 0, maxWidth: 280 }}>
            <span className="text-xs font-semibold" style={{ color: 'var(--text-secondary)', display: 'block', marginBottom: 4 }}>{label}</span>
            <button type="button" aria-label={`${label}: ${text}`} aria-expanded={open} onClick={() => setOpen(!open)}
                style={{ ...CONTROL, textAlign: 'left', display: 'flex', justifyContent: 'space-between', gap: 8, cursor: 'pointer' }}>
                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{text}</span><span aria-hidden="true">▾</span>
            </button>
            {open && (
                <div style={{ position: 'absolute', zIndex: 30, top: '100%', left: 0, marginTop: 4, minWidth: '100%', maxHeight: 280, overflowY: 'auto',
                    background: 'var(--bg-card)', border: '1px solid var(--border)', borderRadius: 8, padding: 6, boxShadow: '0 8px 24px rgba(0,0,0,0.25)' }}>
                    {options.length === 0 && <p className="text-xs" style={{ color: 'var(--text-muted)', padding: 6 }}>Nothing to choose from</p>}
                    {options.map((o) => (
                        <label key={o} style={{ display: 'flex', gap: 8, alignItems: 'center', padding: '6px 8px', fontSize: '0.85rem', cursor: 'pointer', whiteSpace: 'nowrap', color: 'var(--text-primary)' }}>
                            <input type="checkbox" checked={value.includes(o)}
                                onChange={(e) => onChange(e.target.checked ? [...value, o] : value.filter((v) => v !== o))} />
                            {labelOf(o)}
                        </label>
                    ))}
                </div>
            )}
        </div>
    );
}

const SEVERITY = {
    high: { label: 'High', icon: '▲', color: 'var(--fail)' },
    medium: { label: 'Medium', icon: '◆', color: 'var(--error)' },
    info: { label: 'Info', icon: '●', color: 'var(--running)' },
};

export const SeverityMark = ({ severity, short }) => {
    const s = SEVERITY[severity];
    return (
        <span className="text-xs font-semibold" style={{ color: 'var(--text-secondary)', whiteSpace: 'nowrap' }} title={`${s.label} priority`}>
            <span aria-hidden="true" style={{ color: s.color, marginRight: 4 }}>{s.icon}</span>{short ? '' : s.label}
        </span>
    );
};

const FIRST = 6;

export function Findings({ findings, compared = [], onOpen }) {
    const [all, setAll] = React.useState(false);
    const shown = all ? findings : findings.slice(0, FIRST);
    if (!findings.length) {
        return (
            <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>
                Nothing stands out.{compared.length > 0 && ` Compared by: ${compared.join(', ')}.`}
            </p>
        );
    }
    return (
        <>
            <ul style={{ listStyle: 'none', margin: 0, padding: 0 }}>
                {shown.map((f, i) => (
                    <li key={`${f.kind}-${f.title}-${i}`} style={{ display: 'grid', gridTemplateColumns: '78px 1fr', gap: 12, padding: '12px 0', borderTop: i ? '1px solid var(--border-soft)' : 'none' }}>
                        <SeverityMark severity={f.severity} />
                        <div style={{ minWidth: 0, maxWidth: '85ch' }}>
                            <p className="text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>{f.title}</p>
                            <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>{f.detail}</p>
                            <p className="text-sm" style={{ color: 'var(--text-muted)' }}>{f.action}</p>
                            {onOpen && f.tests.length > 0 && (
                                <p className="text-sm" style={{ display: 'flex', flexWrap: 'wrap', gap: '2px 14px', marginTop: 2 }}>
                                    {f.tests.slice(0, 4).map(([suite, name]) => (
                                        <button key={`${suite}/${name}`} type="button" onClick={() => onOpen(suite, name, f.evidence?.dimension)}
                                            style={{ color: 'var(--accent)', fontWeight: 600, cursor: 'pointer', padding: '4px 0' }}>
                                            Show {name}
                                        </button>
                                    ))}
                                </p>
                            )}
                        </div>
                    </li>
                ))}
            </ul>
            {findings.length > FIRST && (
                <button type="button" style={{ ...BUTTON, marginTop: 8 }} onClick={() => setAll(!all)}>
                    {all ? 'Show fewer' : `Show all ${findings.length} findings`}
                </button>
            )}
        </>
    );
}

export const Tile = ({ label, value, note }) => (
    <div style={{ background: 'var(--bg-card)', padding: '14px 18px', flex: '1 1 150px' }}>
        <p className="text-xs font-semibold" style={{ color: 'var(--text-secondary)' }}>{label}</p>
        <p style={{ fontSize: '1.6rem', fontWeight: 700, lineHeight: 1.25, color: 'var(--text-primary)' }}>{value}</p>
        {note && <p className="text-xs" style={{ color: 'var(--text-muted)' }}>{note}</p>}
    </div>
);
export const Tiles = ({ children }) => (
    <div className="mb-6" style={{ display: 'flex', flexWrap: 'wrap', gap: 1, background: 'var(--border)', border: '1px solid var(--border)', borderRadius: 12, overflow: 'hidden' }}>{children}</div>
);

const CELL = { padding: '8px 10px', fontSize: '0.82rem', borderBottom: '1px solid var(--border-soft)', whiteSpace: 'nowrap', color: 'var(--text-primary)' };
const HEAD = { ...CELL, fontSize: '0.74rem', fontWeight: 700, color: 'var(--text-secondary)', borderBottom: '1px solid var(--border)' };

/** Plain table. columns: [{ key, label, render, sort, left }]; numbers are right-aligned. */
export function DataTable({ columns, rows, rowKey, sort, onSort, onRow, rowLabel }) {
    return (
        <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontVariantNumeric: 'tabular-nums' }}>
                <thead>
                    <tr>
                        {columns.map((c) => (
                            <th key={c.key} style={{ ...HEAD, textAlign: c.left ? 'left' : 'right' }} title={c.hint}
                                aria-sort={sort?.key === c.key ? (sort.down ? 'descending' : 'ascending') : undefined}>
                                {c.sort && onSort ? (
                                    <button type="button" onClick={() => onSort(c.key)} style={{ font: 'inherit', color: 'inherit', cursor: 'pointer' }}>
                                        {c.label}{sort?.key === c.key ? (sort.down ? ' ↓' : ' ↑') : ''}
                                    </button>
                                ) : c.label}
                            </th>
                        ))}
                    </tr>
                </thead>
                <tbody>
                    {rows.map((r) => (
                        <tr key={rowKey(r)} onClick={onRow ? () => onRow(r) : undefined} className={onRow ? 'analysis-row' : undefined} style={{ cursor: onRow ? 'pointer' : 'default' }}>
                            {columns.map((c, i) => (
                                <td key={c.key} style={{ ...CELL, textAlign: c.left ? 'left' : 'right' }}>
                                    {i === 0 && onRow
                                        ? <button type="button" aria-label={rowLabel?.(r)} style={{ fontWeight: 600, color: 'var(--accent)', cursor: 'pointer', textAlign: 'left' }}>{c.render(r)}</button>
                                        : c.render(r)}
                                </td>
                            ))}
                        </tr>
                    ))}
                </tbody>
            </table>
        </div>
    );
}

export const groupColumns = (label, s) => [
    { key: 'group', label, left: true, render: (g) => g.group },
    { key: 'results', label: 'Results', render: (g) => g.results },
    { key: 'fail', label: 'Fail', render: (g) => pct(g.fail_rate) },
    ...(s.n ? [
        { key: 'mean', label: 'Average', render: (g) => fmt(g.mean, s.stat_decimals) },
        { key: 'sd', label: 'Std dev', render: (g) => (g.sd == null ? '–' : Number(g.sd.toPrecision(3))) },
        { key: 'min', label: 'Lowest', render: (g) => fmt(g.min, s.stat_decimals) },
        { key: 'max', label: 'Highest', render: (g) => fmt(g.max, s.stat_decimals) },
        { key: 'ppk', label: 'Ppk', render: (g) => (g.ppk == null ? '–' : g.ppk.toFixed(2)) },
    ] : []),
];

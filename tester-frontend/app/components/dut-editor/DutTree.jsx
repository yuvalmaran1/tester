'use client';
import { useRef, useState } from 'react';
import { Icon, typeMeta } from './icons';
import { FILE_KEY, splitKey } from './treeModel';
import { RUN_KIND_COLORS, RUN_KIND_LABELS } from '../../runKinds';

const BADGE = {
    abort: { bg: 'rgba(239,68,68,0.18)', color: '#ef4444' },
    skip: { bg: 'rgba(148,163,184,0.2)', color: '#64748b' },
    info: { bg: 'rgba(56,189,248,0.18)', color: '#0ea5e9' },
    retry: { bg: 'rgba(139,92,246,0.18)', color: '#8b5cf6' },
    reps: { bg: 'rgba(20,184,166,0.18)', color: '#0d9488' },
    lock: { bg: 'rgba(245,158,11,0.18)', color: '#d97706' },
    attr: { bg: 'rgba(99,102,241,0.18)', color: '#6366f1' },
    file: { bg: 'rgba(100,116,139,0.18)', color: '#64748b' },
    calibration: RUN_KIND_COLORS.calibration,
    self_test: RUN_KIND_COLORS.self_test,
    verification: RUN_KIND_COLORS.verification,
};
const KIND_SHORT = { calibration: 'CAL', self_test: 'SELF', verification: 'VER' };

const Badge = ({ kind, title, children }) => (
    <span className="dte-badge" title={title} style={{ background: BADGE[kind].bg, color: BADGE[kind].color }}>{children}</span>
);

function badges(row, obj) {
    if (!obj) return null;
    const b = [];
    if (row.kind === 'testcase') {
        if (obj.abortonfailure) b.push(<Badge key="a" kind="abort" title="Abort run on failure">STOP</Badge>);
        if (obj.infoonly) b.push(<Badge key="i" kind="info" title="Info only">INFO</Badge>);
        if (obj.skip) b.push(<Badge key="s" kind="skip" title="Skipped by default">SKIP</Badge>);
    }
    if (row.kind === 'suite' && obj[FILE_KEY]) b.push(<Badge key="f" kind="file" title={`Stored in ${obj[FILE_KEY]}`}>FILE</Badge>);
    if (row.kind === 'program' && KIND_SHORT[obj.kind]) {
        b.push(<Badge key="k" kind={obj.kind} title={`Kind: ${RUN_KIND_LABELS[obj.kind]}`}>{KIND_SHORT[obj.kind]}</Badge>);
    }
    if (row.kind === 'program' && obj.admin_only) b.push(<Badge key="l" kind="lock" title="Admin only">ADMIN</Badge>);
    if (row.kind === 'ref') {
        if (obj.reps > 1) b.push(<Badge key="r" kind="reps" title="Repetitions">×{obj.reps}</Badge>);
        if (obj.attr && Object.keys(obj.attr).length) b.push(<Badge key="at" kind="attr" title="Attribute overrides">attr</Badge>);
    }
    if (['testcase', 'suite', 'program', 'ref'].includes(row.kind) && obj.retry > 0) {
        b.push(<Badge key="rt" kind="retry" title="Retries">↻{obj.retry}</Badge>);
    }
    return b;
}

const CONTAINERS = new Set(['suite', 'program']);

/**
 * The DUT hierarchy as an indented list.
 * `dropRuleFor(src, tgt, zone)` decides whether a drop is allowed; `onDrop(src, rule, copy)` applies it.
 */
export default function DutTree({
    rows, index, selKey, expanded, filtering, changed, issueLevels, readOnly,
    onSelect, onToggle, onContextMenu, dropRuleFor, onDrop,
}) {
    const dragKey = useRef(null);
    const [hint, setHint] = useState(null); // {key, cls}

    const zoneCandidates = (e, row) => {
        const r = e.currentTarget.getBoundingClientRect();
        const y = (e.clientY - r.top) / r.height;
        const half = y < 0.5 ? 'before' : 'after';
        return CONTAINERS.has(row.kind) && y > 0.25 && y < 0.75 ? ['into', half] : [half];
    };
    const resolve = (e, row) => {
        for (const zone of zoneCandidates(e, row)) {
            const rule = dropRuleFor(dragKey.current, row.key, zone);
            if (rule) return { zone, rule };
        }
        return null;
    };

    return (
        <div role="tree" aria-label="DUT configuration" style={{ padding: '0.35rem 0', userSelect: 'none' }}>
            {rows.map((row) => {
                const ind = 8 + row.depth * 16;
                const obj = index[splitKey(row.key).id]?.obj;
                const meta = typeMeta(row.icon);
                const level = issueLevels.get(row.key);
                const cls = ['dte-row'];
                if (row.key === selKey) cls.push('dte-sel');
                if (row.kind === 'testcase' && obj?.skip) cls.push('dte-skipped');
                if (hint?.key === row.key) cls.push(hint.cls);
                const isOpen = filtering || expanded.has(row.key);
                return (
                    <div
                        key={row.key}
                        role="treeitem"
                        aria-selected={row.key === selKey}
                        aria-expanded={row.hasKids ? isOpen : undefined}
                        data-key={row.key}
                        className={cls.join(' ')}
                        style={{ paddingLeft: ind, '--dte-ind': `${ind + 20}px` }}
                        draggable={!readOnly && !!row.draggable}
                        onClick={() => onSelect(row.key)}
                        onDoubleClick={() => row.hasKids && onToggle(row.key)}
                        onContextMenu={(e) => { e.preventDefault(); onSelect(row.key); onContextMenu(row.key, e.clientX, e.clientY); }}
                        onDragStart={(e) => {
                            dragKey.current = row.key;
                            e.dataTransfer.effectAllowed = 'copyMove';
                            e.dataTransfer.setData('text/plain', row.key);
                            e.currentTarget.classList.add('dte-dragging');
                        }}
                        onDragEnd={(e) => { dragKey.current = null; setHint(null); e.currentTarget.classList.remove('dte-dragging'); }}
                        onDragOver={(e) => {
                            if (!dragKey.current) return;
                            const res = resolve(e, row);
                            if (!res) {
                                e.dataTransfer.dropEffect = 'none';
                                if (hint?.key !== row.key || hint.cls !== 'dte-drop-deny') setHint({ key: row.key, cls: 'dte-drop-deny' });
                                return;
                            }
                            e.preventDefault();
                            e.dataTransfer.dropEffect = res.rule.link || e.ctrlKey ? 'copy' : 'move';
                            const c = `dte-drop-${res.zone}`;
                            if (hint?.key !== row.key || hint.cls !== c) setHint({ key: row.key, cls: c });
                        }}
                        onDragLeave={() => setHint((h) => (h?.key === row.key ? null : h))}
                        onDrop={(e) => {
                            e.preventDefault();
                            const res = dragKey.current && resolve(e, row);
                            setHint(null);
                            if (res) onDrop(dragKey.current, res.rule, e.ctrlKey);
                            dragKey.current = null;
                        }}
                    >
                        <span
                            onClick={(e) => { if (row.hasKids && !filtering) { e.stopPropagation(); onToggle(row.key); } }}
                            style={{ width: 14, height: 14, display: 'inline-flex', color: 'var(--text-muted)', flexShrink: 0 }}
                        >
                            {row.hasKids && !filtering && (
                                <Icon name="chevron" size={12} style={{ transform: isOpen ? 'rotate(90deg)' : 'none', transition: 'transform .12s' }} />
                            )}
                        </span>
                        <Icon name={row.icon} size={15} color={meta.color} />
                        <span className="dte-lbl" style={{
                            overflow: 'hidden', textOverflow: 'ellipsis',
                            color: row.kind === 'hook' || row.kind === 'sn' ? 'var(--text-muted)' : row.kind === 'folder' ? 'var(--text-muted)' : 'var(--text-primary)',
                            fontStyle: row.kind === 'hook' || row.kind === 'sn' ? 'italic' : 'normal',
                            fontWeight: row.kind === 'folder' ? 700 : row.kind === 'dut' ? 600 : 400,
                            fontSize: row.kind === 'folder' ? '0.68rem' : undefined,
                            textTransform: row.kind === 'folder' ? 'uppercase' : undefined,
                            letterSpacing: row.kind === 'folder' ? '0.06em' : undefined,
                        }}>
                            {row.label || <em style={{ color: 'var(--text-muted)' }}>(unnamed)</em>}
                            {row.kind === 'ref' && row.sub && <span style={{ color: 'var(--text-muted)', fontSize: '0.7rem' }}> → {row.sub}</span>}
                        </span>
                        <span style={{ marginLeft: 'auto', display: 'flex', gap: 4, alignItems: 'center', paddingLeft: 6, color: 'var(--text-muted)', fontSize: '0.7rem' }}>
                            {badges(row, obj)}
                            {level && (
                                <span title={level === 'error' ? 'Has errors' : 'Has warnings'} style={{
                                    width: 14, height: 14, borderRadius: '50%', color: '#fff', fontSize: '0.6rem', fontWeight: 800,
                                    display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                                    background: level === 'error' ? 'var(--fail)' : 'var(--error)',
                                }}>!</span>
                            )}
                            {changed.has(row.key) && <span title="Modified" style={{ width: 6, height: 6, borderRadius: '50%', background: 'var(--error)' }} />}
                            {row.meta && row.kind !== 'testcase' && <span>{row.meta}</span>}
                        </span>
                    </div>
                );
            })}
        </div>
    );
}

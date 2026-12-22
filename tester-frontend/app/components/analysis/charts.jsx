'use client';
import * as React from 'react';
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from 'recharts';
import { fmt, parseTime, pct, shortDate, ticks, valueRange } from './format';

const TICK = { fill: 'var(--text-muted)', fontSize: 11 };
const AXIS = { stroke: 'var(--border)' };
const SERIES = 'var(--accent)';
const MARGIN = { top: 18, right: 14, bottom: 2, left: 0 };

export const Tip = ({ rows }) => (
    <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border)', borderRadius: 8, padding: '6px 10px', fontSize: '0.75rem' }}>
        {rows.filter(Boolean).map(([value, label]) => (
            <div key={label}>
                <strong style={{ color: 'var(--text-primary)' }}>{value}</strong>{' '}
                <span style={{ color: 'var(--text-secondary)' }}>{label}</span>
            </div>
        ))}
    </div>
);
const tooltip = (rowsOf) => {
    const Content = ({ active, payload }) => (active && payload?.length ? <Tip rows={rowsOf(payload[0].payload)} /> : null);
    return <Content />;
};

export const ChartCard = ({ title, note, children }) => (
    <figure style={{ margin: 0, minWidth: 0 }}>
        <figcaption className="text-sm font-semibold" style={{ color: 'var(--text-primary)', marginBottom: 6 }}>{title}</figcaption>
        {children}
        {note && <p className="text-xs" style={{ color: 'var(--text-muted)', marginTop: 4 }}>{note}</p>}
    </figure>
);

const limitsOf = (s) => [{ name: 'min', value: s.lo }, { name: 'max', value: s.hi }];
// recharts only recognises ReferenceLine as a direct child, so this returns elements
function limitLines(shown, s) {
    return shown.map((l) => (
        <ReferenceLine key={l.name} y={l.value} stroke="var(--text-secondary)" strokeWidth={1.5} strokeDasharray="6 4"
            label={{ value: `${l.name} ${fmt(l.value, s.decimals)}`, position: 'insideBottomRight', fill: 'var(--text-primary)', fontSize: 11 }} />
    ));
}
const tickText = (list) => {
    const step = list.length > 1 ? list[1] - list[0] : 0;
    const digits = step ? Math.min(9, (String(Number(step.toPrecision(3))).split('.')[1] || '').length) : 3;
    return (v) => (list.length > 1 ? v.toFixed(digits) : fmt(v));
};

export function Histogram({ detail }) {
    const { histogram: bins, stats: s } = detail;
    const [active, setActive] = React.useState(null);
    if (!bins.length) return null;
    const { domain, shown } = valueRange(bins[0].x0, bins[bins.length - 1].x1, limitsOf(s));
    const at = (v) => ((v - domain[0]) / (domain[1] - domain[0])) * 100;
    const top = Math.max(...bins.map((b) => b.count));
    const levels = ticks([0, top], 4).filter((v) => Number.isInteger(v));
    const marks = ticks(domain);
    const text = tickText(marks);
    const label = { position: 'absolute', fontSize: 11, whiteSpace: 'nowrap', transform: 'translateX(-50%)' };
    return (
        <div style={{ position: 'relative', height: 230, marginLeft: 40, marginRight: 24 }} role="img"
            aria-label={`Histogram of ${s.n} readings from ${fmt(s.min, s.stat_decimals)} to ${fmt(s.max, s.stat_decimals)} ${s.unit}`}>
            <div style={{ position: 'absolute', inset: '18px 0 24px 0', borderBottom: '1px solid var(--border)' }}>
                {levels.map((v) => (
                    <div key={v} style={{ position: 'absolute', left: 0, right: 0, bottom: `${(v / top) * 96}%`, borderTop: v ? '1px solid var(--border-soft)' : 'none' }}>
                        <span style={{ position: 'absolute', right: '100%', top: -8, paddingRight: 8, fontSize: 11, color: 'var(--text-muted)' }}>{v}</span>
                    </div>
                ))}
                {bins.map((b, i) => b.count > 0 && (
                    <div key={b.x0} onPointerEnter={() => setActive(i)} onPointerLeave={() => setActive(null)}
                        style={{ position: 'absolute', left: `${at(b.x0)}%`, width: `${at(b.x1) - at(b.x0)}%`, minWidth: 4, top: 0, bottom: 0, padding: '0 1px' }}>
                        <div style={{ position: 'absolute', left: 1, right: 1, bottom: 0, height: `${(b.count / top) * 96}%`, minHeight: 2,
                            background: SERIES, opacity: active === i ? 0.75 : 1, borderRadius: '3px 3px 0 0' }} />
                    </div>
                ))}
                {shown.map((l) => (
                    <React.Fragment key={l.name}>
                        <i style={{ position: 'absolute', left: `${at(l.value)}%`, top: 0, bottom: 0, borderLeft: '1.5px dashed var(--text-secondary)', pointerEvents: 'none' }} />
                        <span style={{ ...label, left: `${at(l.value)}%`, bottom: '100%', color: 'var(--text-primary)' }}>{l.name} {fmt(l.value, s.decimals)}</span>
                    </React.Fragment>
                ))}
                {marks.map((m) => <span key={m} style={{ ...label, left: `${at(m)}%`, top: '100%', marginTop: 4, color: 'var(--text-muted)' }}>{text(m)}</span>)}
                {active != null && (
                    <div style={{ position: 'absolute', zIndex: 2, bottom: '70%', pointerEvents: 'none', whiteSpace: 'nowrap',
                        ...(at(bins[active].x0) > 50 ? { right: `${100 - at(bins[active].x0)}%` } : { left: `${at(bins[active].x1)}%` }) }}>
                        <Tip rows={[[bins[active].count, bins[active].count === 1 ? 'reading' : 'readings'],
                            [`${fmt(bins[active].x0, s.stat_decimals)} to ${fmt(bins[active].x1, s.stat_decimals)}`, s.unit]]} />
                    </div>
                )}
            </div>
        </div>
    );
}

export function OverTime({ detail, onOpenRun }) {
    const { stats: s } = detail;
    const points = detail.points.map((p) => ({ ...p, x: parseTime(p.t).getTime() })).filter((p) => p.x);
    if (points.length < 2) return null;
    const values = points.map((p) => p.v);
    const { domain, shown } = valueRange(Math.min(...values), Math.max(...values), limitsOf(s));
    const marks = ticks(domain, 4);
    const open = (p) => onOpenRun(p.run_id ?? p.payload?.run_id);
    const dot = (color, r) => {
        const Dot = ({ cx, cy }) => <g><circle cx={cx} cy={cy} r={10} fill="transparent" /><circle cx={cx} cy={cy} r={r} fill={color} /></g>;
        return <Dot />;
    };
    return (
        <ResponsiveContainer width="100%" height={230}>
            <ScatterChart margin={MARGIN}>
                <CartesianGrid vertical={false} stroke="var(--border-soft)" />
                <XAxis type="number" dataKey="x" domain={['dataMin', 'dataMax']} tickCount={5} tickFormatter={shortDate} tick={TICK} axisLine={AXIS} tickLine={false} />
                <YAxis type="number" dataKey="v" domain={domain} ticks={marks} tickFormatter={tickText(marks)} tick={TICK} axisLine={false} tickLine={false} width={56} />
                <Tooltip content={tooltip((p) => [
                    [`${fmt(p.v, s.decimals)} ${s.unit}`.trim(), p.result], [p.serial || 'no serial', `run ${p.run_id}`], [p.t.slice(0, 16), ' ']])} />
                {limitLines(shown, s)}
                <Scatter data={points.filter((p) => p.result !== 'FAIL')} shape={dot(SERIES, 2.4)} onClick={open} cursor="pointer" isAnimationActive={false} />
                <Scatter data={points.filter((p) => p.result === 'FAIL')} shape={dot('var(--fail)', 4)} onClick={open} cursor="pointer" isAnimationActive={false} />
            </ScatterChart>
        </ResponsiveContainer>
    );
}

/** Average of each group on the range that holds 90 % of its readings, on one scale with the limits. */
export function GroupRanges({ detail }) {
    const { stats: s } = detail;
    const groups = detail.groups.filter((g) => g.n).slice(-24);
    if (groups.length < 2) return null;
    const { domain, shown } = valueRange(Math.min(...groups.map((g) => g.p5)), Math.max(...groups.map((g) => g.p95)), limitsOf(s));
    const at = (v) => `${((v - domain[0]) / (domain[1] - domain[0])) * 100}%`;
    const marks = ticks(domain, 4);
    const text = tickText(marks);
    return (
        <div style={{ display: 'grid', gridTemplateColumns: 'minmax(40px, max-content) 1fr', columnGap: 10, fontSize: '0.75rem', paddingRight: 24 }}>
            <span />
            <div style={{ position: 'relative', height: 18 }}>
                {shown.map((l) => (
                    <span key={l.name} style={{ position: 'absolute', left: at(l.value), transform: 'translateX(-50%)', whiteSpace: 'nowrap', color: 'var(--text-primary)', fontSize: 11 }}>
                        {l.name} {fmt(l.value, s.decimals)}
                    </span>
                ))}
            </div>
            {groups.map((g) => (
                <div key={g.group} style={{ display: 'contents' }}>
                    <span style={{ color: 'var(--text-secondary)', lineHeight: '24px', maxWidth: 130, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={g.group}>{g.group}</span>
                    <div style={{ position: 'relative', height: 24 }}
                        title={`${g.group}: average ${fmt(g.mean, s.stat_decimals)} ${s.unit}, 90 % between ${fmt(g.p5, s.stat_decimals)} and ${fmt(g.p95, s.stat_decimals)}, ${g.n} readings`}>
                        {marks.map((m) => <i key={m} style={{ position: 'absolute', left: at(m), top: 0, bottom: 0, borderLeft: '1px solid var(--border-soft)' }} />)}
                        {shown.map((l) => <i key={l.name} style={{ position: 'absolute', left: at(l.value), top: 0, bottom: 0, borderLeft: '1.5px dashed var(--text-secondary)' }} />)}
                        <i style={{ position: 'absolute', left: at(g.p5), width: `calc(${at(g.p95)} - ${at(g.p5)})`, minWidth: 2, top: 8, height: 8, borderRadius: 4, background: SERIES, opacity: 0.32 }} />
                        <i style={{ position: 'absolute', left: at(g.mean), top: 7, width: 10, height: 10, marginLeft: -5, borderRadius: 5, background: SERIES, boxShadow: '0 0 0 2px var(--bg-card)' }} />
                    </div>
                </div>
            ))}
            <span />
            <div style={{ position: 'relative', height: 18, borderTop: '1px solid var(--border)', color: 'var(--text-muted)', fontSize: 11 }}>
                {marks.map((m) => <span key={m} style={{ position: 'absolute', left: at(m), top: 2, transform: 'translateX(-50%)' }}>{text(m)}</span>)}
            </div>
        </div>
    );
}

export function YieldTrend({ trend }) {
    const data = trend.filter((g) => g.units);
    if (data.length < 2) return null;
    const low = Math.max(0, Math.floor((Math.min(...data.map((d) => d.first_pass_yield)) - 0.02) * 10) / 10);
    return (
        <ResponsiveContainer width="100%" height={210}>
            <LineChart data={data} margin={{ ...MARGIN, top: 10 }}>
                <CartesianGrid vertical={false} stroke="var(--border-soft)" />
                <XAxis dataKey="group" tick={TICK} axisLine={AXIS} tickLine={false} minTickGap={24} />
                <YAxis domain={[low, 1]} ticks={ticks([low, 1], 4)} tickFormatter={(v) => `${Math.round(v * 100)} %`} tick={TICK} axisLine={false} tickLine={false} width={48} />
                <Tooltip cursor={{ stroke: 'var(--border)' }} content={tooltip((d) => [
                    [pct(d.first_pass_yield), 'first-pass yield'], [`${d.first_pass} of ${d.units}`, 'units'], [d.group, ' ']])} />
                <Line dataKey="first_pass_yield" stroke={SERIES} strokeWidth={2} isAnimationActive={false}
                    dot={{ r: 4, fill: SERIES, stroke: 'var(--bg-card)', strokeWidth: 2 }} activeDot={{ r: 5 }} />
            </LineChart>
        </ResponsiveContainer>
    );
}

export function Pareto({ items, onOpen }) {
    const top = items[0]?.count || 1;
    return (
        <div style={{ display: 'grid', gridTemplateColumns: 'minmax(80px, max-content) 1fr', gap: '4px 10px', fontSize: '0.8rem' }}>
            {items.slice(0, 8).map((p) => (
                <button key={`${p.suite}/${p.name}`} type="button" onClick={() => onOpen(p.suite, p.name)}
                    style={{ display: 'contents', cursor: 'pointer', textAlign: 'left' }}>
                    <span style={{ color: 'var(--text-secondary)', maxWidth: 170, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', textAlign: 'left' }} title={p.name}>{p.name}</span>
                    <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                        <i style={{ height: 14, width: `${(p.count / top) * 68}%`, minWidth: 3, background: SERIES, borderRadius: '0 4px 4px 0' }} />
                        <span style={{ color: 'var(--text-primary)', whiteSpace: 'nowrap' }}>{p.count} ({pct(p.share)})</span>
                    </span>
                </button>
            ))}
        </div>
    );
}

export function Curves({ detail }) {
    const { curves, limits, stats: s } = detail;
    if (!curves?.length) return null;
    return (
        <ResponsiveContainer width="100%" height={300}>
            <LineChart margin={{ ...MARGIN, bottom: 18 }}>
                <CartesianGrid vertical={false} stroke="var(--border-soft)" />
                <XAxis type="number" dataKey="x" domain={['dataMin', 'dataMax']} allowDuplicatedCategory={false} tick={TICK} axisLine={AXIS} tickLine={false}
                    label={limits.x_unit ? { value: limits.x_unit, position: 'insideBottom', offset: -10, fill: 'var(--text-secondary)', fontSize: 12 } : undefined} />
                <YAxis type="number" dataKey="y" domain={['auto', 'auto']} tick={TICK} axisLine={false} tickLine={false} width={56}
                    label={s.unit ? { value: s.unit, angle: -90, position: 'insideLeft', fill: 'var(--text-secondary)', fontSize: 12 } : undefined} />
                {[...curves].reverse().map((c) => (
                    <Line key={c.run_id} data={c.points} dataKey="y" name={`run ${c.run_id}`} dot={false} isAnimationActive={false} strokeWidth={1.5}
                        stroke={c.result === 'FAIL' ? 'var(--fail)' : SERIES} strokeOpacity={c.result === 'FAIL' ? 0.9 : 0.35} />
                ))}
                {['min', 'max'].map((k) => limits[k]?.length > 0 && (
                    <Line key={k} data={limits[k]} dataKey="y" dot={false} isAnimationActive={false} stroke="var(--text-secondary)" strokeWidth={1.5} strokeDasharray="6 4" />
                ))}
            </LineChart>
        </ResponsiveContainer>
    );
}

/** Where the readings sit inside the limits: track = limits, band = 90 % of the readings, dot = average. */
export function LimitPosition({ t }) {
    if (t.mean == null || t.lo == null || t.hi == null || !(t.hi > t.lo)) return <span style={{ color: 'var(--text-muted)' }}>–</span>;
    const at = (v) => 4 + Math.min(1, Math.max(0, (v - t.lo) / (t.hi - t.lo))) * 92;
    return (
        <svg width="100" height="14" role="img" aria-label={`Average at ${Math.round(((t.mean - t.lo) / (t.hi - t.lo)) * 100)} % of the limit range`}>
            <rect x="4" y="5" width="92" height="4" rx="2" fill="var(--border)" />
            <rect x={at(t.p5)} y="4" width={Math.max(2, at(t.p95) - at(t.p5))} height="6" rx="2" fill={SERIES} opacity="0.45" />
            <circle cx={at(t.mean)} cy="7" r="3.5" fill={SERIES} />
        </svg>
    );
}

'use client';
import { CircularProgress } from '@mui/material';
import axios from 'axios';
import * as React from 'react';
import { ChartCard, LimitPosition, Pareto, YieldTrend } from '../components/analysis/charts';
import { duration, fmt, pct, sig } from '../components/analysis/format';
import TestDetail from '../components/analysis/TestDetail';
import { BUTTON, CONTROL, DataTable, Field, Findings, MultiChoice, SeverityMark, Tile, Tiles } from '../components/analysis/ui';
import { useConnection } from '../contexts/ConnectionContext';
import { RUN_KINDS, runKindLabel } from '../runKinds';

// The whole view is described by the address, so it can be bookmarked, shared and stepped back through
const DEFAULTS = { dut: '', period: '90', start: '', end: '', program: [], station: [], kind: [], mode: 'first', group_by: 'station', serial_prefix: '', demo: '', suite: '', name: '' };

export const readView = (search) => {
    const p = new URLSearchParams(search);
    return Object.fromEntries(Object.entries(DEFAULTS).map(([k, d]) => [k, Array.isArray(d) ? p.getAll(k) : (p.get(k) ?? d)]));
};
export const viewParams = (view, { all = false, test = true } = {}) => {
    const p = new URLSearchParams();
    Object.entries(view).forEach(([k, v]) => {
        if (!test && (k === 'suite' || k === 'name')) return;
        if (Array.isArray(v)) v.forEach((x) => p.append(k, x));
        else if (v !== '' && (all || v !== DEFAULTS[k])) p.append(k, v);
    });
    return p;
};

const PERIODS = [['7', 'Last 7 days'], ['30', 'Last 30 days'], ['90', 'Last 90 days'], ['365', 'Last year'], ['all', 'All time'], ['custom', 'Dates…']];
const GROUPS = [['station', 'Station'], ['program', 'Program'], ['version', 'Tester version'], ['operator', 'Operator'], ['day', 'Day'], ['week', 'Week'], ['month', 'Month']];
const RANK = { high: 3, medium: 2, info: 1 };
const errorText = (e) => e.response?.data?.error || (e.response ? `The tester answered with error ${e.response.status}` : 'No answer from the tester');

function TestsTable({ tests, findings, onOpen }) {
    const [sort, setSort] = React.useState(null);
    const [search, setSearch] = React.useState('');
    const worst = React.useMemo(() => {
        const out = {};
        findings.forEach((f) => f.tests.forEach(([s, n]) => {
            const k = `${s}\n${n}`;
            if (!out[k] || RANK[f.severity] > RANK[out[k]]) out[k] = f.severity;
        }));
        return out;
    }, [findings]);
    const columns = [
        { key: 'name', label: 'Test', left: true, sort: (t) => t.name.toLowerCase(), render: (t) => t.name },
        { key: 'suite', label: 'Suite', left: true, sort: (t) => t.suite.toLowerCase(), render: (t) => <span style={{ color: 'var(--text-secondary)' }}>{t.suite}</span> },
        { key: 'finding', label: 'Finding', left: true, sort: (t) => RANK[worst[`${t.suite}\n${t.name}`]] || 0,
            render: (t) => (worst[`${t.suite}\n${t.name}`] ? <SeverityMark severity={worst[`${t.suite}\n${t.name}`]} /> : '') },
        { key: 'units', label: 'Units', sort: (t) => t.units, render: (t) => t.units },
        { key: 'fail', label: 'Fail', sort: (t) => t.fail_rate ?? -1, render: (t) => pct(t.fail_rate) },
        { key: 'mean', label: 'Average', render: (t) => (t.mean == null ? '–' : `${fmt(t.mean, t.stat_decimals)} ${t.unit}`) },
        { key: 'sd', label: 'Std dev', render: (t) => sig(t.sd) },
        { key: 'position', label: 'Within limits', left: true, hint: 'Track: the limits. Band: 90 % of the readings. Dot: average.', render: (t) => <LimitPosition t={t} /> },
        { key: 'ppk', label: 'Ppk', hint: 'Distance from the average to the nearest limit, in units of three standard deviations. 1.33 or more is the usual goal.',
            sort: (t) => t.ppk, render: (t) => (t.ppk == null ? '–' : t.ppk.toFixed(2)) },
        { key: 'time', label: 'Time', hint: 'Typical time the test takes', sort: (t) => t.seconds, render: (t) => duration(t.seconds) },
    ];
    const rows = tests.filter((t) => `${t.suite} ${t.name}`.toLowerCase().includes(search.trim().toLowerCase()));
    if (sort) {
        const value = columns.find((c) => c.key === sort.key).sort;
        rows.sort((a, b) => {
            const [x, y] = [value(a), value(b)];
            if (x == null || y == null) return (x == null) - (y == null);     // tests without the number go last
            return (x < y ? -1 : x > y ? 1 : 0) * (sort.down ? -1 : 1);
        });
    }
    // First click shows what is worst: highest rates and times, lowest Ppk
    const onSort = (key) => setSort((s) => (s?.key === key ? { key, down: !s.down } : { key, down: !['name', 'suite', 'ppk'].includes(key) }));
    return (
        <section className="card mb-6">
            <div className="flex items-center justify-between mb-2" style={{ gap: 12, flexWrap: 'wrap' }}>
                <h2 className="text-base font-semibold">Tests <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>{rows.length}</span></h2>
                <input type="search" aria-label="Find a test" placeholder="Find a test" value={search} onChange={(e) => setSearch(e.target.value)} style={{ ...CONTROL, width: 220 }} />
            </div>
            <DataTable columns={columns} rows={rows} rowKey={(t) => `${t.suite}\n${t.name}`} sort={sort} onSort={onSort}
                onRow={(t) => onOpen(t.suite, t.name)} rowLabel={(t) => `Show ${t.name}`} />
        </section>
    );
}

function Overview({ data, onOpen }) {
    const y = data.yield;
    const shares = data.yield.groups.filter((g) => g.units);
    return (
        <>
            <Tiles>
                <Tile label="First-pass yield" value={pct(y.first_pass_yield)}
                    note={y.units ? `${y.first_pass} of ${y.units} units. 95 % range: ${pct(y.first_pass_ci[0])} to ${pct(y.first_pass_ci[1])}` : 'No finished units'} />
                <Tile label="Final yield" value={pct(y.final_yield)} note={`${y.retested} units tested again`} />
                <Tile label="Runs" value={y.runs} note={Object.entries(y.results).map(([k, n]) => `${n} ${k}`).join(', ')} />
                <Tile label="Typical run time" value={duration(y.median_seconds)} />
            </Tiles>
            {data.notes.length > 0 && (
                <ul className="text-sm mb-6" style={{ color: 'var(--text-secondary)', paddingLeft: 18, listStyle: 'disc' }}>
                    {data.notes.map((n) => <li key={n}>{n}</li>)}
                </ul>
            )}
            <section className="card mb-6">
                <h2 className="text-base font-semibold mb-1">Findings <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>{data.findings.length}</span></h2>
                <Findings findings={data.findings} compared={data.compared} onOpen={onOpen} />
            </section>
            {(y.trend.length > 1 || data.pareto.length > 0 || shares.length > 1) && (
                <section className="card mb-6">
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 380px), 1fr))', gap: '28px 32px' }}>
                        {y.trend.length > 1 && <ChartCard title={`First-pass yield by ${y.trend_by}`}><YieldTrend trend={y.trend} /></ChartCard>}
                        {data.pareto.length > 0 && <ChartCard title="Tests that fail in first runs" note="Share of the first runs that failed. A run can fail in several tests."><Pareto items={data.pareto} onOpen={onOpen} /></ChartCard>}
                        {shares.length > 1 && (
                            <ChartCard title={`Yield by ${data.group_label}`}>
                                <DataTable rowKey={(g) => g.group} rows={shares} columns={[
                                    { key: 'group', label: data.group_label, left: true, render: (g) => g.group },
                                    { key: 'units', label: 'Units', render: (g) => g.units },
                                    { key: 'first', label: 'First pass', render: (g) => pct(g.first_pass_yield) },
                                    { key: 'ci', label: '95 % range', render: (g) => `${pct(g.first_pass_ci[0])} to ${pct(g.first_pass_ci[1])}` },
                                    { key: 'final', label: 'Final', render: (g) => pct(g.final_yield) },
                                ]} />
                            </ChartCard>
                        )}
                    </div>
                </section>
            )}
            <TestsTable tests={data.tests} findings={data.findings} onOpen={onOpen} />
        </>
    );
}

export default function TestsPage() {
    const { isOnline, operatorName } = useConnection();
    const [view, setView] = React.useState(null);
    const [options, setOptions] = React.useState(null);
    const [data, setData] = React.useState(null);
    const [detail, setDetail] = React.useState(null);
    const [error, setError] = React.useState('');
    const [busy, setBusy] = React.useState(false);
    const [more, setMore] = React.useState(false);
    const top = React.useRef(null);

    React.useEffect(() => {
        const read = () => setView(readView(window.location.search));
        read();
        window.addEventListener('popstate', read);
        return () => window.removeEventListener('popstate', read);
    }, []);

    const change = React.useCallback((patch, step = false) => setView((v) => {
        const next = { ...v, ...patch };
        const qs = viewParams(next).toString();
        window.history[step ? 'pushState' : 'replaceState'](null, '', window.location.pathname + (qs ? `?${qs}` : ''));
        return next;
    }), []);

    // `operatorName` in the effects below: load again after a login, forget everything after a logout
    React.useEffect(() => {
        if (!isOnline) return;
        axios.get('/api/analysis/options').then((r) => setOptions(r.data.duts)).catch(() => setOptions(null));
    }, [isOnline, operatorName]);

    const dut = view?.dut || options?.[0]?.dut || '';
    const waiting = !view || !options || (view.period === 'custom' && !view.start && !view.end);
    const query = React.useMemo(() => {
        if (!view) return '';
        const q = viewParams({ ...view, dut }, { all: true, test: false });
        if (view.period === 'custom') q.delete('period');
        else { q.delete('start'); q.delete('end'); }
        return q.toString();
    }, [view, dut]);

    React.useEffect(() => {
        if (options === null) { setData(null); setDetail(null); return undefined; }
        if (waiting || !dut) return undefined;
        const abort = new AbortController();
        const timer = setTimeout(() => {        // typing a number should not start an analysis per digit
            setBusy(true);
            axios.get(`/api/analysis?${query}`, { signal: abort.signal })
                .then((r) => { setData(r.data); setError(''); setBusy(false); })
                .catch((e) => { if (!abort.signal.aborted) { setData(null); setError(errorText(e)); setBusy(false); } });
        }, 250);
        return () => { clearTimeout(timer); abort.abort(); };
    }, [query, waiting, dut, options]);

    const name = view?.name || '';
    const suite = view?.suite || '';
    React.useEffect(() => {
        if (!name || waiting || !dut) { setDetail(null); return undefined; }
        const abort = new AbortController();
        const q = new URLSearchParams(query);
        q.set('suite', suite);
        q.set('name', name);
        axios.get(`/api/analysis/test?${q}`, { signal: abort.signal })
            .then((r) => { setDetail(r.data); setError(''); })
            .catch((e) => { if (!abort.signal.aborted) { setDetail(null); setError(errorText(e)); } });
        return () => abort.abort();
    }, [name, suite, query, waiting, dut]);

    const open = (s, n, dimension) => {
        // Opened from a finding about batches: show the batches
        change({ suite: s, name: n, ...(dimension ? { group_by: dimension } : {}) }, true);
        top.current?.scrollIntoView?.();
    };

    if (!view) return null;
    const current = options?.find((d) => d.dut === dut);
    const groups = [...GROUPS, ...(Number(view.serial_prefix) > 0 ? [['serial', 'Serial number prefix']] : []),
        ...(current?.metadata || []).map((k) => [`meta:${k}`, k])];
    if (!groups.some(([k]) => k === view.group_by)) groups.push([view.group_by, view.group_by.replace(/^meta:/, '')]);
    const file = new URLSearchParams(query);
    if (name) { file.set('suite', suite); file.set('name', name); }
    const shown = detail && detail.stats.name === name && detail.stats.suite === suite ? detail : null;
    const extra = view.kind.length > 0 || view.mode !== 'first' || view.demo !== '' || view.serial_prefix !== '';

    return (
        <main ref={top} className="animate-fade-in p-6" style={{ maxWidth: 1500 }}>
            <div className="flex items-start justify-between mb-4" style={{ gap: 12, flexWrap: 'wrap' }}>
                <div style={{ minWidth: 0 }}>
                    {name && <button type="button" onClick={() => change({ suite: '', name: '' }, true)} className="text-sm" style={{ color: 'var(--accent)', fontWeight: 600, cursor: 'pointer', padding: '4px 0' }}>← All tests</button>}
                    <h1 className="text-2xl font-bold" style={{ color: 'var(--text-primary)' }}>{name || 'Analysis'}</h1>
                    <p className="text-sm" style={{ color: 'var(--text-muted)' }}>{name ? suite : 'Yield, statistics and findings across runs'}</p>
                </div>
                {data && data.yield.runs > 0 && (
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                        <a style={BUTTON} href={`/api/analysis/report.pdf?${file}`} target="_blank" rel="noreferrer">PDF report</a>
                        <a style={BUTTON} href={`/api/analysis/report.html?${file}`} target="_blank" rel="noreferrer">HTML report</a>
                        {!name && <a style={BUTTON} href={`/api/analysis/export.csv?${file}`}>Statistics (CSV)</a>}
                        <a style={BUTTON} href={`/api/analysis/export.csv?${file}&what=results`}>All results (CSV)</a>
                    </div>
                )}
            </div>

            <section className="card mb-6" aria-label="Selection">
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '12px 14px', alignItems: 'flex-end' }}>
                    <Field label="Device"><select style={CONTROL} value={dut} onChange={(e) => change({ dut: e.target.value, program: [], station: [], suite: '', name: '', group_by: view.group_by.startsWith('meta:') ? 'station' : view.group_by })}>
                        {!options?.length && <option value="">No runs yet</option>}
                        {(options || []).map((d) => <option key={d.dut} value={d.dut}>{d.dut}</option>)}
                    </select></Field>
                    <Field label="Period"><select style={CONTROL} value={view.period} onChange={(e) => change({ period: e.target.value })}>{PERIODS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
                    {view.period === 'custom' && <>
                        <Field label="From"><input type="date" style={CONTROL} value={view.start} max={view.end || undefined} onChange={(e) => change({ start: e.target.value })} /></Field>
                        <Field label="To"><input type="date" style={CONTROL} value={view.end} min={view.start || undefined} onChange={(e) => change({ end: e.target.value })} /></Field>
                    </>}
                    <MultiChoice label="Programs" options={current?.programs || []} value={view.program} onChange={(v) => change({ program: v })} />
                    <MultiChoice label="Stations" options={current?.stations || []} value={view.station} onChange={(v) => change({ station: v })} />
                    <Field label="Compare by"><select style={CONTROL} value={view.group_by} onChange={(e) => change({ group_by: e.target.value })}>{groups.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
                    <button type="button" style={BUTTON} aria-expanded={more || extra} onClick={() => setMore(!more)} disabled={extra}>More options</button>
                </div>
                {(more || extra) && (
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '12px 14px', alignItems: 'flex-end', marginTop: 14 }}>
                        <Field label="Batch: first characters of serial"><input type="number" min="0" max="64" placeholder="Not used" style={CONTROL} value={view.serial_prefix}
                            onChange={(e) => {
                                const n = Math.min(64, Math.max(0, Math.floor(Number(e.target.value))));
                                change({ serial_prefix: n ? String(n) : '', group_by: n ? 'serial' : (view.group_by === 'serial' ? 'station' : view.group_by) });
                            }} /></Field>
                        <Field label="Count"><select style={CONTROL} value={view.mode} onChange={(e) => change({ mode: e.target.value })}>
                            <option value="first">First result of each unit</option><option value="all">All results, with retests</option>
                        </select></Field>
                        <MultiChoice label="Run kinds" all="Production" options={RUN_KINDS} labelOf={runKindLabel} value={view.kind} onChange={(v) => change({ kind: v })} />
                        {(current?.demo_runs > 0 || view.demo) && (
                            <label className="text-sm" style={{ display: 'flex', gap: 6, alignItems: 'center', minHeight: 38, color: 'var(--text-secondary)' }}>
                                <input type="checkbox" checked={view.demo === '1'} onChange={(e) => change({ demo: e.target.checked ? '1' : '' })} /> Include demo runs ({current?.demo_runs || 0})
                            </label>
                        )}
                    </div>
                )}
            </section>

            {error && <p role="alert" className="card mb-6 text-sm" style={{ color: 'var(--fail)' }}>{error}</p>}
            {options?.length === 0 && <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>No finished runs yet. The analysis appears here after the first run.</p>}
            {busy && !data && <div className="flex justify-center py-16"><CircularProgress size={32} sx={{ color: 'var(--accent)' }} aria-label="Calculating" /></div>}
            <div style={{ opacity: busy ? 0.55 : 1, transition: 'opacity 0.15s' }} aria-busy={busy}>
                {!name && data && (data.yield.runs === 0 ? (
                    <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>
                        No runs match this selection.{current?.demo_runs > 0 && !view.demo && ` ${current.demo_runs} demo runs are left out; include them under More options.`}
                        {current && ` The last run of ${dut} was on ${current.last.slice(0, 10)}.`}
                    </p>
                ) : <Overview data={data} onOpen={open} />)}
                {name && shown && <TestDetail key={`${suite}\n${name}`} detail={shown} findings={(data?.findings || []).filter((f) => f.tests.some(([s, n]) => s === suite && n === name))} />}
            </div>
        </main>
    );
}

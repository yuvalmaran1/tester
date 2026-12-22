'use client';
import * as React from 'react';
import { ChartCard, Curves, GroupRanges, Histogram, OverTime } from './charts';
import { fmt, pct, sig } from './format';
import { BUTTON, DataTable, Findings, groupColumns, Tile, Tiles } from './ui';

const RESULT_COLOR = { PASS: 'var(--pass)', FAIL: 'var(--fail)', ERROR: 'var(--error)' };
const PAGE = 50;

export default function TestDetail({ detail, findings }) {
    const { stats: s, groups, rows, group_label: label } = detail;
    const [count, setCount] = React.useState(PAGE);
    const [only, setOnly] = React.useState('all');
    const openRun = (id) => id && window.open(`/show_report/${id}`, '_blank', 'noopener');
    const list = only === 'all' ? rows : rows.filter((r) => r.result === 'FAIL' || r.result === 'ERROR');
    const unit = s.unit ? ` ${s.unit}` : '';
    return (
        <>
            <Tiles>
                <Tile label="Failed" value={pct(s.fail_rate)} note={`${s.failed + s.errors} of ${s.results} results, ${s.units} units`} />
                {s.n > 0 && <Tile label="Average" value={`${fmt(s.mean, s.stat_decimals)}${unit}`} note={`Limits ${fmt(s.lo, s.decimals)} to ${fmt(s.hi, s.decimals)}`} />}
                {s.n > 0 && <Tile label="Standard deviation" value={`${sig(s.sd)}${unit}`} note={`Lowest ${fmt(s.min, s.stat_decimals)}, highest ${fmt(s.max, s.stat_decimals)}`} />}
                {s.ppk != null && <Tile label="Ppk" value={s.ppk.toFixed(2)} note={`At least ${s.ppk_low.toFixed(2)} with 95 % confidence. Goal: 1.33`} />}
            </Tiles>
            {findings.length > 0 && <section className="card mb-6"><h2 className="text-base font-semibold mb-1">Findings</h2><Findings findings={findings} /></section>}
            {s.n > 0 && (
                <section className="card mb-6">
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 400px), 1fr))', gap: '28px 32px' }}>
                        <ChartCard title={`Distribution${unit && ` [${s.unit}]`}`}><Histogram detail={detail} /></ChartCard>
                        <ChartCard title="Readings over time" note={`${s.failed ? 'Failed readings are red. ' : ''}Click a reading to open its run report.${detail.points.length < detail.points_total ? ` Showing ${detail.points.length} of ${detail.points_total}.` : ''}`}>
                            <OverTime detail={detail} onOpenRun={openRun} />
                        </ChartCard>
                        {groups.filter((g) => g.n).length > 1 && (
                            <ChartCard title={`By ${label}`} note="Dot: average. Bar: range that holds 90 % of the readings."><GroupRanges detail={detail} /></ChartCard>
                        )}
                    </div>
                </section>
            )}
            {detail.curves?.length > 0 && (
                <section className="card mb-6">
                    <ChartCard title={`Latest ${detail.curves.length} curves`} note="Failed curves are red, limits are dashed. Open a run report for exact values."><Curves detail={detail} /></ChartCard>
                </section>
            )}
            {groups.length > 1 && (
                <section className="card mb-6">
                    <h2 className="text-base font-semibold mb-2">By {label}</h2>
                    <DataTable columns={groupColumns(label, s)} rows={groups} rowKey={(g) => g.group} />
                </section>
            )}
            <section className="card mb-6">
                <div className="flex items-center justify-between mb-2" style={{ gap: 12, flexWrap: 'wrap' }}>
                    <h2 className="text-base font-semibold">Results <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>{detail.rows_total > rows.length ? `latest ${rows.length} of ${detail.rows_total}` : rows.length}</span></h2>
                    <label className="text-sm" style={{ display: 'flex', gap: 6, alignItems: 'center', color: 'var(--text-secondary)' }}>
                        <input type="checkbox" checked={only === 'bad'} onChange={(e) => { setOnly(e.target.checked ? 'bad' : 'all'); setCount(PAGE); }} /> Only failed
                    </label>
                </div>
                <DataTable rowKey={(r) => `${r.run_id}-${r.time}`} rows={list.slice(0, count)} columns={[
                    { key: 'run', label: 'Run', left: true, render: (r) => <a href={`/show_report/${r.run_id}`} target="_blank" rel="noreferrer" style={{ color: 'var(--accent)', fontWeight: 600 }}>#{r.run_id}</a> },
                    { key: 'time', label: 'Time', left: true, render: (r) => r.time.slice(0, 16) },
                    { key: 'serial', label: 'Serial number', left: true, render: (r) => r.serial || '–' },
                    { key: 'station', label: 'Station', left: true, render: (r) => r.station || '–' },
                    { key: 'program', label: 'Program', left: true, render: (r) => r.program || '–' },
                    ...(s.n ? [{ key: 'value', label: `Value${unit && ` [${s.unit}]`}`, render: (r) => fmt(r.value, s.decimals) }] : []),
                    { key: 'result', label: 'Result', left: true, render: (r) => <span style={{ color: RESULT_COLOR[r.result] || 'var(--text-secondary)', fontWeight: 700 }}>{r.result}</span> },
                ]} />
                {list.length > count && <button type="button" style={{ ...BUTTON, marginTop: 10 }} onClick={() => setCount(count + 200)}>Show more</button>}
                {list.length === 0 && <p className="text-sm" style={{ color: 'var(--text-muted)', padding: 10 }}>No failed results.</p>}
            </section>
        </>
    );
}

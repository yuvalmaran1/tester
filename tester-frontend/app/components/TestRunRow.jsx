'use client';
import { TableCell, TableRow } from '@mui/material';
import _ from 'lodash';
import RunKindBadge from './RunKindBadge';

const RESULT_META = {
    PASS: { color: '#10b981', bg: 'rgba(16,185,129,0.12)', border: 'rgba(16,185,129,0.3)' },
    FAIL: { color: '#ef4444', bg: 'rgba(239,68,68,0.12)', border: 'rgba(239,68,68,0.3)' },
    ERROR: { color: '#f59e0b', bg: 'rgba(245,158,11,0.12)', border: 'rgba(245,158,11,0.3)' },
    INCOMPLETE: { color: '#f97316', bg: 'rgba(249,115,22,0.12)', border: 'rgba(249,115,22,0.35)' },
    INVALID: { color: '#e11d48', bg: 'rgba(225,29,72,0.12)', border: 'rgba(225,29,72,0.35)' },
    SKIPPED: { color: 'var(--text-muted)', bg: 'rgba(100,116,139,0.1)', border: 'rgba(100,116,139,0.25)' },
    ABORTED: { color: '#a78bfa', bg: 'rgba(167,139,250,0.12)', border: 'rgba(167,139,250,0.3)' },
};
const DEFAULT_META = { color: '#60a5fa', bg: 'rgba(96,165,250,0.1)', border: 'rgba(96,165,250,0.25)' };

const formatDuration = (startDate, endDate) => {
    if (!startDate || !endDate) return '—';
    try {
        const ms = new Date(endDate) - new Date(startDate);
        if (ms < 0) return '—';
        const h = Math.floor(ms / 3600000);
        const m = Math.floor((ms % 3600000) / 60000);
        const s = Math.floor((ms % 60000) / 1000);
        return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
    } catch { return '—'; }
};

export default function TestRunRow({ row }) {
    const result = _.get(row, 'result', 'UNKNOWN');
    const meta = RESULT_META[result] || DEFAULT_META;
    const runId = _.get(row, 'run_id', '0');
    const sn = _.get(row, 'serial_number', '') || '';
    const op = _.get(row, 'operator', '') || '';
    const station = _.get(row, 'station_id', '') || '';
    const abortReason = _.get(row, 'abort_reason', '') || '';
    const abortedBy = _.get(row, 'aborted_by', '') || '';
    const stopTitle = abortReason ? abortReason + (abortedBy ? ` (${abortedBy})` : '') : undefined;

    return (
        <TableRow sx={{
            '&:hover': { backgroundColor: 'rgba(99,102,241,0.05)' },
            borderLeft: `2px solid ${meta.border}`,
            '& td': { borderBottom: '1px solid rgba(45,55,72,0.5)' },
        }}>
            {/* Download */}
            <TableCell align="center" sx={{ width: 56 }}>
                <div className="flex items-center justify-center gap-1">
                    <a
                        href={`/generate_report/${runId}`}
                        className="inline-flex items-center justify-center w-7 h-7 rounded-md transition-colors"
                        style={{ color: '#10b981', border: '1px solid rgba(16,185,129,0.3)' }}
                        title="Download HTML report"
                    >
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor">
                            <path d="M5 20h14v-2H5zM19 9h-4V3H9v6H5l7 7z" />
                        </svg>
                    </a>
                    <a
                        href={`/generate_report_pdf/${runId}`}
                        className="inline-flex items-center justify-center w-7 h-7 rounded-md transition-colors"
                        style={{ color: '#ef4444', border: '1px solid rgba(239,68,68,0.3)' }}
                        title="Download PDF report"
                    >
                        <span style={{ fontSize: '0.6rem', fontWeight: 700 }}>PDF</span>
                    </a>
                </div>
            </TableCell>

            {/* Run ID */}
            <TableCell align="center" sx={{ width: 72 }}>
                <a href={`/show_report/${runId}`}
                    style={{ color: '#818cf8', fontFamily: 'monospace', fontWeight: 700, fontSize: '0.8rem' }}>
                    #{runId}
                </a>
            </TableCell>

            {/* DUT */}
            <TableCell>
                <a href={`/show_report/${runId}`}
                    style={{ color: 'var(--text-primary)', fontWeight: 500, fontSize: '0.875rem' }}>
                    {_.get(row, 'dut', '')}
                </a>
            </TableCell>

            {/* Program */}
            <TableCell>
                <a href={`/show_report/${runId}`}
                    style={{ color: 'var(--text-secondary)', fontSize: '0.875rem' }}>
                    {_.get(row, 'program', '')}
                </a>
            </TableCell>

            {/* Kind */}
            <TableCell>
                <RunKindBadge kind={_.get(row, 'run_kind')} />
            </TableCell>

            {/* Serial Number */}
            <TableCell sx={{ fontFamily: 'monospace', fontSize: '0.75rem', color: sn ? 'var(--text-primary)' : 'var(--border)' }}>
                {sn || '—'}
            </TableCell>

            {/* Operator */}
            <TableCell sx={{ fontSize: '0.8rem', color: op ? 'var(--text-secondary)' : 'var(--border)' }}>
                {op || '—'}
            </TableCell>

            {/* Station */}
            <TableCell sx={{ fontSize: '0.8rem', color: station ? 'var(--text-secondary)' : 'var(--border)' }}>
                {station || '—'}
            </TableCell>

            {/* Start date */}
            <TableCell align="center" sx={{ fontFamily: 'monospace', fontSize: '0.75rem', color: 'var(--text-muted)' }}>
                {_.get(row, 'start_date', '')}
            </TableCell>

            {/* Duration */}
            <TableCell align="center" sx={{ fontFamily: 'monospace', fontSize: '0.75rem', color: 'var(--text-muted)' }}>
                {formatDuration(_.get(row, 'start_date'), _.get(row, 'end_date'))}
            </TableCell>

            {/* Result */}
            <TableCell align="center" sx={{ width: 96 }}>
                <span className="badge" title={stopTitle} style={{ backgroundColor: meta.bg, color: meta.color, border: `1px solid ${meta.border}` }}>
                    {result}
                </span>
            </TableCell>
        </TableRow>
    );
}

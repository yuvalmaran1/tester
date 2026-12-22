"use client";
import { Backdrop, CircularProgress, MenuItem, Paper, Select, Table, TableBody, TableCell, TableContainer, TableHead, TableRow } from "@mui/material";
import axios from 'axios';
import _ from 'lodash';
import * as React from "react";
import TestRunRow from '../components/TestRunRow';
import { useConnection } from '../contexts/ConnectionContext';
import { RUN_KINDS, runKindLabel, runKindOf } from '../runKinds';

const EMPTY_FILTERS = { dut: '', program: '', kind: '', serial_number: '', operator: '', station_id: '', result: '' };

const RESULTS = ['', 'PASS', 'INCOMPLETE', 'INVALID', 'FAIL', 'ERROR', 'SKIPPED', 'ABORTED'];

const FILTER_INPUT_SX = {
    background: 'var(--bg-base)',
    border: '1px solid var(--border)',
    borderRadius: 6,
    color: 'var(--text-primary)',
    fontSize: '0.75rem',
    padding: '0.3rem 0.5rem',
    outline: 'none',
    width: '100%',
};

export default function ResultsPage() {
    const { isOnline, connecting, operatorName } = useConnection();
    const [runs, setRuns] = React.useState([]);
    const [loading, setLoading] = React.useState(true);
    const [filters, setFilters] = React.useState(EMPTY_FILTERS);

    const getState = React.useCallback(() => {
        if (!isOnline) { setLoading(false); return; }
        setLoading(true);
        axios.get("/get_runs")
            .then((res) => {
                const sorted = [...res.data].sort((a, b) =>
                    new Date(b.start_date) - new Date(a.start_date)
                );
                setRuns(sorted);
                setLoading(false);
            })
            .catch(() => { setRuns([]); setLoading(false); });
    }, [isOnline]);

    React.useEffect(() => { if (isOnline) getState(); }, [isOnline, operatorName, getState]);

    const setFilter = (key, val) => setFilters(f => ({ ...f, [key]: val }));

    const filtered = runs.filter(r => {
        const match = (field, key) => {
            const fv = filters[key];
            if (!fv) return true;
            return String(_.get(r, field, '') || '').toLowerCase().includes(fv.toLowerCase());
        };
        if (filters.result && r.result !== filters.result) return false;
        if (filters.kind && runKindOf(r.run_kind) !== filters.kind) return false;
        return match('dut', 'dut') && match('program', 'program') &&
            match('serial_number', 'serial_number') && match('operator', 'operator') &&
            match('station_id', 'station_id');
    });

    const hasFilters = Object.values(filters).some(v => v !== '');

    return (
        <main className="animate-fade-in p-6">
            <Backdrop open={!isOnline} sx={{ color: '#fff', zIndex: 9999, backdropFilter: 'blur(4px)', backgroundColor: 'var(--overlay)' }}>
                <div className="text-center space-y-3">
                    <CircularProgress color="inherit" size={40} />
                    <p className="text-sm font-medium">{connecting ? 'Connecting…' : 'Backend Disconnected'}</p>
                </div>
            </Backdrop>

            {/* Header */}
            <div className="flex items-center justify-between mb-4">
                <div>
                    <h1 className="text-2xl font-bold" style={{ color: 'var(--text-primary)' }}>Runs</h1>
                    <p className="text-sm mt-0.5" style={{ color: 'var(--text-muted)' }}>
                        {hasFilters ? `${filtered.length} of ${runs.length}` : runs.length} run{runs.length !== 1 ? 's' : ''}
                        {hasFilters && ' (filtered)'}
                    </p>
                </div>
                <div className="flex items-center gap-3">
                    {hasFilters && (
                        <button
                            onClick={() => setFilters(EMPTY_FILTERS)}
                            className="px-3 py-1.5 rounded-lg text-xs font-medium transition-colors"
                            style={{ backgroundColor: 'rgba(239,68,68,0.1)', color: '#f87171', border: '1px solid rgba(239,68,68,0.25)' }}
                        >
                            Clear filters
                        </button>
                    )}
                    <button
                        onClick={getState}
                        disabled={!isOnline}
                        className="px-3 py-1.5 rounded-lg text-sm font-medium transition-colors disabled:opacity-40"
                        style={{ backgroundColor: 'rgba(99,102,241,0.12)', color: '#818cf8', border: '1px solid rgba(99,102,241,0.25)' }}
                    >
                        Refresh
                    </button>
                </div>
            </div>

            {loading ? (
                <div className="flex justify-center items-center py-24">
                    <CircularProgress size={32} sx={{ color: '#6366f1' }} />
                </div>
            ) : runs.length === 0 ? (
                <div className="flex flex-col items-center justify-center py-24 space-y-3">
                    <svg className="w-12 h-12" style={{ color: 'var(--border)' }} fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1}
                            d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
                    </svg>
                    <p className="text-sm font-medium" style={{ color: 'var(--text-secondary)' }}>No runs yet</p>
                </div>
            ) : (
                <TableContainer component={Paper} sx={{ borderRadius: '10px', border: '1px solid var(--border)' }}>
                    <Table stickyHeader size="small">
                        <TableHead>
                            <TableRow>
                                <TableCell align="center" sx={{ width: 56 }}>—</TableCell>
                                <TableCell align="center" sx={{ width: 72 }}>ID</TableCell>
                                <TableCell>Device</TableCell>
                                <TableCell>Program</TableCell>
                                <TableCell>Kind</TableCell>
                                <TableCell>Serial Number</TableCell>
                                <TableCell>Operator</TableCell>
                                <TableCell>Station</TableCell>
                                <TableCell align="center">Start Time</TableCell>
                                <TableCell align="center">Duration</TableCell>
                                <TableCell align="center" sx={{ width: 96 }}>Result</TableCell>
                            </TableRow>
                            {/* Filter row */}
                            <TableRow sx={{ '& th': { paddingTop: '4px', paddingBottom: '4px', backgroundColor: 'var(--bg-base)' } }}>
                                <TableCell /><TableCell />
                                <TableCell>
                                    <input style={FILTER_INPUT_SX} placeholder="Filter…" value={filters.dut}
                                        onChange={e => setFilter('dut', e.target.value)} />
                                </TableCell>
                                <TableCell>
                                    <input style={FILTER_INPUT_SX} placeholder="Filter…" value={filters.program}
                                        onChange={e => setFilter('program', e.target.value)} />
                                </TableCell>
                                <TableCell>
                                    <Select
                                        value={filters.kind}
                                        onChange={e => setFilter('kind', e.target.value)}
                                        displayEmpty
                                        size="small"
                                        sx={{
                                            fontSize: '0.7rem', color: filters.kind ? 'var(--text-primary)' : 'var(--text-muted)',
                                            '& .MuiOutlinedInput-notchedOutline': { borderColor: 'var(--border)' },
                                            '& .MuiSvgIcon-root': { color: 'var(--text-muted)' },
                                            minWidth: 96,
                                        }}
                                    >
                                        <MenuItem value=""><em style={{ color: 'var(--text-muted)', fontSize: '0.7rem' }}>All</em></MenuItem>
                                        {RUN_KINDS.map(k => (
                                            <MenuItem key={k} value={k} sx={{ fontSize: '0.75rem' }}>{runKindLabel(k)}</MenuItem>
                                        ))}
                                    </Select>
                                </TableCell>
                                <TableCell>
                                    <input style={FILTER_INPUT_SX} placeholder="Filter…" value={filters.serial_number}
                                        onChange={e => setFilter('serial_number', e.target.value)} />
                                </TableCell>
                                <TableCell>
                                    <input style={FILTER_INPUT_SX} placeholder="Filter…" value={filters.operator}
                                        onChange={e => setFilter('operator', e.target.value)} />
                                </TableCell>
                                <TableCell>
                                    <input style={FILTER_INPUT_SX} placeholder="Filter…" value={filters.station_id}
                                        onChange={e => setFilter('station_id', e.target.value)} />
                                </TableCell>
                                <TableCell /><TableCell />
                                <TableCell align="center">
                                    <Select
                                        value={filters.result}
                                        onChange={e => setFilter('result', e.target.value)}
                                        displayEmpty
                                        size="small"
                                        sx={{
                                            fontSize: '0.7rem', color: filters.result ? 'var(--text-primary)' : 'var(--text-muted)',
                                            '& .MuiOutlinedInput-notchedOutline': { borderColor: 'var(--border)' },
                                            '& .MuiSvgIcon-root': { color: 'var(--text-muted)' },
                                            minWidth: 80,
                                        }}
                                    >
                                        <MenuItem value=""><em style={{ color: 'var(--text-muted)', fontSize: '0.7rem' }}>All</em></MenuItem>
                                        {RESULTS.slice(1).map(r => (
                                            <MenuItem key={r} value={r} sx={{ fontSize: '0.75rem' }}>{r}</MenuItem>
                                        ))}
                                    </Select>
                                </TableCell>
                            </TableRow>
                        </TableHead>
                        <TableBody>
                            {filtered.length === 0 ? (
                                <TableRow>
                                    <TableCell colSpan={11} align="center" sx={{ py: 6, color: 'var(--text-secondary)', fontSize: '0.875rem' }}>
                                        No runs match the current filters
                                    </TableCell>
                                </TableRow>
                            ) : (
                                filtered.map((row, i) => <TestRunRow key={i} row={row} />)
                            )}
                        </TableBody>
                    </Table>
                </TableContainer>
            )}
        </main>
    );
}

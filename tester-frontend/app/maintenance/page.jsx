'use client';
import { CircularProgress, MenuItem, Paper, Select, Table, TableBody, TableCell, TableContainer, TableHead, TableRow } from '@mui/material';
import axios from 'axios';
import * as React from 'react';
import CalibrationStatusCards from '../components/CalibrationStatusCards';
import FaultsPanel from '../components/FaultsPanel';
import SoftwareStatus from '../components/SoftwareStatus';
import StationLockPanel from '../components/StationLockPanel';
import { useConnection } from '../contexts/ConnectionContext';
import { socket } from '../socket';

const INPUT = {
    background: 'var(--bg-base)', border: '1px solid var(--border)', borderRadius: 6, color: 'var(--text-primary)',
    fontSize: '0.85rem', padding: '0.45rem 0.6rem', outline: 'none', width: '100%', fontFamily: 'inherit',
};
const SELECT_SX = {
    fontSize: '0.8rem', minWidth: 150,
    '& .MuiOutlinedInput-notchedOutline': { borderColor: 'var(--border)' },
};
const TYPE_COLOR = {
    maintenance_run: '#6366f1',
    manual: '#0ea5e9',
    fault_reported: '#dc2626',
    fault_resolved: '#059669',
    calibration_state: '#d97706',
    calibration_override: '#e11d48',
    override_used: '#e11d48',
    station_locked: '#059669',
    station_unlocked: '#d97706',
    drift_detected: '#dc2626',
    software_modified: '#dc2626',
    software_verified: '#059669',
    station_config: '#4f46e5',
    dut_config: '#0284c7',
    db_backup: '#059669',
    downtime: '#d97706',
};
const BAD = new Set(['FAIL', 'ERROR', 'expired', 'failed']);

export default function MaintenancePage() {
    const { isOnline, operatorName } = useConnection();
    const [data, setData] = React.useState(null);
    const [error, setError] = React.useState('');
    const [loading, setLoading] = React.useState(true);
    const [currentOp, setCurrentOp] = React.useState(null);
    const [filters, setFilters] = React.useState({ type: '', category: '', start: '', end: '' });
    const [form, setForm] = React.useState({ category: '', text: '', asset: '' });
    const [formMsg, setFormMsg] = React.useState('');
    const [saving, setSaving] = React.useState(false);

    const params = React.useCallback(() => {
        const p = {};
        if (filters.type) p.types = filters.type;
        if (filters.category) p.category = filters.category;
        if (filters.start) p.start = filters.start;
        if (filters.end) p.end = filters.end;
        return p;
    }, [filters]);

    const load = React.useCallback(() => {
        setLoading(true);
        axios.get('/api/maintenance/log', { params: params() })
            .then((r) => { setData(r.data); setError(''); })
            .catch((e) => setError(e?.response?.status === 401 ? 'Log in to view the maintenance log.' : 'Could not load the maintenance log.'))
            .finally(() => setLoading(false));
    }, [params]);

    React.useEffect(() => { if (isOnline) load(); }, [isOnline, operatorName, load]);

    // Live calibration status & operator role from the tester state
    React.useEffect(() => {
        const apply = (t) => {
            if (!t) return;
            if ('operator' in t) setCurrentOp(t.operator ?? null);
            if (t.calibration) setData((d) => (d ? { ...d, calibration: t.calibration } : d));
            if (Array.isArray(t.faults)) setData((d) => (d ? { ...d, faults: t.faults } : d));
            if (t.software) setData((d) => (d ? { ...d, software: t.software } : d));
        };
        const onState = (s) => apply(s?.tester);
        socket.on('state', onState);
        socket.on('tester', apply);
        socket.emit('get_state');
        return () => { socket.off('state', onState); socket.off('tester', apply); };
    }, []);

    const submit = (e) => {
        e.preventDefault();
        if (!form.category || !form.text.trim()) { setFormMsg('Pick a category and describe what was done.'); return; }
        setSaving(true);
        axios.post('/api/maintenance/entries', form)
            .then(() => { setForm({ category: form.category, text: '', asset: '' }); setFormMsg('Entry added.'); load(); })
            .catch((err) => setFormMsg(err?.response?.data?.error || 'Could not add the entry.'))
            .finally(() => setSaving(false));
    };

    const qs = new URLSearchParams(params()).toString();
    const entries = data?.entries || [];
    const categories = data?.categories || [];

    return (
        <main className="animate-fade-in p-6 space-y-6">
            <div className="flex items-start justify-between gap-3 flex-wrap">
                <div>
                    <h1 className="text-2xl font-bold" style={{ color: 'var(--text-primary)' }}>Maintenance</h1>
                    <p className="text-sm mt-0.5" style={{ color: 'var(--text-muted)' }}>
                        Station lock, calibration and self-test status, and unified maintenance &amp; station log for {data?.station_id || '…'}
                    </p>
                </div>
                <div className="flex gap-2 flex-wrap">
                    <a href={`/api/maintenance/report.pdf?${qs}`} target="_blank" rel="noreferrer"
                        className="px-3 py-2 rounded-lg text-sm font-semibold"
                        style={{ backgroundColor: 'rgba(99,102,241,0.12)', color: '#818cf8', border: '1px solid rgba(99,102,241,0.25)' }}>
                        View report (PDF)
                    </a>
                    <a href={`/api/maintenance/report.pdf?${qs}${qs ? '&' : ''}download=1`}
                        className="px-3 py-2 rounded-lg text-sm font-semibold"
                        style={{ backgroundColor: 'rgba(239,68,68,0.1)', color: '#ef4444', border: '1px solid rgba(239,68,68,0.3)' }}>
                        ↓ Download PDF
                    </a>
                </div>
            </div>

            {error && <p className="text-sm" style={{ color: 'var(--fail)' }}>{error}</p>}

            {currentOp?.role === 'admin' && (
                <section>
                    <StationLockPanel showHistory={false} onChanged={load} />
                </section>
            )}

            {data && <SoftwareStatus software={data.software} />}

            {data && (
                <FaultsPanel faults={data.faults || []} calibrations={data.calibration?.calibrations || []} onChanged={load} />
            )}

            <section>
                <h2 className="text-sm font-semibold mb-3" style={{ color: 'var(--text-secondary)', textTransform: 'uppercase', letterSpacing: '0.08em' }}>
                    Calibration and self-test
                </h2>
                {data ? <CalibrationStatusCards calibrations={data.calibration?.calibrations || []} /> : (loading && <CircularProgress size={24} />)}
            </section>

            <section className="card" style={{ padding: 16 }}>
                <h2 className="text-sm font-semibold mb-3" style={{ color: 'var(--text-secondary)', textTransform: 'uppercase', letterSpacing: '0.08em' }}>
                    Add a maintenance entry
                </h2>
                <form onSubmit={submit} style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 220px), 1fr))', gap: 10, alignItems: 'end' }}>
                    <label className="text-xs" style={{ color: 'var(--text-muted)' }}>Category
                        <select id="mnt-category" style={INPUT} value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })}>
                            <option value="">Select…</option>
                            {categories.map((c) => <option key={c} value={c}>{c}</option>)}
                        </select>
                    </label>
                    <label className="text-xs" style={{ color: 'var(--text-muted)', gridColumn: 'span 2' }}>What was done
                        <input id="mnt-text" style={INPUT} value={form.text} maxLength={2000} placeholder="e.g. Replaced relay K3 on the fixture"
                            onChange={(e) => setForm({ ...form, text: e.target.value })} />
                    </label>
                    <label className="text-xs" style={{ color: 'var(--text-muted)' }}>Asset (optional)
                        <input id="mnt-asset" style={INPUT} value={form.asset} placeholder="Fixture or instrument serial"
                            onChange={(e) => setForm({ ...form, asset: e.target.value })} />
                    </label>
                    <button type="submit" disabled={saving}
                        style={{ minHeight: 38, borderRadius: 6, border: 0, background: 'linear-gradient(135deg,#6366f1,#4338ca)', color: '#fff', fontWeight: 600, fontSize: '0.85rem', cursor: 'pointer' }}>
                        Add entry
                    </button>
                </form>
                <p className="text-xs mt-2" style={{ color: 'var(--text-muted)' }}>
                    {formMsg || 'Entries are recorded with your name and time and cannot be edited; to correct one, add a new entry.'}
                </p>
            </section>

            <section>
                <div className="flex items-center gap-3 flex-wrap mb-3">
                    <h2 className="text-sm font-semibold" style={{ color: 'var(--text-secondary)', textTransform: 'uppercase', letterSpacing: '0.08em' }}>
                        Maintenance log {data ? `(${entries.length})` : ''}
                    </h2>
                    <Select size="small" displayEmpty value={filters.type} sx={SELECT_SX} onChange={(e) => setFilters({ ...filters, type: e.target.value })}>
                        <MenuItem value=""><em>All types</em></MenuItem>
                        {(data?.types || []).map((t) => <MenuItem key={t.id} value={t.id}>{t.label}</MenuItem>)}
                    </Select>
                    <Select size="small" displayEmpty value={filters.category} sx={SELECT_SX} onChange={(e) => setFilters({ ...filters, category: e.target.value })}>
                        <MenuItem value=""><em>All categories</em></MenuItem>
                        {categories.map((c) => <MenuItem key={c} value={c}>{c}</MenuItem>)}
                    </Select>
                    <input type="date" aria-label="From" style={{ ...INPUT, width: 150 }} value={filters.start} onChange={(e) => setFilters({ ...filters, start: e.target.value })} />
                    <input type="date" aria-label="To" style={{ ...INPUT, width: 150 }} value={filters.end} onChange={(e) => setFilters({ ...filters, end: e.target.value })} />
                </div>
                <TableContainer component={Paper} sx={{ borderRadius: '10px', border: '1px solid var(--border)' }}>
                    <Table size="small">
                        <TableHead>
                            <TableRow>
                                <TableCell sx={{ width: 150 }}>Time</TableCell>
                                <TableCell sx={{ width: 140 }}>Type</TableCell>
                                <TableCell>Category / item</TableCell>
                                <TableCell>Details</TableCell>
                                <TableCell sx={{ width: 140 }}>Operator</TableCell>
                            </TableRow>
                        </TableHead>
                        <TableBody>
                            {entries.length === 0 ? (
                                <TableRow><TableCell colSpan={5} align="center" sx={{ py: 5, color: 'var(--text-secondary)' }}>
                                    {loading ? 'Loading…' : 'No maintenance recorded for these filters'}
                                </TableCell></TableRow>
                            ) : entries.map((e) => (
                                <TableRow key={e.id}>
                                    <TableCell sx={{ fontFamily: 'monospace', fontSize: '0.75rem', color: 'var(--text-muted)' }}>{e.time.slice(0, 16)}</TableCell>
                                    <TableCell>
                                        <span className="text-xs font-semibold" style={{ color: TYPE_COLOR[e.type] || '#94a3b8' }}>{e.type_label}</span>
                                    </TableCell>
                                    <TableCell sx={{ fontSize: '0.8rem' }}>{e.category || '—'}</TableCell>
                                    <TableCell sx={{ fontSize: '0.8rem', color: BAD.has(e.result) ? 'var(--fail)' : 'var(--text-primary)' }}>
                                        {e.run_id && e.type === 'maintenance_run'
                                            ? <a href={`/show_report/${e.run_id}`} style={{ color: 'inherit', textDecoration: 'underline' }}>{e.text}</a>
                                            : e.text}
                                        {e.title && e.type === 'maintenance_run' && <span style={{ color: 'var(--text-muted)' }}> · {e.title}</span>}
                                        {e.asset && <span style={{ color: 'var(--text-muted)' }}> · asset {e.asset}</span>}
                                        {e.corrects && <span style={{ color: 'var(--text-muted)' }}> · corrects entry {e.corrects}</span>}
                                        {e.changed_files && e.changed_files.length > 0 && (
                                            <div style={{ marginTop: 2, fontFamily: 'monospace', fontSize: '0.72rem', color: 'var(--text-secondary)' }}>
                                                {e.changed_files.join(' · ')}
                                            </div>
                                        )}
                                    </TableCell>
                                    <TableCell sx={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>{e.operator || '—'}</TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </TableContainer>
            </section>
        </main>
    );
}

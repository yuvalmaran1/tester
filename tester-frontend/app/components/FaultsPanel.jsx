'use client';
import axios from 'axios';
import * as React from 'react';

const INPUT = {
    background: 'var(--bg-base)', border: '1px solid var(--border)', borderRadius: 6, color: 'var(--text-primary)',
    fontSize: '0.85rem', padding: '0.45rem 0.6rem', outline: 'none', width: '100%', fontFamily: 'inherit',
};
const BTN = (bg) => ({
    minHeight: 38, borderRadius: 6, border: 0, background: bg, color: '#fff', fontWeight: 600,
    fontSize: '0.85rem', cursor: 'pointer', padding: '0 14px',
});
const EMPTY = { asset: '', description: '', scope: 'station', calibration: '' };

/** One open fault with an inline "resolve" form. */
function OpenFault({ fault, onChanged }) {
    const [resolution, setResolution] = React.useState('');
    const [msg, setMsg] = React.useState('');
    const [busy, setBusy] = React.useState(false);
    const station = fault.scope === 'station';
    const resolve = (e) => {
        e.preventDefault();
        if (!resolution.trim()) { setMsg('Describe what was done to fix it.'); return; }
        setBusy(true);
        axios.post(`/api/maintenance/faults/${fault.id}/resolve`, { resolution: resolution.trim() })
            .then(() => { setResolution(''); setMsg(''); onChanged(); })
            .catch((err) => setMsg(err?.response?.data?.error || 'Could not resolve the fault.'))
            .finally(() => setBusy(false));
    };
    return (
        <div className="rounded-lg px-3 py-3" role="alert"
            style={{ background: station ? 'rgba(239,68,68,0.08)' : 'rgba(245,158,11,0.08)', border: `1px solid ${station ? 'rgba(239,68,68,0.4)' : 'rgba(245,158,11,0.35)'}` }}>
            <div className="text-sm font-semibold" style={{ color: station ? 'var(--fail)' : '#d97706' }}>
                Fault #{fault.id}: {fault.asset} · {station ? 'station out of service' : `blocks tests requiring ${fault.calibration_name || fault.calibration}`}
            </div>
            <div className="text-sm mt-1" style={{ color: 'var(--text-primary)' }}>{fault.description}</div>
            <div className="text-xs mt-1" style={{ color: 'var(--text-muted)' }}>
                Reported by {fault.reported_by || 'unknown'} at {fault.reported_at.slice(0, 16)}
                {fault.calibration ? ` · after resolving, ${fault.calibration_name || fault.calibration} must pass again` : ''}
            </div>
            <form onSubmit={resolve} className="mt-2" style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <input aria-label={`Resolution of fault ${fault.id}`} style={{ ...INPUT, flex: 1, minWidth: 220 }} value={resolution}
                    maxLength={2000} placeholder="What was done, e.g. DMM replaced with SN 5678"
                    onChange={(e) => setResolution(e.target.value)} />
                <button type="submit" disabled={busy} style={BTN('linear-gradient(135deg,#10b981,#059669)')}>Resolve</button>
            </form>
            {msg && <p className="text-xs mt-1" style={{ color: 'var(--fail)' }}>{msg}</p>}
        </div>
    );
}

/**
 * Maintenance page section: open faults (resolve each) and a form to report a new one.
 * `faults` are the open faults; `calibrations` the declared calibrations (status dicts).
 */
export default function FaultsPanel({ faults, calibrations, onChanged }) {
    const [form, setForm] = React.useState(EMPTY);
    const [msg, setMsg] = React.useState('');
    const [busy, setBusy] = React.useState(false);
    const report = (e) => {
        e.preventDefault();
        if (!form.asset.trim() || !form.description.trim()) { setMsg('Name the instrument and describe the fault.'); return; }
        if (form.scope === 'calibration' && !form.calibration) { setMsg('Pick the calibration or self-test whose tests are blocked.'); return; }
        setBusy(true);
        axios.post('/api/maintenance/faults', form)
            .then(() => { setForm(EMPTY); setMsg('Fault reported.'); onChanged(); })
            .catch((err) => setMsg(err?.response?.data?.error || 'Could not report the fault.'))
            .finally(() => setBusy(false));
    };
    return (
        <section className="card space-y-3" style={{ padding: 16 }}>
            <h2 className="text-sm font-semibold" style={{ color: 'var(--text-secondary)', textTransform: 'uppercase', letterSpacing: '0.08em' }}>
                Faults {faults.length ? `(${faults.length} open)` : ''}
            </h2>
            {faults.length === 0 && (
                <p className="text-sm" style={{ color: 'var(--text-muted)' }}>No open faults. The station is in service.</p>
            )}
            {faults.map((f) => <OpenFault key={f.id} fault={f} onChanged={onChanged} />)}

            <form onSubmit={report} style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 220px), 1fr))', gap: 10, alignItems: 'end' }}>
                <label className="text-xs" style={{ color: 'var(--text-muted)' }}>Faulty instrument / asset
                    <input id="fault-asset" style={INPUT} value={form.asset} maxLength={200} placeholder="e.g. DMM SN-1234"
                        onChange={(e) => setForm({ ...form, asset: e.target.value })} />
                </label>
                <label className="text-xs" style={{ color: 'var(--text-muted)', gridColumn: 'span 2' }}>What is wrong
                    <input id="fault-description" style={INPUT} value={form.description} maxLength={2000} placeholder="e.g. No readings on the DC voltage range"
                        onChange={(e) => setForm({ ...form, description: e.target.value })} />
                </label>
                <label className="text-xs" style={{ color: 'var(--text-muted)' }}>Blocks
                    <select id="fault-scope" style={INPUT} value={form.scope} onChange={(e) => setForm({ ...form, scope: e.target.value })}>
                        <option value="station">The whole station (out of service)</option>
                        <option value="calibration" disabled={!calibrations.length}>Only tests that require a calibration</option>
                    </select>
                </label>
                <label className="text-xs" style={{ color: 'var(--text-muted)' }}>
                    {form.scope === 'calibration' ? 'Calibration / self-test' : 'Must pass again after repair (optional)'}
                    <select id="fault-calibration" style={INPUT} value={form.calibration} onChange={(e) => setForm({ ...form, calibration: e.target.value })}>
                        <option value="">{form.scope === 'calibration' ? 'Select…' : 'None'}</option>
                        {calibrations.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                    </select>
                </label>
                <button type="submit" disabled={busy} style={BTN('linear-gradient(135deg,#ef4444,#b91c1c)')}>Report fault</button>
            </form>
            <p className="text-xs" style={{ color: 'var(--text-muted)' }}>
                {msg || 'Faults and their resolutions are recorded in the maintenance log with your name and time.'}
            </p>
        </section>
    );
}

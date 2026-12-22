'use client';
import { useEffect, useState } from 'react';
import { RUN_KINDS, RUN_KIND_LABELS } from '../../runKinds';
import { Icon, typeMeta } from './icons';
import {
    DEFAULT_DOWNTIME_REASONS, DEFAULT_MAINTENANCE_CATEGORIES, FILE_KEY, ID, inheritedAttrs, renameSuite, resultType, suiteUsage, testModule,
} from './treeModel';

// ── field widgets ───────────────────────────────────────────────────────────

const parseText = (s) => ({ ok: true, value: s });
export const parseNumber = (s) => {
    const t = String(s).trim();
    if (t === '') return { ok: true, value: undefined };
    const n = Number(t);
    return Number.isFinite(n) ? { ok: true, value: n } : { ok: false };
};
const parseInteger = (min) => (s) => {
    const r = parseNumber(s);
    if (!r.ok || r.value === undefined) return r;
    return Number.isInteger(r.value) && r.value >= min ? r : { ok: false };
};
// A number, or a JSON value such as {"x": [...], "y": [...]} for per-point 2D limits
const parseNumberOrJson = (s) => {
    const r = parseNumber(s);
    if (r.ok) return r;
    try { return { ok: true, value: JSON.parse(s) }; } catch { return { ok: false }; }
};
const parseJson = (s) => {
    if (String(s).trim() === '') return { ok: true, value: undefined };
    try { return { ok: true, value: JSON.parse(s) }; } catch { return { ok: false }; }
};
const fmt = (v) => (v === undefined || v === null ? '' : typeof v === 'object' ? JSON.stringify(v) : String(v));

/** Text input that keeps a local draft and commits on blur / Enter (Escape reverts). */
export function TextInput({ value, onCommit, parse = parseText, format = fmt, placeholder, mono, multiline, rows = 3, label, invalidHint }) {
    const shown = format(value);
    const [text, setText] = useState(shown);
    const [invalid, setInvalid] = useState(false);
    useEffect(() => { setText(shown); setInvalid(false); }, [shown]);

    const commit = () => {
        const r = parse(text);
        if (!r.ok) { setInvalid(true); return; }
        setInvalid(false);
        if (JSON.stringify(r.value) !== JSON.stringify(value)) onCommit(r.value);
    };
    const props = {
        className: `dte-input${mono ? ' dte-mono' : ''}${invalid ? ' dte-invalid' : ''}`,
        value: text,
        placeholder,
        'aria-label': label,
        'aria-invalid': invalid || undefined,
        title: invalid ? invalidHint : undefined,
        onChange: (e) => setText(e.target.value),
        onBlur: commit,
        onKeyDown: (e) => {
            if (e.key === 'Enter' && (!multiline || e.ctrlKey)) { e.preventDefault(); commit(); }
            if (e.key === 'Escape') { setText(shown); setInvalid(false); }
        },
    };
    return multiline ? <textarea rows={rows} {...props} style={{ resize: 'vertical' }} /> : <input {...props} />;
}

export const NumberInput = ({ min, integer, ...p }) => (
    <TextInput parse={integer ? parseInteger(min ?? 0) : parseNumber} invalidHint={integer ? 'Enter a whole number' : 'Enter a number'} {...p} />
);

function Select({ value, options, onChange, label }) {
    return (
        <select className="dte-input" value={value ?? ''} aria-label={label} onChange={(e) => onChange(e.target.value)}>
            {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
        </select>
    );
}

const Check = ({ checked, onChange, children }) => (
    <label style={{ display: 'flex', alignItems: 'center', gap: 6, cursor: 'pointer', color: 'var(--text-secondary)', fontSize: '0.82rem' }}>
        <input type="checkbox" checked={!!checked} onChange={(e) => onChange(e.target.checked)} /> {children}
    </label>
);

function Field({ label, hint, full, children }) {
    return (
        <div style={{ gridColumn: full ? '1 / -1' : undefined, minWidth: 0 }}>
            <label style={{ display: 'block', color: 'var(--text-secondary)', fontSize: '0.72rem', marginBottom: 4 }}>{label}</label>
            {children}
            {hint && <div style={{ color: 'var(--text-muted)', fontSize: '0.68rem', marginTop: 3 }}>{hint}</div>}
        </div>
    );
}

const Grid = ({ cols = 2, children }) => (
    <div style={{ display: 'grid', gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))`, gap: '0.65rem 0.9rem' }}>{children}</div>
);

function Card({ title, extra, children }) {
    return (
        <section style={{ background: 'var(--bg-card)', border: '1px solid var(--border)', borderRadius: 8, padding: '1rem', marginBottom: '1rem' }}>
            {title && (
                <h3 style={{ margin: '0 0 0.75rem', fontSize: '0.7rem', textTransform: 'uppercase', letterSpacing: '0.07em', color: 'var(--text-muted)', fontWeight: 700 }}>
                    {title}{extra && <span style={{ textTransform: 'none', letterSpacing: 0, fontWeight: 400 }}> — {extra}</span>}
                </h3>
            )}
            {children}
        </section>
    );
}

const Note = ({ tone = 'info', children }) => {
    const c = tone === 'error' ? '239,68,68' : tone === 'warning' ? '245,158,11' : '99,102,241';
    return (
        <div style={{
            background: `rgba(${c},0.08)`, border: `1px solid rgba(${c},0.4)`, borderRadius: 6,
            padding: '0.55rem 0.75rem', color: 'var(--text-secondary)', fontSize: '0.78rem', marginBottom: '1rem',
        }}>{children}</div>
    );
};

/** Set `key` on `obj`, removing it when the value equals the framework default. */
function setOpt(obj, key, value, dflt) {
    if (value === undefined || value === '' || value === null || value === dflt) delete obj[key];
    else obj[key] = value;
}

// ── attributes ──────────────────────────────────────────────────────────────

function AttrTable({ attr, inherited = {}, onChange }) {
    const entries = Object.entries(attr || {});
    const put = (list) => onChange(list.length ? Object.fromEntries(list) : undefined);
    const inh = Object.entries(inherited).filter(([k]) => !(k in (attr || {})));
    const parseValue = (s) => {
        try { return { ok: true, value: JSON.parse(s) }; } catch { return { ok: true, value: s }; }
    };
    return (
        <div>
            <table style={{ width: '100%', borderCollapse: 'collapse' }}>
                <thead>
                    <tr style={{ fontSize: '0.68rem', color: 'var(--text-muted)', textAlign: 'left' }}>
                        <th style={{ width: '38%', padding: '0 4px 4px', fontWeight: 600 }}>Key</th>
                        <th style={{ padding: '0 4px 4px', fontWeight: 600 }}>Value (JSON)</th>
                        <th style={{ width: 28 }} />
                    </tr>
                </thead>
                <tbody>
                    {entries.map(([k, v], i) => (
                        <tr key={`${i}-${k}`}>
                            <td style={{ padding: 2 }}>
                                <TextInput mono value={k} label={`Attribute ${i + 1} key`}
                                    parse={(s) => (s.trim() && !entries.some(([o], j) => j !== i && o === s.trim()) ? { ok: true, value: s.trim() } : { ok: false })}
                                    invalidHint="Keys must be unique and not empty"
                                    onCommit={(nk) => put(entries.map((e, j) => (j === i ? [nk, e[1]] : e)))} />
                            </td>
                            <td style={{ padding: 2 }}>
                                <TextInput mono value={v} label={`Attribute ${k} value`} format={(x) => JSON.stringify(x)} parse={parseValue}
                                    onCommit={(nv) => put(entries.map((e, j) => (j === i ? [e[0], nv] : e)))} />
                            </td>
                            <td>
                                <button type="button" className="dte-link" aria-label={`Remove attribute ${k}`} style={{ color: 'var(--text-muted)', fontSize: '1rem' }}
                                    onClick={() => put(entries.filter((_, j) => j !== i))}>×</button>
                            </td>
                        </tr>
                    ))}
                    {inh.map(([k, { v, from }]) => (
                        <tr key={`inh-${k}`} style={{ color: 'var(--text-muted)', fontStyle: 'italic', fontSize: '0.78rem' }}>
                            <td style={{ padding: '4px 8px' }}>{k}</td>
                            <td style={{ padding: '4px 8px' }}>{JSON.stringify(v)} <span style={{ fontSize: '0.66rem' }}>(from {from})</span></td>
                            <td>
                                <button type="button" className="dte-link" title="Override here" aria-label={`Override ${k}`}
                                    onClick={() => put([...entries, [k, v]])}>⤓</button>
                            </td>
                        </tr>
                    ))}
                </tbody>
            </table>
            <button type="button" className="dte-link" style={{ marginTop: 6 }} onClick={() => {
                let k = 'key';
                let n = 1;
                while (entries.some(([o]) => o === k)) k = `key${++n}`;
                put([...entries, [k, '']]);
            }}>+ Add attribute</button>
        </div>
    );
}

// ── module / class pickers ──────────────────────────────────────────────────

function moduleOptions(catalog, current, { allowNone, noneLabel = '— none —' } = {}) {
    const mods = Object.keys(catalog || {});
    const opts = mods.map((m) => ({ value: m, label: m }));
    if (current && !mods.includes(current)) opts.unshift({ value: current, label: `${current} (not discovered)` });
    if (allowNone) opts.unshift({ value: '', label: noneLabel });
    return opts;
}

function classOptions(catalog, module, current, { allowNone, types } = {}) {
    const classes = Object.entries(catalog?.[module] || {}).filter(([, t]) => !types || types.includes(t));
    const opts = classes.map(([c, t]) => ({ value: c, label: `${c}  ·  ${typeMeta(t).label}` }));
    if (current && !classes.some(([c]) => c === current)) opts.unshift({ value: current, label: `${current} (not found)` });
    if (allowNone) opts.unshift({ value: '', label: '— none —' });
    if (!opts.length) opts.push({ value: '', label: '— no classes —' });
    return opts;
}

function TypePill({ type }) {
    const m = typeMeta(type || 'unknown');
    return (
        <span style={{
            display: 'inline-flex', alignItems: 'center', gap: 5, fontSize: '0.72rem', fontWeight: 700,
            padding: '3px 9px', borderRadius: 999, color: m.color, background: `${m.color}22`,
        }}><Icon name={type || 'unknown'} size={13} />{type ? m.label : 'Unknown class'}</span>
    );
}

// ── limits ──────────────────────────────────────────────────────────────────

const defaultTolerance = (type) => (
    type === 'numeric' || type === 'numeric2d' ? { min: 0, max: 0 }
        : type === 'string' ? { expected: '' }
            : type === 'bool' ? { expected: true }
                : undefined
);

function RangeBar({ lo, hi, unit }) {
    if (typeof lo !== 'number' || typeof hi !== 'number' || lo > hi) return null;
    const span = hi - lo || Math.abs(hi) || 1;
    const a = lo - span * 0.4;
    const b = hi + span * 0.4;
    const pct = (x) => ((x - a) / (b - a)) * 100;
    return (
        <div aria-hidden="true" style={{ position: 'relative', height: 26, marginTop: '0.6rem', background: 'var(--bg-base)', borderRadius: 5, border: '1px solid var(--border)', overflow: 'hidden' }}>
            <div style={{ position: 'absolute', top: 0, bottom: 0, left: `${pct(lo)}%`, width: `${pct(hi) - pct(lo)}%`, background: 'rgba(16,185,129,0.22)', borderLeft: '2px solid var(--pass)', borderRight: '2px solid var(--pass)' }} />
            <span style={{ position: 'absolute', top: 5, left: `calc(${pct(lo)}% + 4px)`, fontSize: '0.66rem', fontFamily: 'monospace', color: 'var(--text-secondary)' }}>{lo}</span>
            <span style={{ position: 'absolute', top: 5, right: `calc(${100 - pct(hi)}% + 4px)`, fontSize: '0.66rem', fontFamily: 'monospace', color: 'var(--text-secondary)' }}>{hi} {unit}</span>
        </div>
    );
}

function LimitsEditor({ tc, type, edit, suite }) {
    const tol = tc.tolerance || {};
    const setTol = (key, v) => edit((o) => {
        const t = { ...(o.tolerance || {}) };
        setOpt(t, key, v);
        o.tolerance = t;
    });
    const unitField = <Field label="Unit"><TextInput value={tc.unit} label="Unit" onCommit={(v) => edit((o) => setOpt(o, 'unit', v))} /></Field>;

    if (type === 'numeric') {
        return (
            <>
                <Grid cols={4}>
                    <Field label="Min"><NumberInput value={tol.min} label="Min" onCommit={(v) => setTol('min', v)} /></Field>
                    <Field label="Max"><NumberInput value={tol.max} label="Max" onCommit={(v) => setTol('max', v)} /></Field>
                    {unitField}
                    <DecimalsField obj={tc} edit={edit} inherited={suite?.decimals} />
                </Grid>
                <RangeBar lo={tol.min} hi={tol.max} unit={tc.unit} />
            </>
        );
    }
    if (type === 'numeric2d') {
        return (
            <>
                <Grid cols={2}>
                    <Field label="Min" hint='A number, or {"x": [...], "y": [...]} for per-point limits'>
                        <TextInput mono value={tol.min} label="Min" parse={parseNumberOrJson} invalidHint="Number or JSON" onCommit={(v) => setTol('min', v)} />
                    </Field>
                    <Field label="Max"><TextInput mono value={tol.max} label="Max" parse={parseNumberOrJson} invalidHint="Number or JSON" onCommit={(v) => setTol('max', v)} /></Field>
                    {unitField}
                    <Field label="X unit"><TextInput value={tc.x_unit} label="X unit" onCommit={(v) => edit((o) => setOpt(o, 'x_unit', v))} /></Field>
                    <DecimalsField obj={tc} edit={edit} label="Y decimals" inherited={suite?.decimals} />
                    <DecimalsField obj={tc} edit={edit} k="x_decimals" label="X decimals" inherited={suite?.x_decimals} hint="Digits after the point on the X axis" />
                </Grid>
                <RangeBar lo={tol.min} hi={tol.max} unit={tc.unit} />
            </>
        );
    }
    if (type === 'string') {
        return (
            <Grid>
                <Field label="Expected value" hint="Exact match"><TextInput mono value={tol.expected} label="Expected value" onCommit={(v) => setTol('expected', v ?? '')} /></Field>
                {unitField}
            </Grid>
        );
    }
    if (type === 'bool') {
        return (
            <Grid>
                <Field label="Expected">
                    <Select label="Expected" value={String(tol.expected ?? true)} options={[{ value: 'true', label: 'true' }, { value: 'false', label: 'false' }]}
                        onChange={(v) => setTol('expected', v === 'true')} />
                </Field>
            </Grid>
        );
    }
    if (type === 'passfail') {
        return <div style={{ color: 'var(--text-muted)', fontSize: '0.8rem' }}>Pass/Fail tests have no limits — the test class decides the result.</div>;
    }
    return (
        <Field label="Tolerance (JSON)" hint="Result type not known to the editor — edit the raw tolerance object.">
            <TextInput mono multiline value={tc.tolerance} label="Tolerance JSON" format={(v) => (v === undefined ? '' : JSON.stringify(v, null, 2))}
                parse={parseJson} invalidHint="Invalid JSON (Ctrl+Enter to apply)" onCommit={(v) => edit((o) => setOpt(o, 'tolerance', v))} />
        </Field>
    );
}

// ── shared sections ─────────────────────────────────────────────────────────

const Notes = ({ obj, edit }) => (
    <Card title="Notes">
        <TextInput multiline rows={2} value={obj._comment} label="Notes"
            placeholder='Free-text notes, saved as "_comment" in duts.json'
            onCommit={(v) => edit((o) => setOpt(o, '_comment', v))} />
    </Card>
);

const RetryFields = ({ obj, edit, hint, placeholder }) => (
    <>
        <Field label="Retry" hint={hint}>
            <NumberInput integer value={obj.retry} label="Retry" placeholder={placeholder ?? '0'} onCommit={(v) => edit((o) => setOpt(o, 'retry', v, placeholder ? undefined : 0))} />
        </Field>
        <Field label="Retry delay (s)">
            <NumberInput value={obj.retry_delay} label="Retry delay" placeholder={placeholder ?? '0'} onCommit={(v) => edit((o) => setOpt(o, 'retry_delay', v, placeholder ? undefined : 0))} />
        </Field>
    </>
);

/** Display precision (`decimals` / `x_decimals`): digits after the decimal point. Display only. */
const DecimalsField = ({ obj, edit, k = 'decimals', label = 'Decimals', inherited, hint }) => (
    <Field label={label} hint={hint ?? 'Digits after the point when shown; the full value is stored and evaluated'}>
        <NumberInput integer value={obj[k]} label={label}
            placeholder={inherited != null ? `${inherited} (suite)` : 'as measured'}
            onCommit={(v) => edit((o) => setOpt(o, k, v == null ? undefined : Math.min(Number(v), 12)))} />
    </Field>
);

const CAL_KIND_LABEL = { calibration: 'Calibration', self_test: 'Self-test', verification: 'Verification' };

/** Calibrations this item needs: toggle chips of the ids declared in duts.json `calibrations`. */
const RequiresField = ({ obj, edit, what, model }) => {
    const declared = model?.calibrations || [];
    const req = obj.requires || [];
    const unknown = req.filter((r) => !declared.some((c) => c.id === r));
    const toggle = (id) => edit((o) => {
        const cur = o.requires || [];
        const next = cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id];
        setOpt(o, 'requires', next.length ? next : undefined);
    });
    return (
        <Field label="Requires (calibration / self-test)" full
            hint={declared.length ? `Must be valid on the station to run this ${what}` : 'Declare calibrations and self-tests first (Calibrations & self-tests, above the tree)'}>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                {declared.map((c) => {
                    const on = req.includes(c.id);
                    return (
                        <button key={c.id} type="button" onClick={() => toggle(c.id)} aria-pressed={on}
                            style={{ fontSize: '0.75rem', padding: '3px 9px', borderRadius: 12, cursor: 'pointer',
                                border: `1px solid ${on ? 'var(--accent)' : 'var(--border)'}`,
                                background: on ? 'rgba(99,102,241,0.15)' : 'transparent', color: on ? 'var(--text-primary)' : 'var(--text-secondary)' }}>
                            {on ? '✓ ' : ''}{c.name || c.id} <span style={{ color: 'var(--text-muted)' }}>({CAL_KIND_LABEL[c.kind || 'calibration']})</span>
                        </button>
                    );
                })}
                {unknown.map((id) => (
                    <button key={id} type="button" onClick={() => toggle(id)} title="Not declared: click to remove"
                        style={{ fontSize: '0.75rem', padding: '3px 9px', borderRadius: 12, border: '1px solid #ef4444', background: 'rgba(239,68,68,0.1)', color: '#ef4444', cursor: 'pointer' }}>
                        ✕ {id} (undeclared)
                    </button>
                ))}
            </div>
        </Field>
    );
};

/** Users of a calibration id: programs, suites and test cases that list it in `requires`. */
export function calibrationUsers(model, id) {
    const out = [];
    (model.duts || []).forEach((d) => {
        (d.programs || []).forEach((p) => { if ((p.requires || []).includes(id)) out.push(`${d.name} › program ${p.name}`); });
        (d.testsuites || []).forEach((st) => {
            if ((st.requires || []).includes(id)) out.push(`${d.name} › suite ${st.name}`);
            (st.testcases || []).forEach((t) => { if ((t.requires || []).includes(id)) out.push(`${d.name} › ${st.name} › ${t.name}`); });
        });
    });
    return out;
}

/** Editor for the top-level `calibrations` list: calibrations, self-tests and verifications. */
export function CalibrationsEditor({ model, issues, readOnly, onChange }) {
    const cals = model.calibrations || [];
    const set = (fn) => { if (!readOnly) onChange((m) => { m.calibrations = m.calibrations || []; fn(m.calibrations, m); if (!m.calibrations.length) delete m.calibrations; }); };
    const editAt = (i, fn) => set((arr) => fn(arr[i]));
    const add = (kind) => set((arr, m) => {
        const base = kind === 'self_test' ? 'selftest' : kind;
        let n = 1; while (arr.some((c) => c.id === (n === 1 ? base : `${base}${n}`))) n += 1;
        const d = m.duts[0] || { name: '', programs: [] };
        const prog = (d.programs || []).find((p) => (p.kind || 'production') === kind);
        arr.push({ id: n === 1 ? base : `${base}${n}`, name: CAL_KIND_LABEL[kind], kind, dut: d.name,
            program: prog ? prog.name : '', valid_days: kind === 'self_test' ? 1 : 90, ...(kind === 'self_test' ? {} : { lead_days: 7 }) });
    });
    const remove = (i) => set((arr) => { arr.splice(i, 1); });
    const rename = (i, newId) => set((arr, m) => {
        const old = arr[i].id;
        arr[i].id = newId;
        if (!old || !newId || old === newId) return;
        const fix = (o) => { if (o.requires) o.requires = o.requires.map((r) => (r === old ? newId : r)); };
        (m.duts || []).forEach((d) => { (d.programs || []).forEach(fix); (d.testsuites || []).forEach((st) => { fix(st); (st.testcases || []).forEach(fix); }); });
    });
    const setProgramKind = (dutName, progName, kind) => set((arr, m) => {
        const p = (m.duts.find((d) => d.name === dutName)?.programs || []).find((x) => x.name === progName);
        if (p) p.kind = kind;
    });
    const errors = issues.filter((i) => i.sev === 'error');
    return (
        <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.7rem', marginBottom: '1rem' }}>
                <span style={{ width: 34, height: 34, borderRadius: 8, display: 'inline-flex', alignItems: 'center', justifyContent: 'center', color: '#d97706', background: '#d9770622' }}>
                    <Icon name="program" size={20} />
                </span>
                <div>
                    <div style={{ fontSize: '1.1rem', fontWeight: 600, color: 'var(--text-primary)' }}>Calibrations & self-tests</div>
                    <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
                        Station procedures, the program that performs each, and how long a pass stays valid. Programs, suites and tests pick what they need under “Requires”.
                    </div>
                </div>
            </div>
            {issues.length > 0 && (
                <Note tone={errors.length ? 'error' : 'warning'}>
                    {issues.map((i, n) => <div key={n}>{i.sev === 'error' ? '⛔' : '⚠'} {i.msg}</div>)}
                </Note>
            )}
            {cals.length === 0 && (
                <Note>No calibrations or self-tests yet. Add one below; it needs a program of the same kind to perform it.</Note>
            )}
            {cals.map((c, i) => {
                const dut = (model.duts || []).find((d) => d.name === c.dut);
                const programs = dut ? dut.programs || [] : [];
                const prog = programs.find((p) => p.name === c.program);
                const kind = c.kind || 'calibration';
                const mismatch = prog && (prog.kind || 'production') !== kind;
                const users = calibrationUsers(model, c.id);
                return (
                    <Card key={i} title={`${CAL_KIND_LABEL[kind]}: ${c.name || c.id || '(unnamed)'}`}
                        extra={users.length ? `required by ${users.length}` : 'not required by anything yet'}>
                        <Grid>
                            <Field label="Id" hint="Used in Requires and by Calibrations().get(id)">
                                <TextInput value={c.id} label="Id" mono onCommit={(v) => rename(i, String(v ?? '').trim())} />
                            </Field>
                            <Field label="Name"><TextInput value={c.name} label="Name" onCommit={(v) => editAt(i, (o) => setOpt(o, 'name', v))} /></Field>
                            <Field label="Kind">
                                <Select label="Kind" value={kind} options={Object.entries(CAL_KIND_LABEL).map(([value, label]) => ({ value, label }))}
                                    onChange={(v) => editAt(i, (o) => { o.kind = v; })} />
                            </Field>
                            <Field label="Device (DUT)">
                                <Select label="DUT" value={c.dut || ''} options={[{ value: '', label: 'Select…' }, ...(model.duts || []).map((d) => ({ value: d.name, label: d.name }))]}
                                    onChange={(v) => editAt(i, (o) => { o.dut = v; o.program = ''; })} />
                            </Field>
                            <Field label="Performed by program" full hint={mismatch ? undefined : 'Its last passing run on the station sets the validity; its results are what test code reads'}>
                                <Select label="Program" value={c.program || ''}
                                    options={[{ value: '', label: 'Select…' }, ...programs.map((p) => ({ value: p.name, label: `${p.name} (${RUN_KIND_LABELS[p.kind || 'production']})` }))]}
                                    onChange={(v) => editAt(i, (o) => { o.program = v; })} />
                                {mismatch && (
                                    <div style={{ color: '#d97706', fontSize: '0.72rem', marginTop: 4 }}>
                                        This program&apos;s kind is {RUN_KIND_LABELS[prog.kind || 'production']}.{' '}
                                        {!readOnly && <button type="button" className="dte-link" onClick={() => setProgramKind(c.dut, c.program, kind)}>Set it to {CAL_KIND_LABEL[kind]}</button>}
                                    </div>
                                )}
                            </Field>
                            <Field label="Valid for (days)"><NumberInput value={c.valid_days} label="Valid days" placeholder="—" onCommit={(v) => editAt(i, (o) => setOpt(o, 'valid_days', v))} /></Field>
                            <Field label="Valid for (production runs)"><NumberInput integer value={c.valid_runs} label="Valid runs" placeholder="—" onCommit={(v) => editAt(i, (o) => setOpt(o, 'valid_runs', v))} /></Field>
                            <Field label="Due soon (days before)"><NumberInput value={c.lead_days} label="Lead days" placeholder="—" onCommit={(v) => editAt(i, (o) => setOpt(o, 'lead_days', v))} /></Field>
                            <Field label="Due soon (runs left)"><NumberInput integer value={c.lead_runs} label="Lead runs" placeholder="—" onCommit={(v) => editAt(i, (o) => setOpt(o, 'lead_runs', v))} /></Field>
                            <Field label="Description" full><TextInput value={c.description} label="Description" onCommit={(v) => editAt(i, (o) => setOpt(o, 'description', v))} /></Field>
                        </Grid>
                        {users.length > 0 && (
                            <div style={{ marginTop: 10, fontSize: '0.72rem', color: 'var(--text-muted)' }}>Required by: {users.join(' · ')}</div>
                        )}
                        {!readOnly && <button type="button" className="dte-link" style={{ marginTop: 8, color: '#ef4444' }} onClick={() => remove(i)}>Remove</button>}
                    </Card>
                );
            })}
            {!readOnly && (
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                    {Object.entries(CAL_KIND_LABEL).map(([k, label]) => (
                        <button key={k} type="button" className="dte-tb dte-add" onClick={() => add(k)}><Icon name="plus" size={14} /> Add {label.toLowerCase()}</button>
                    ))}
                </div>
            )}
            <ReferenceUnits model={model} readOnly={readOnly} onChange={onChange} />
            <MaintenanceCategories model={model} readOnly={readOnly} onChange={onChange} />
            <DowntimeReasons model={model} readOnly={readOnly} onChange={onChange} />
        </div>
    );
}

/** Test cases of a DUT, as [{suite, test}], for the reference value pickers. */
function dutTests(dut) {
    const out = [];
    (dut?.testsuites || []).forEach((st) => (st.testcases || []).forEach((t) => out.push({ suite: st.name, test: t.name })));
    return out;
}

/** Editor for the top-level `reference_units` list: golden units and their known values. */
function ReferenceUnits({ model, readOnly, onChange }) {
    const units = model.reference_units || [];
    const set = (fn) => { if (!readOnly) onChange((m) => { m.reference_units = m.reference_units || []; fn(m.reference_units, m); if (!m.reference_units.length) delete m.reference_units; }); };
    const editAt = (i, fn) => set((arr) => fn(arr[i]));
    const add = () => set((arr, m) => {
        const d = (m.duts || []).find((x) => (x.programs || []).some((p) => p.kind === 'verification')) || m.duts[0] || { name: '' };
        const first = dutTests(d)[0];
        arr.push({ serial_number: '', dut: d.name, name: '',
            references: [first ? { suite: first.suite, test: first.test, value: 0, max_diff: 0 } : { test: '', value: 0, max_diff: 0 }] });
    });
    const verifiers = (dutName) => ((model.duts || []).find((d) => d.name === dutName)?.programs || []).filter((p) => p.kind === 'verification');
    return (
        <div style={{ marginTop: '1.5rem' }}>
            <Card title="Reference units" extra={units.length ? `${units.length} registered` : 'none registered'}>
                <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: 10 }}>
                    Golden units with known values. A verification program run on one of them also compares each listed result
                    with its reference value and fails it outside the allowed difference. When a DUT has reference units, its
                    verification programs only run on them.
                </div>
                {units.map((u, i) => {
                    const dut = (model.duts || []).find((d) => d.name === u.dut);
                    const tests = dutTests(dut);
                    const progs = verifiers(u.dut);
                    const testOptions = [{ value: '', label: 'Select…' }, ...tests.map((t) => ({ value: `${t.suite}\u0000${t.test}`, label: `${t.suite} › ${t.test}` }))];
                    const refs = u.references || [];
                    const editRef = (j, fn) => editAt(i, (o) => { o.references = o.references || []; fn(o.references[j], o.references); });
                    return (
                        <section key={i} style={{ border: '1px solid var(--border)', borderRadius: 6, padding: '0.75rem', marginBottom: '0.75rem' }}>
                            <Grid cols={3}>
                                <Field label="Serial number"><TextInput value={u.serial_number} label="Reference serial number" mono onCommit={(v) => editAt(i, (o) => { o.serial_number = String(v ?? '').trim(); })} /></Field>
                                <Field label="Name"><TextInput value={u.name} label="Reference unit name" placeholder="e.g. Golden unit #1" onCommit={(v) => editAt(i, (o) => setOpt(o, 'name', v))} /></Field>
                                <Field label="Device (DUT)" hint={progs.length ? undefined : 'This DUT has no verification program yet'}>
                                    <Select label="Reference unit DUT" value={u.dut || ''} options={[{ value: '', label: 'Select…' }, ...(model.duts || []).map((d) => ({ value: d.name, label: d.name }))]}
                                        onChange={(v) => editAt(i, (o) => { o.dut = v; })} />
                                </Field>
                            </Grid>
                            <div style={{ marginTop: 10 }}>
                                <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0,2.2fr) minmax(0,1fr) minmax(0,1.2fr) minmax(0,1fr) auto', gap: '0.4rem 0.6rem', alignItems: 'center', fontSize: '0.7rem', color: 'var(--text-muted)' }}>
                                    <span>Test</span><span>Reference value</span><span>Allowed difference</span><span>Of</span><span />
                                    {refs.map((r, j) => {
                                        const pct = r.max_diff_pct !== undefined;
                                        const key = r.suite ? `${r.suite}\u0000${r.test}` : (tests.find((t) => t.test === r.test) ? `${tests.find((t) => t.test === r.test).suite}\u0000${r.test}` : '');
                                        return [
                                            <Select key={`t${j}`} label={`Reference ${j + 1} test`} value={key} options={testOptions}
                                                onChange={(v) => editRef(j, (o) => { const [suite, test] = v.split('\u0000'); o.suite = suite || undefined; o.test = test || ''; if (!o.suite) delete o.suite; })} />,
                                            <NumberInput key={`v${j}`} value={r.value} label={`Reference ${j + 1} value`} onCommit={(v) => editRef(j, (o) => { o.value = v ?? 0; })} />,
                                            <NumberInput key={`d${j}`} value={pct ? r.max_diff_pct : r.max_diff} label={`Reference ${j + 1} allowed difference`}
                                                onCommit={(v) => editRef(j, (o) => { if (pct) o.max_diff_pct = v ?? 0; else o.max_diff = v ?? 0; })} />,
                                            <Select key={`u${j}`} label={`Reference ${j + 1} difference unit`} value={pct ? 'pct' : 'abs'}
                                                options={[{ value: 'abs', label: 'test unit' }, { value: 'pct', label: '% of reference' }]}
                                                onChange={(v) => editRef(j, (o) => {
                                                    const n = o.max_diff_pct ?? o.max_diff ?? 0;
                                                    delete o.max_diff; delete o.max_diff_pct;
                                                    if (v === 'pct') o.max_diff_pct = n; else o.max_diff = n;
                                                })} />,
                                            readOnly ? <span key={`x${j}`} /> : (
                                                <button key={`x${j}`} type="button" className="dte-link" style={{ color: '#ef4444' }} aria-label={`Remove reference ${j + 1}`}
                                                    onClick={() => editRef(j, (_o, arr) => { arr.splice(j, 1); })}>Remove</button>
                                            ),
                                        ];
                                    })}
                                </div>
                                {!readOnly && (
                                    <div style={{ display: 'flex', gap: 12, marginTop: 8, flexWrap: 'wrap' }}>
                                        <button type="button" className="dte-link" onClick={() => editAt(i, (o) => { o.references = [...(o.references || []), { test: '', value: 0, max_diff: 0 }]; })}>+ Add reference value</button>
                                        <button type="button" className="dte-link" style={{ color: '#ef4444' }} onClick={() => set((arr) => { arr.splice(i, 1); })}>Remove unit</button>
                                    </div>
                                )}
                            </div>
                        </section>
                    );
                })}
                {!readOnly && (
                    <button type="button" className="dte-tb dte-add" onClick={add}><Icon name="plus" size={14} /> Add reference unit</button>
                )}
            </Card>
        </div>
    );
}

/**
 * Editor for a top-level list of names in duts.json (`maintenance_categories`, `downtime_reasons`).
 * `optIn`: without the key the feature is off (downtime reasons); otherwise the built-in defaults apply.
 */
function NameList({ model, readOnly, onChange, field, defaults, title, intro, noun, optIn }) {
    const [draft, setDraft] = useState('');
    const custom = Array.isArray(model[field]);
    const items = custom ? model[field] : defaults;
    const set = (fn) => { if (!readOnly) onChange((m) => { fn(m); }); };
    const edit = (fn) => set((m) => { fn(m[field]); });
    const addDraft = () => {
        const name = draft.trim();
        if (!name) return;
        edit((arr) => { arr.push(name); });
        setDraft('');
    };
    return (
        <div style={{ marginTop: '1.5rem' }}>
            <Card title={title} extra={custom ? `${items.length} defined here` : optIn ? 'off' : 'built-in defaults'}>
                <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: 10 }}>{intro}</div>
                {!custom && (
                    <>
                        {optIn
                            ? <Note>Off: the station does not ask. Turn it on to use these {noun}s: {defaults.join(' · ')}</Note>
                            : <Note>Using the built-in {noun}s: {items.join(' · ')}</Note>}
                        {!readOnly && (
                            <button type="button" className="dte-tb dte-add" onClick={() => set((m) => { m[field] = [...defaults]; })}>
                                <Icon name="plus" size={14} /> {optIn ? 'Turn on' : 'Customize the list'}
                            </button>
                        )}
                    </>
                )}
                {custom && (
                    <>
                        {items.map((c, i) => (
                            <div key={i} style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 6 }}>
                                <div style={{ flex: 1 }}>
                                    <TextInput value={c} label={`${noun[0].toUpperCase()}${noun.slice(1)} ${i + 1}`} onCommit={(v) => edit((arr) => { arr[i] = String(v ?? '').trim(); })} />
                                </div>
                                {!readOnly && (
                                    <button type="button" className="dte-link" style={{ color: '#ef4444' }} aria-label={`Remove ${noun} ${c}`}
                                        onClick={() => edit((arr) => { arr.splice(i, 1); })}>Remove</button>
                                )}
                            </div>
                        ))}
                        {!readOnly && (
                            <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginTop: 8, flexWrap: 'wrap' }}>
                                <input className="dte-input" style={{ flex: 1, minWidth: 180 }} value={draft} placeholder={`New ${noun}`}
                                    aria-label={`New ${noun}`} onChange={(e) => setDraft(e.target.value)}
                                    onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); addDraft(); } }} />
                                <button type="button" className="dte-tb dte-add" onClick={addDraft}><Icon name="plus" size={14} /> Add {noun}</button>
                                <button type="button" className="dte-link" onClick={() => set((m) => { delete m[field]; })}>
                                    {optIn ? 'Turn off' : 'Use built-in defaults'}
                                </button>
                            </div>
                        )}
                    </>
                )}
            </Card>
        </div>
    );
}

const MaintenanceCategories = (p) => (
    <NameList {...p} field="maintenance_categories" defaults={DEFAULT_MAINTENANCE_CATEGORIES} title="Maintenance log categories"
        noun="category" intro="Operators pick one when adding a manual entry to the maintenance log. Kept in duts.json so every station offers the same list." />
);

const DowntimeReasons = (p) => (
    <NameList {...p} field="downtime_reasons" defaults={DEFAULT_DOWNTIME_REASONS} title="Downtime reasons" noun="reason" optIn
        intro="When on, the station asks an operator why it was down after it did not shut down normally, or when it leaves setup mode. The answer goes to the maintenance log." />
);

function Header({ node, kindLabel, title, icon, onSelect }) {
    const m = typeMeta(icon);
    const crumbs = [];
    if (node.dut && node.kind !== 'dut') crumbs.push(node.dut);
    if (node.parent && node.parent !== node.dut) crumbs.push(node.parent);
    return (
        <>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.7rem', marginBottom: '0.25rem' }}>
                <span style={{ width: 34, height: 34, borderRadius: 8, display: 'inline-flex', alignItems: 'center', justifyContent: 'center', color: m.color, background: `${m.color}22` }}>
                    <Icon name={icon} size={20} />
                </span>
                <div style={{ minWidth: 0 }}>
                    <div style={{ fontSize: '0.66rem', color: m.color, textTransform: 'uppercase', fontWeight: 700, letterSpacing: '0.07em' }}>{kindLabel}</div>
                    <h2 style={{ margin: 0, fontSize: '1.05rem', color: 'var(--text-primary)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{title || '(unnamed)'}</h2>
                </div>
            </div>
            <nav aria-label="Breadcrumb" style={{ color: 'var(--text-muted)', fontSize: '0.72rem', marginBottom: '1rem' }}>
                {crumbs.map((c) => (
                    <span key={c[ID]}><button type="button" className="dte-link" style={{ fontSize: '0.72rem' }} onClick={() => onSelect(c[ID])}>{c.name}</button> › </span>
                ))}
                {title}
            </nav>
        </>
    );
}

// ── per-type editors ────────────────────────────────────────────────────────

function DutEditor({ node, catalog, edit, onSelect }) {
    const d = node.obj;
    return (
        <>
            <Header node={node} kindLabel="DUT" title={d.name} icon="dut" onSelect={onSelect} />
            <Card title="General">
                <Grid>
                    <Field label="Name"><TextInput value={d.name} label="Name" onCommit={(v) => edit((o) => { o.name = v; })} /></Field>
                    <Field label="Product ID"><TextInput value={d.product_id} label="Product ID" onCommit={(v) => edit((o) => setOpt(o, 'product_id', v))} /></Field>
                    <Field label="Description" full><TextInput value={d.description} label="Description" onCommit={(v) => edit((o) => setOpt(o, 'description', v))} /></Field>
                    <Field label="Image" full hint="Path relative to the duts.json folder">
                        <TextInput mono value={d.image} label="Image" onCommit={(v) => edit((o) => setOpt(o, 'image', v))} />
                    </Field>
                </Grid>
            </Card>
            <Card title="DUT setup / cleanup">
                <Grid cols={3}>
                    <Field label="Module"><Select label="Module" value={d.module} options={moduleOptions(catalog, d.module, { allowNone: true })} onChange={(v) => edit((o) => setOpt(o, 'module', v))} /></Field>
                    <Field label="Setup class" hint="Runs before every program">
                        <Select label="Setup class" value={d.setup} options={classOptions(catalog, d.module, d.setup, { allowNone: true })} onChange={(v) => edit((o) => setOpt(o, 'setup', v))} />
                    </Field>
                    <Field label="Cleanup class" hint="Always runs, even after an abort">
                        <Select label="Cleanup class" value={d.cleanup} options={classOptions(catalog, d.module, d.cleanup, { allowNone: true })} onChange={(v) => edit((o) => setOpt(o, 'cleanup', v))} />
                    </Field>
                </Grid>
            </Card>
            <Card title="Attributes" extra="inherited by every suite and test case of this DUT">
                <AttrTable attr={d.attr} onChange={(v) => edit((o) => setOpt(o, 'attr', v))} />
            </Card>
            <Notes obj={d} edit={edit} />
        </>
    );
}

function SuiteEditor({ node, model, catalog, edit, onSelect }) {
    const s = node.obj;
    const used = suiteUsage(node.dut, s.name);
    return (
        <>
            <Header node={node} kindLabel="Test suite" title={s.name} icon="suite" onSelect={onSelect} />
            {s[FILE_KEY] && <Note>Stored in its own file <code>{s[FILE_KEY]}</code> — changes are saved back to that file.</Note>}
            <Card title="General">
                <Grid>
                    <Field label="Name" full hint={used.length ? `Renaming updates ${used.length} program reference(s) automatically.` : undefined}>
                        <TextInput value={s.name} label="Name" onCommit={(v) => edit((o, m, ix) => renameSuite(ix, o[ID], v ?? ''))} />
                    </Field>
                    <RetryFields obj={s} edit={edit} hint="Extra attempts of the whole suite after FAIL/ERROR" />
                    <DecimalsField obj={s} edit={edit} label="Decimals (default)" hint="Default display precision of the suite's numeric tests (Y for 2D)" />
                    <DecimalsField obj={s} edit={edit} k="x_decimals" label="X decimals (default)" hint="Default X-axis precision of the suite's 2D tests" />
                    <RequiresField obj={s} edit={edit} model={model} what="suite (when any of its tests is selected)" />
                </Grid>
            </Card>
            <Card title="Setup / cleanup">
                <Grid cols={3}>
                    <Field label="Module" hint="Also the default module of the test cases">
                        <Select label="Module" value={s.module} options={moduleOptions(catalog, s.module, { allowNone: !s.module })} onChange={(v) => edit((o) => { o.module = v; })} />
                    </Field>
                    <Field label="Setup class"><Select label="Setup class" value={s.setup} options={classOptions(catalog, s.module, s.setup, { allowNone: true })} onChange={(v) => edit((o) => setOpt(o, 'setup', v))} /></Field>
                    <Field label="Cleanup class"><Select label="Cleanup class" value={s.cleanup} options={classOptions(catalog, s.module, s.cleanup, { allowNone: true })} onChange={(v) => edit((o) => setOpt(o, 'cleanup', v))} /></Field>
                </Grid>
            </Card>
            <Card title="Attributes" extra="italic rows are inherited">
                <AttrTable attr={s.attr} inherited={inheritedAttrs(model, node.key)} onChange={(v) => edit((o) => setOpt(o, 'attr', v))} />
            </Card>
            <Card title="Used in programs">
                {used.length ? (
                    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                        {used.map((p) => (
                            <button key={p[ID]} type="button" onClick={() => onSelect(p[ID])} style={{
                                background: 'rgba(16,185,129,0.12)', color: 'var(--pass)', border: 'none', borderRadius: 4, padding: '2px 8px', fontSize: '0.75rem', cursor: 'pointer',
                            }}>{p.name}</button>
                        ))}
                    </div>
                ) : <span style={{ color: 'var(--text-muted)', fontSize: '0.8rem' }}>Not used — drag this suite onto a program to add it.</span>}
            </Card>
            <Notes obj={s} edit={edit} />
        </>
    );
}

function TestCaseEditor({ node, model, catalog, edit, onSelect }) {
    const t = node.obj;
    const suite = node.parent;
    const mod = testModule(t, suite);
    const type = resultType(catalog, mod, t.test);
    const sameKind = (a, b) => a === b || (['numeric', 'numeric2d'].includes(a) && ['numeric', 'numeric2d'].includes(b));
    const setClass = (mod, cls) => edit((o) => {
        const before = resultType(catalog, testModule(o, suite), o.test);
        setOpt(o, 'module', mod === suite.module ? undefined : mod);
        o.test = cls;
        const after = resultType(catalog, mod, cls);
        if (after && !sameKind(before, after)) setOpt(o, 'tolerance', defaultTolerance(after));
    });
    return (
        <>
            <Header node={node} kindLabel="Test case" title={t.name} icon={type || 'unknown'} onSelect={onSelect} />
            <Card title="General">
                <Grid>
                    <Field label="Name" full><TextInput value={t.name} label="Name" onCommit={(v) => edit((o) => { o.name = v ?? ''; })} /></Field>
                    <Field label="Module">
                        <Select label="Module" value={mod} options={moduleOptions(catalog, mod)}
                            onChange={(v) => setClass(v, catalog?.[v]?.[t.test] ? t.test : Object.keys(catalog?.[v] || {})[0] || '')} />
                    </Field>
                    <Field label="Class" hint="Classes discovered by the backend">
                        <Select label="Class" value={t.test} options={classOptions(catalog, mod, t.test)} onChange={(v) => setClass(mod, v)} />
                    </Field>
                    <div style={{ gridColumn: '1 / -1', fontSize: '0.78rem', color: 'var(--text-secondary)' }}>
                        Result type: <TypePill type={type} /> <span style={{ color: 'var(--text-muted)', fontSize: '0.7rem' }}>— set by the class; selects the limits editor below</span>
                    </div>
                </Grid>
            </Card>
            <Card title="Limits"><LimitsEditor tc={t} type={type} edit={edit} suite={suite} /></Card>
            <Card title="Behaviour">
                <div style={{ display: 'flex', gap: '1.25rem', flexWrap: 'wrap', marginBottom: '0.75rem' }}>
                    <Check checked={t.abortonfailure} onChange={(v) => edit((o) => setOpt(o, 'abortonfailure', v, false))}>Abort run on failure</Check>
                    <Check checked={t.infoonly} onChange={(v) => edit((o) => setOpt(o, 'infoonly', v, false))}>Info only (never fails)</Check>
                    <Check checked={t.skip} onChange={(v) => edit((o) => setOpt(o, 'skip', v, false))}>Skip by default</Check>
                </div>
                <Grid><RetryFields obj={t} edit={edit} /><RequiresField obj={t} edit={edit} model={model} what="test" /></Grid>
            </Card>
            <Card title="Attributes" extra="italic rows are inherited; ⤓ overrides one here">
                <AttrTable attr={t.attr} inherited={inheritedAttrs(model, node.key)} onChange={(v) => edit((o) => setOpt(o, 'attr', v))} />
            </Card>
            <Notes obj={t} edit={edit} />
        </>
    );
}

function ProgramEditor({ node, model, catalog, edit, onSelect }) {
    const p = node.obj;
    const sn = p.sn_generator;
    const stringTypes = ['string'];
    const firstSn = () => {
        for (const [mod, classes] of Object.entries(catalog || {})) {
            const c = Object.entries(classes).find(([, t]) => t === 'string');
            if (c) return { module: mod, test: c[0] };
        }
        return { module: '', test: '' };
    };
    return (
        <>
            <Header node={node} kindLabel="Program" title={p.name} icon="program" onSelect={onSelect} />
            <Card title="General">
                <Grid>
                    <Field label="Name"><TextInput value={p.name} label="Name" onCommit={(v) => edit((o) => { o.name = v ?? ''; })} /></Field>
                    <Field label="Default serial number">
                        <TextInput value={p.default_serial_number} label="Default serial number" placeholder={sn ? '(generated)' : ''}
                            onCommit={(v) => edit((o) => setOpt(o, 'default_serial_number', v))} />
                    </Field>
                    <Field label="Description" full><TextInput value={p.description} label="Description" onCommit={(v) => edit((o) => setOpt(o, 'description', v))} /></Field>
                    <Field label="Kind" hint="Calibration, self-test and verification are station maintenance runs">
                        <Select label="Program kind" value={p.kind || 'production'}
                            options={RUN_KINDS.map((k) => ({ value: k, label: RUN_KIND_LABELS[k] }))}
                            onChange={(v) => edit((o) => setOpt(o, 'kind', v, 'production'))} />
                    </Field>
                    <Field label="Serial number input" hint={sn ? 'Not used: the generator supplies it' : undefined}>
                        <Select label="Serial number input"
                            value={p.require_serial_number === undefined || p.require_serial_number === null ? '' : String(p.require_serial_number)}
                            options={[
                                { value: '', label: (p.kind || 'production') === 'production' ? 'Default (required)' : 'Default (not asked)' },
                                { value: 'true', label: 'Required' },
                                { value: 'false', label: 'Not asked' },
                            ]}
                            onChange={(v) => edit((o) => setOpt(o, 'require_serial_number', v === '' ? undefined : v === 'true'))} />
                    </Field>
                    <RetryFields obj={p} edit={edit} hint="Extra attempts of the whole program" />
                    <RequiresField obj={p} edit={edit} model={model} what="program" />
                    <div style={{ gridColumn: '1 / -1' }}>
                        <Check checked={p.admin_only} onChange={(v) => edit((o) => setOpt(o, 'admin_only', v, false))}>Admin only — operators cannot select this program</Check>
                    </div>
                </Grid>
            </Card>
            <Card title="Serial number generator">
                {sn ? (
                    <>
                        <Grid>
                            <Field label="Module">
                                <Select label="Generator module" value={sn.module} options={moduleOptions(catalog, sn.module)}
                                    onChange={(v) => edit((o) => { o.sn_generator = { ...o.sn_generator, module: v, test: Object.entries(catalog?.[v] || {}).find(([, t]) => t === 'string')?.[0] || '' }; })} />
                            </Field>
                            <Field label="Class" hint="String test cases only">
                                <Select label="Generator class" value={sn.test} options={classOptions(catalog, sn.module, sn.test, { types: stringTypes })}
                                    onChange={(v) => edit((o) => { o.sn_generator = { ...o.sn_generator, test: v }; })} />
                            </Field>
                        </Grid>
                        <button type="button" className="dte-link" style={{ marginTop: 8 }} onClick={() => edit((o) => { delete o.sn_generator; })}>Remove generator</button>
                    </>
                ) : (
                    <span style={{ color: 'var(--text-muted)', fontSize: '0.8rem' }}>
                        The operator enters the serial number. <button type="button" className="dte-link" onClick={() => edit((o) => { o.sn_generator = firstSn(); })}>+ Add generator</button>
                    </span>
                )}
            </Card>
            <Card title="Sequence" extra="drag suites here from the library">
                {p.testsuites.length ? p.testsuites.map((r, i) => (
                    <button key={r[ID]} type="button" className="dte-row" onClick={() => onSelect(r[ID])}
                        style={{ width: '100%', border: 'none', background: 'none', paddingLeft: 4 }}>
                        <span style={{ color: 'var(--text-muted)', width: 20, textAlign: 'right' }}>{i + 1}.</span>
                        <Icon name="ref" size={15} color={typeMeta('ref').color} />
                        <span style={{ color: 'var(--text-primary)' }}>{r.name || r.testsuite}</span>
                        {r.name && <span style={{ color: 'var(--text-muted)', fontSize: '0.7rem' }}>→ {r.testsuite}</span>}
                        {r.reps > 1 && <span style={{ color: 'var(--text-muted)', fontSize: '0.7rem' }}>×{r.reps}</span>}
                    </button>
                )) : <span style={{ color: 'var(--text-muted)', fontSize: '0.8rem' }}>Empty — drag suites onto this program or use Add.</span>}
            </Card>
            <Card title="Program attributes" extra="override suite attributes for every suite in this program">
                <AttrTable attr={p.attr} inherited={inheritedAttrs(model, node.key)} onChange={(v) => edit((o) => setOpt(o, 'attr', v))} />
            </Card>
            <Card title="Run-time attribute schema" extra="JSON Schema of attributes the operator may edit before a run">
                <TextInput mono multiline rows={4} value={p.attr_schema} label="Attribute schema" format={(v) => (v === undefined ? '' : JSON.stringify(v, null, 2))}
                    parse={parseJson} invalidHint="Invalid JSON" placeholder='{"type": "object", "properties": {}}'
                    onCommit={(v) => edit((o) => setOpt(o, 'attr_schema', v))} />
                <div style={{ color: 'var(--text-muted)', fontSize: '0.68rem', marginTop: 3 }}>Applied when the field loses focus (or Ctrl+Enter).</div>
            </Card>
            <Notes obj={p} edit={edit} />
        </>
    );
}

function RefEditor({ node, model, edit, onSelect }) {
    const r = node.obj;
    const target = node.dut.testsuites.find((s) => s.name === r.testsuite);
    const suiteOpts = node.dut.testsuites.map((s) => ({ value: s.name, label: s.name }));
    if (!target) suiteOpts.unshift({ value: r.testsuite ?? '', label: `${r.testsuite} (missing)` });
    return (
        <>
            <Header node={node} kindLabel="Suite reference" title={r.name || r.testsuite} icon="ref" onSelect={onSelect} />
            <Note>
                Runs suite {target ? <button type="button" className="dte-link" onClick={() => onSelect(target[ID])}>{r.testsuite}</button> : <b>{r.testsuite}</b>} inside
                program <b>{node.parent.name}</b>. Settings here only affect this program.
            </Note>
            <Card title="Reference">
                <Grid>
                    <Field label="Test suite"><Select label="Test suite" value={r.testsuite} options={suiteOpts} onChange={(v) => edit((o) => { o.testsuite = v; })} /></Field>
                    <Field label="Display name (optional)"><TextInput value={r.name} label="Display name" placeholder={r.testsuite} onCommit={(v) => edit((o) => setOpt(o, 'name', v))} /></Field>
                    <Field label="Repetitions" hint={r.reps > 1 ? `Shown as "${r.name || r.testsuite} Rep#1 … Rep#${r.reps}"` : undefined}>
                        <NumberInput integer min={1} value={r.reps} label="Repetitions" placeholder="1" onCommit={(v) => edit((o) => setOpt(o, 'reps', v, 1))} />
                    </Field>
                    <div />
                    <RetryFields obj={r} edit={edit} placeholder="inherit from suite" />
                </Grid>
            </Card>
            <Card title="Attribute overrides" extra="highest priority in the merge chain">
                <AttrTable attr={r.attr} inherited={inheritedAttrs(model, node.key)} onChange={(v) => edit((o) => setOpt(o, 'attr', v))} />
            </Card>
            <Notes obj={r} edit={edit} />
        </>
    );
}

function HookEditor({ node, catalog, edit, onSelect }) {
    const owner = node.obj;
    const ownerKind = node.owner.kind === 'dut' ? 'DUT' : 'suite';
    const title = `${node.hook === 'setup' ? 'Setup' : 'Cleanup'} — ${owner.name}`;
    return (
        <>
            <Header node={{ ...node, parent: owner }} kindLabel={node.hook === 'setup' ? 'Setup' : 'Cleanup'} title={title} icon={node.hook} onSelect={onSelect} />
            <Card>
                <Grid>
                    <Field label="Module" hint={`Shared with the ${ownerKind}`}>
                        <Select label="Module" value={owner.module} options={moduleOptions(catalog, owner.module)} onChange={(v) => edit((o) => { o.module = v; })} />
                    </Field>
                    <Field label="Class"><Select label="Class" value={owner[node.hook]} options={classOptions(catalog, owner.module, owner[node.hook])} onChange={(v) => edit((o) => { o[node.hook] = v; })} /></Field>
                </Grid>
                <div style={{ color: 'var(--text-muted)', fontSize: '0.72rem', marginTop: '0.6rem' }}>
                    {node.hook === 'setup' ? 'Runs before the first test' : 'Always runs after the last test, even after an abort'} of this {ownerKind}.
                </div>
            </Card>
        </>
    );
}

function FolderEditor({ node, onSelect }) {
    const d = node.obj;
    const suites = node.folder === 'suites';
    const items = suites ? d.testsuites : d.programs;
    return (
        <>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem', marginBottom: '0.25rem' }}>
                <Icon name="folder" size={22} color={typeMeta('folder').color} />
                <h2 style={{ margin: 0, fontSize: '1.05rem', color: 'var(--text-primary)' }}>{suites ? 'Test Suites' : 'Programs'}</h2>
            </div>
            <nav style={{ fontSize: '0.72rem', marginBottom: '1rem', color: 'var(--text-muted)' }}>
                <button type="button" className="dte-link" style={{ fontSize: '0.72rem' }} onClick={() => onSelect(d[ID])}>{d.name}</button>
            </nav>
            <Note>
                {suites
                    ? <>The <b>suite library</b> of this DUT. Suites are defined once here and referenced by programs — editing a suite affects every program that uses it.</>
                    : <>Programs are ordered lists of <b>suite references</b>. Drag suites from the library onto a program to add them.</>}
            </Note>
            <Card title={suites ? 'Suites' : 'Programs'}>
                {items.map((x) => (
                    <button key={x[ID]} type="button" className="dte-row" onClick={() => onSelect(x[ID])} style={{ width: '100%', border: 'none', background: 'none', paddingLeft: 4 }}>
                        <Icon name={suites ? 'suite' : 'program'} size={15} color={typeMeta(suites ? 'suite' : 'program').color} />
                        <span style={{ color: 'var(--text-primary)' }}>{x.name}</span>
                        <span style={{ marginLeft: 'auto', color: 'var(--text-muted)', fontSize: '0.7rem' }}>
                            {suites ? `${suiteUsage(d, x.name).length} program(s)` : `${x.testsuites.length} suite(s)`}
                        </span>
                    </button>
                ))}
                {!items.length && <span style={{ color: 'var(--text-muted)', fontSize: '0.8rem' }}>None yet — use Add.</span>}
            </Card>
        </>
    );
}

/**
 * Editor for the selected tree node. `onEdit(id, fn)` applies `fn(obj, model, index)` to the
 * object with that id in a copy of the model and records an undo step.
 */
export default function NodeEditor({ model, node, catalog, issues, readOnly, onEdit, onSelect }) {
    if (!node) {
        return (
            <div style={{ color: 'var(--text-muted)', textAlign: 'center', marginTop: '20vh', fontSize: '0.85rem' }}>
                Select an item in the tree to edit it.
                <div style={{ fontSize: '0.75rem', marginTop: 6 }}>Drag items to reorder or move them. Drag a <b>test suite</b> onto a <b>program</b> to add it.</div>
            </div>
        );
    }
    const edit = (fn) => onEdit(node.obj[ID], fn);
    const props = { node, model, catalog, edit, onSelect };
    let body;
    switch (node.kind) {
        case 'dut': body = <DutEditor {...props} />; break;
        case 'suite': body = <SuiteEditor {...props} />; break;
        case 'testcase': body = <TestCaseEditor {...props} />; break;
        case 'program': body = <ProgramEditor {...props} />; break;
        case 'sn': body = <ProgramEditor {...props} node={{ ...node.owner, key: node.owner.obj[ID] }} />; break;
        case 'ref': body = <RefEditor {...props} />; break;
        case 'hook': body = <HookEditor {...props} />; break;
        case 'folder': body = <FolderEditor {...props} />; break;
        default: body = null;
    }
    const errors = issues.filter((i) => i.sev === 'error');
    return (
        <div>
            {issues.length > 0 && (
                <Note tone={errors.length ? 'error' : 'warning'}>
                    {issues.map((i, n) => <div key={n}>{i.sev === 'error' ? '⛔' : '⚠'} {i.msg}</div>)}
                </Note>
            )}
            <fieldset disabled={readOnly} style={{ border: 'none', margin: 0, padding: 0, minWidth: 0 }}>{body}</fieldset>
        </div>
    );
}

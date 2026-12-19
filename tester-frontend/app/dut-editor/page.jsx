'use client';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { socket } from '../socket';
import DutTree from '../components/dut-editor/DutTree';
import NodeEditor, { CalibrationsEditor } from '../components/dut-editor/NodeEditor';
import PopupMenu from '../components/dut-editor/PopupMenu';
import { Icon, LEGEND, typeMeta } from '../components/dut-editor/icons';
import {
    CAL_KEY, ID, addDut, addProgram, addRef, addSuite, addTestCase, allContainerKeys, ancestorsOf, applyDrop,
    buildIndex, changedKeys, describe, dropRule, duplicate, flatten, fromConfig, keyForPath, move,
    mutate, remove, suiteUsage, toConfig, validate,
} from '../components/dut-editor/treeModel';

const HISTORY_LIMIT = 200;
const EMPTY = { duts: [] };

const Btn = ({ variant, ...p }) => {
    const style = {
        padding: '0.42rem 0.9rem', borderRadius: 6, cursor: p.disabled ? 'not-allowed' : 'pointer', fontWeight: 600, fontSize: '0.8rem',
        border: '1px solid var(--border)', background: 'transparent', color: 'var(--text-secondary)', opacity: p.disabled ? 0.45 : 1,
    };
    if (variant === 'primary') Object.assign(style, { background: 'var(--accent)', borderColor: 'var(--accent)', color: '#fff' });
    if (variant === 'danger') Object.assign(style, { color: 'var(--fail)', borderColor: 'rgba(239,68,68,0.5)' });
    return <button type="button" style={style} {...p} />;
};

const ToolBtn = ({ icon, label, ...p }) => (
    <button type="button" className="dte-tb" title={label} aria-label={label} {...p}><Icon name={icon} size={16} /></button>
);

export default function DutEditorPage() {
    const [isAdmin, setIsAdmin] = useState(false);
    const [running, setRunning] = useState(false);
    const [meta, setMeta] = useState(null); // dut_config payload minus config
    const [catalog, setCatalog] = useState(null);
    const [hist, setHist] = useState({ past: [], present: EMPTY, future: [] });
    const [saved, setSaved] = useState(EMPTY);
    const [selKey, setSelKey] = useState(null);
    const [expanded, setExpanded] = useState(() => new Set());
    const [filter, setFilter] = useState('');
    const [menu, setMenu] = useState(null); // {x, y, items}
    const [confirmSave, setConfirmSave] = useState(false);
    const [saving, setSaving] = useState(false);
    const [serverErrors, setServerErrors] = useState([]);
    const [conflict, setConflict] = useState(false);
    const [toast, setToast] = useState(null);
    const fileInput = useRef(null);
    const savingModel = useRef(null);

    const model = hist.present;
    const index = useMemo(() => buildIndex(model), [model]);
    const node = useMemo(() => describe(model, selKey, index), [model, selKey, index]);
    const dirty = useMemo(() => JSON.stringify(toConfig(model)) !== JSON.stringify(toConfig(saved)), [model, saved]);
    const changed = useMemo(() => changedKeys(model, saved), [model, saved]);
    const issues = useMemo(() => (meta ? [...validate(model, catalog), ...serverErrors] : []), [meta, model, catalog, serverErrors]);
    const issueLevels = useMemo(() => {
        const m = new Map();
        issues.forEach((i) => { if (i.key && m.get(i.key) !== 'error') m.set(i.key, i.sev); });
        return m;
    }, [issues]);
    const rows = useMemo(() => flatten(model, expanded, catalog, filter), [model, expanded, catalog, filter]);
    const errorCount = issues.filter((i) => i.sev === 'error').length;
    const warningCount = issues.length - errorCount;
    const readOnly = !meta?.editable || running || saving;

    const showToast = useCallback((msg, tone = 'ok') => {
        setToast({ msg, tone });
        setTimeout(() => setToast((t) => (t?.msg === msg ? null : t)), 3500);
    }, []);

    // ── socket wiring ───────────────────────────────────────────────────────
    useEffect(() => {
        const onTester = (t) => {
            if (!t) return;
            setIsAdmin(t.operator?.role === 'admin');
            if ('running' in t) setRunning(!!t.running);
        };
        const onState = (s) => onTester(s?.tester);
        const onConfig = (payload) => {
            const { config, ...rest } = payload || {};
            setMeta(rest);
            const m = fromConfig(config || EMPTY);
            setHist({ past: [], present: m, future: [] });
            setSaved(m);
            setServerErrors([]);
            setConflict(false);
            const first = m.duts[0];
            setExpanded(new Set(first ? [first[ID], `${first[ID]}:suites`, `${first[ID]}:programs`] : []));
            setSelKey(first ? first[ID] : null);
        };
        const onCatalog = (c) => setCatalog(c || {});
        const onSaveResult = (r) => {
            setSaving(false);
            const sent = savingModel.current;
            if (r?.success) {
                setSaved(sent);
                setMeta((mt) => ({ ...mt, config_hash: r.config_hash, json5: false }));
                setServerErrors([]);
                showToast(`Saved and applied${r.backups?.length ? ` — backup: ${r.backups[r.backups.length - 1].split(/[\\/]/).pop()}` : ''}`);
                return;
            }
            if (r?.conflict) setConflict(true);
            const errs = (r?.errors || []).map((e) => ({ sev: 'error', key: keyForPath(sent, e.path), msg: e.message, server: true }));
            setServerErrors(errs);
            showToast(r?.error || 'Save failed', 'error');
            const first = errs.find((e) => e.key);
            if (first) {
                setSelKey(first.key);
                setExpanded((e) => new Set([...e, ...ancestorsOf(sent, first.key)]));
            }
        };
        socket.on('state', onState);
        socket.on('tester', onTester);
        socket.on('dut_config', onConfig);
        socket.on('test_catalog', onCatalog);
        socket.on('save_dut_config_result', onSaveResult);
        socket.emit('get_state');
        return () => {
            socket.off('state', onState);
            socket.off('tester', onTester);
            socket.off('dut_config', onConfig);
            socket.off('test_catalog', onCatalog);
            socket.off('save_dut_config_result', onSaveResult);
        };
    }, [showToast]);

    // The backend only answers admins, so (re)request once admin access is known (e.g. after login)
    useEffect(() => {
        if (!isAdmin) return;
        socket.emit('get_dut_config');
        socket.emit('get_test_catalog');
    }, [isAdmin]);

    useEffect(() => {
        const onUnload = (e) => { if (dirty) { e.preventDefault(); e.returnValue = ''; } };
        window.addEventListener('beforeunload', onUnload);
        return () => window.removeEventListener('beforeunload', onUnload);
    }, [dirty]);

    // ── editing ─────────────────────────────────────────────────────────────
    const select = useCallback((key, m = model) => {
        setSelKey(key);
        if (key) setExpanded((e) => new Set([...e, ...ancestorsOf(m, key)]));
    }, [model]);

    /** Record a new model (undoable) and optionally select / reveal an item. */
    const commit = useCallback((next, sel) => {
        if (readOnly) return;
        setHist((h) => ({ past: [...h.past, h.present].slice(-HISTORY_LIMIT), present: next, future: [] }));
        setServerErrors([]);
        if (sel !== undefined) {
            setSelKey(sel);
            if (sel) setExpanded((e) => new Set([...e, ...ancestorsOf(next, sel)]));
        }
    }, [readOnly]);
    const apply = useCallback(([next, sel]) => commit(next, sel), [commit]);

    const onEditCalibrations = useCallback((fn) => {
        const [next] = mutate(model, (m) => fn(m));
        commit(next);
    }, [model, commit]);

    const onEdit = useCallback((id, fn) => {
        const [next] = mutate(model, (m, ix) => fn(ix[id].obj, m, ix));
        commit(next);
    }, [model, commit]);

    const undo = useCallback(() => setHist((h) => (h.past.length && !readOnly
        ? { past: h.past.slice(0, -1), present: h.past[h.past.length - 1], future: [h.present, ...h.future] } : h)), [readOnly]);
    const redo = useCallback(() => setHist((h) => (h.future.length && !readOnly
        ? { past: [...h.past, h.present], present: h.future[0], future: h.future.slice(1) } : h)), [readOnly]);

    const movable = node && node.arr;
    const deletable = node && (node.arr || node.kind === 'hook' || node.kind === 'sn');

    const doDelete = useCallback(() => {
        if (!deletable || readOnly) return;
        if (node.kind === 'suite') {
            const used = suiteUsage(node.dut, node.obj.name);
            if (used.length && !window.confirm(`"${node.obj.name}" is used by ${used.map((p) => p.name).join(', ')}.\nDelete the suite and remove it from those programs?`)) return;
        }
        if (node.kind === 'dut' && !window.confirm(`Delete DUT "${node.obj.name}" with all its suites and programs?`)) return;
        apply(remove(model, selKey));
    }, [deletable, readOnly, node, model, selKey, apply]);
    const doDuplicate = useCallback(() => { if (movable) apply(duplicate(model, node.obj[ID])); }, [movable, model, node, apply]);
    const doMove = useCallback((d) => {
        if (movable && node.i + d >= 0 && node.i + d < node.arr.length) apply(move(model, node.obj[ID], d));
    }, [movable, model, node, apply]);

    const addItems = useCallback(() => {
        const dut = node?.dut || model.duts[0];
        const items = [];
        const suite = node && (node.kind === 'suite' ? node.obj : node.kind === 'testcase' ? node.parent
            : node.kind === 'hook' && node.owner.kind === 'suite' ? node.obj : null);
        const program = node && (node.kind === 'program' || node.kind === 'sn' ? node.obj : node.kind === 'ref' ? node.parent : null);
        if (suite) {
            items.push(
                { header: `In suite "${suite.name}"` },
                { icon: 'numeric', label: 'Test case', onClick: () => apply(addTestCase(model, suite[ID], node.kind === 'testcase' ? node.obj[ID] : null, catalog)) },
                { icon: 'setup', label: 'Setup', disabled: !!suite.setup, onClick: () => onEdit(suite[ID], (o) => { o.setup = Object.keys(catalog?.[o.module] || {})[0] || 'Setup'; }) },
                { icon: 'cleanup', label: 'Cleanup', disabled: !!suite.cleanup, onClick: () => onEdit(suite[ID], (o) => { o.cleanup = Object.keys(catalog?.[o.module] || {})[0] || 'Cleanup'; }) },
            );
        }
        if (program) {
            items.push({ header: `In program "${program.name}"` });
            dut.testsuites.forEach((s) => items.push({
                icon: 'ref', label: `Suite → ${s.name}`,
                onClick: () => apply(addRef(model, program[ID], s.name, node.kind === 'ref' ? node.obj[ID] : null)),
            }));
            items.push({
                icon: 'sn', label: 'SN generator', disabled: !!program.sn_generator,
                onClick: () => {
                    const [mod, classes] = Object.entries(catalog || {}).find(([, c]) => Object.values(c).includes('string')) || ['', {}];
                    const test = Object.entries(classes).find(([, t]) => t === 'string')?.[0] || '';
                    const [next] = mutate(model, (m, ix) => { ix[program[ID]].obj.sn_generator = { module: mod, test }; });
                    commit(next, `${program[ID]}:sn`);
                },
            });
        }
        if (dut) {
            items.push(
                { header: `In DUT "${dut.name}"` },
                { icon: 'suite', label: 'Test suite', onClick: () => apply(addSuite(model, dut[ID], catalog)) },
                { icon: 'program', label: 'Program', onClick: () => apply(addProgram(model, dut[ID])) },
            );
            if (!dut.setup) items.push({ icon: 'setup', label: 'DUT setup', onClick: () => onEdit(dut[ID], (o) => { o.setup = 'DutSetup'; }) });
            if (!dut.cleanup) items.push({ icon: 'cleanup', label: 'DUT cleanup', onClick: () => onEdit(dut[ID], (o) => { o.cleanup = 'DutCleanup'; }) });
        }
        items.push({ header: 'Station' }, { icon: 'dut', label: 'DUT', onClick: () => apply(addDut(model)) });
        return items;
    }, [node, model, catalog, apply, commit, onEdit]);

    const actionItems = useCallback(() => [
        { divider: true },
        { icon: 'dup', iconColor: 'var(--text-secondary)', label: 'Duplicate', kbd: 'Ctrl+D', disabled: !movable, onClick: doDuplicate },
        { icon: 'up', iconColor: 'var(--text-secondary)', label: 'Move up', kbd: 'Alt+↑', disabled: !movable || node.i === 0, onClick: () => doMove(-1) },
        { icon: 'down', iconColor: 'var(--text-secondary)', label: 'Move down', kbd: 'Alt+↓', disabled: !movable || node.i === node.arr.length - 1, onClick: () => doMove(1) },
        { icon: 'trash', iconColor: 'var(--fail)', label: 'Delete', kbd: 'Del', disabled: !deletable, onClick: doDelete },
    ], [movable, deletable, node, doDuplicate, doMove, doDelete]);

    // ── keyboard ────────────────────────────────────────────────────────────
    useEffect(() => {
        const onKey = (e) => {
            if (e.target.closest?.('input, textarea, select, [role="dialog"]')) return;
            const k = e.key.toLowerCase();
            if (e.ctrlKey && k === 'z') { e.preventDefault(); undo(); }
            else if (e.ctrlKey && k === 'y') { e.preventDefault(); redo(); }
            else if (e.ctrlKey && k === 'd') { e.preventDefault(); doDuplicate(); }
            else if (e.key === 'Delete') doDelete();
            else if (e.altKey && e.key === 'ArrowUp') { e.preventDefault(); doMove(-1); }
            else if (e.altKey && e.key === 'ArrowDown') { e.preventDefault(); doMove(1); }
            else if ((e.key === 'ArrowUp' || e.key === 'ArrowDown') && rows.length) {
                e.preventDefault();
                const i = rows.findIndex((r) => r.key === selKey);
                const j = Math.max(0, Math.min(rows.length - 1, i + (e.key === 'ArrowDown' ? 1 : -1)));
                setSelKey(rows[j].key);
            } else if (e.key === 'ArrowRight' && selKey) setExpanded((x) => new Set([...x, selKey]));
            else if (e.key === 'ArrowLeft' && selKey) setExpanded((x) => { const n = new Set(x); n.delete(selKey); return n; });
        };
        window.addEventListener('keydown', onKey);
        return () => window.removeEventListener('keydown', onKey);
    }, [undo, redo, doDuplicate, doDelete, doMove, rows, selKey]);

    useEffect(() => {
        // Tree keys only contain letters, digits and ':' so they need no escaping
        if (selKey) document.querySelector(`[data-key="${selKey}"]`)?.scrollIntoView?.({ block: 'nearest' });
    }, [selKey]);

    // ── save / import / export ──────────────────────────────────────────────
    const doSave = () => {
        setConfirmSave(false);
        setSaving(true);
        savingModel.current = model;
        socket.emit('save_dut_config', { config: toConfig(model), config_hash: meta?.config_hash });
    };
    const doDiscard = () => {
        if (!window.confirm('Discard all unsaved changes?')) return;
        setHist({ past: [], present: saved, future: [] });
        setServerErrors([]);
    };
    const doExport = () => {
        const blob = new Blob([`${JSON.stringify(toConfig(model), null, 4)}\n`], { type: 'application/json' });
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = 'duts.json';
        a.click();
        URL.revokeObjectURL(a.href);
    };
    const doImport = async (file) => {
        if (!file) return;
        try {
            const data = JSON.parse(await file.text());
            if (!Array.isArray(data?.duts)) throw new Error('no "duts" list');
            const m = fromConfig(data);
            commit(m, m.duts[0]?.[ID] ?? null);
            showToast(`Imported ${file.name} — review and Save & Apply`);
        } catch (err) {
            showToast(`Import failed: ${err.message}`, 'error');
        }
    };

    const cycleIssues = (sev) => {
        const list = issues.filter((i) => i.sev === sev && i.key);
        if (!list.length) return;
        const at = list.findIndex((i) => i.key === selKey);
        select(list[(at + 1) % list.length].key);
    };

    // ── render ──────────────────────────────────────────────────────────────
    if (!isAdmin) {
        return <div style={{ padding: '2rem', color: 'var(--text-muted)', textAlign: 'center' }}>Admin access required.</div>;
    }

    const nodeIssues = issues.filter((i) => i.key && i.key === selKey);
    const changedLabels = [...changed].map((id) => describe(model, id, index)).filter(Boolean)
        .map((n) => `${n.kind === 'ref' ? 'Suite reference' : typeMeta(n.kind).label}: ${n.obj.name || n.obj.testsuite || '(unnamed)'}`);
    const removedCount = (() => {
        const ids = new Set(Object.keys(index));
        return Object.keys(buildIndex(saved)).filter((id) => !ids.has(id)).length;
    })();

    return (
        <div style={{ display: 'flex', flexDirection: 'column', height: '100vh', minWidth: 0 }}>
            {/* Header */}
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', padding: '0.8rem 1.25rem', borderBottom: '1px solid var(--border)', background: 'var(--bg-card)', flexWrap: 'wrap' }}>
                <h1 style={{ fontSize: '1.05rem', margin: 0, color: 'var(--text-primary)' }}>DUT Editor</h1>
                {meta?.file && <span title={meta.file} style={{ color: 'var(--text-muted)', fontFamily: 'monospace', fontSize: '0.72rem', maxWidth: 320, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{meta.file}</span>}
                <span role="status" style={{
                    fontSize: '0.7rem', fontWeight: 600, padding: '2px 8px', borderRadius: 999,
                    background: dirty ? 'rgba(245,158,11,0.15)' : 'rgba(16,185,129,0.12)', color: dirty ? 'var(--error)' : 'var(--pass)',
                }}>{saving ? 'Saving…' : dirty ? `● Unsaved changes (${changed.size + removedCount})` : 'Saved'}</span>
                <span style={{ flex: 1 }} />
                <input ref={fileInput} type="file" accept=".json,application/json" hidden onChange={(e) => { doImport(e.target.files?.[0]); e.target.value = ''; }} />
                <Btn onClick={() => fileInput.current?.click()} disabled={readOnly} title="Load a duts.json file into the draft">Import…</Btn>
                <Btn onClick={doExport} title="Download the draft as duts.json">Export</Btn>
                <Btn variant="danger" onClick={doDiscard} disabled={!dirty || saving}>Discard changes</Btn>
                <Btn variant="primary" onClick={() => setConfirmSave(true)} disabled={!dirty || errorCount > 0 || readOnly}
                    title={errorCount ? 'Fix the errors before saving' : running ? 'A run is in progress' : ''}>Save &amp; Apply</Btn>
            </div>

            {(meta?.error || running || conflict) && (
                <div role="alert" style={{ padding: '0.5rem 1.25rem', fontSize: '0.8rem', background: 'rgba(245,158,11,0.1)', color: 'var(--text-secondary)', borderBottom: '1px solid var(--border)' }}>
                    {meta?.error && <div>⚠ {meta.error}</div>}
                    {running && <div>⏵ A test run is in progress — the editor is read-only until it finishes.</div>}
                    {conflict && (
                        <div>⚠ duts.json was changed on disk. <button type="button" className="dte-link" onClick={() => socket.emit('get_dut_config')}>Reload from disk</button> (discards your changes) or Export them first.</div>
                    )}
                </div>
            )}

            <div style={{ flex: 1, display: 'flex', minHeight: 0 }}>
                {/* Tree pane */}
                <section aria-label="DUT tree" style={{ width: 400, minWidth: 260, maxWidth: 700, resize: 'horizontal', overflow: 'hidden', display: 'flex', flexDirection: 'column', borderRight: '1px solid var(--border)', background: 'var(--bg-card)' }}>
                    <div role="toolbar" aria-label="Tree actions" style={{ display: 'flex', alignItems: 'center', gap: 2, padding: '0.4rem 0.5rem', borderBottom: '1px solid var(--border)', flexWrap: 'wrap' }}>
                        <button type="button" className="dte-tb dte-add" disabled={readOnly}
                            onClick={(e) => { const r = e.currentTarget.getBoundingClientRect(); setMenu({ x: r.left, y: r.bottom + 4, items: addItems(), label: 'Add' }); }}>
                            <Icon name="plus" size={15} /> Add <Icon name="caret" size={13} />
                        </button>
                        <span style={{ width: 1, height: 18, background: 'var(--border)', margin: '0 4px' }} />
                        <ToolBtn icon="dup" label="Duplicate (Ctrl+D)" disabled={readOnly || !movable} onClick={doDuplicate} />
                        <ToolBtn icon="trash" label="Delete (Del)" disabled={readOnly || !deletable} onClick={doDelete} />
                        <span style={{ width: 1, height: 18, background: 'var(--border)', margin: '0 4px' }} />
                        <ToolBtn icon="up" label="Move up (Alt+↑)" disabled={readOnly || !movable || node.i === 0} onClick={() => doMove(-1)} />
                        <ToolBtn icon="down" label="Move down (Alt+↓)" disabled={readOnly || !movable || node.i === node.arr.length - 1} onClick={() => doMove(1)} />
                        <span style={{ width: 1, height: 18, background: 'var(--border)', margin: '0 4px' }} />
                        <ToolBtn icon="undo" label="Undo (Ctrl+Z)" disabled={readOnly || !hist.past.length} onClick={undo} />
                        <ToolBtn icon="redo" label="Redo (Ctrl+Y)" disabled={readOnly || !hist.future.length} onClick={redo} />
                        <span style={{ flex: 1 }} />
                        <ToolBtn icon="expand" label="Expand all" onClick={() => setExpanded(new Set(allContainerKeys(model)))} />
                        <ToolBtn icon="collapse" label="Collapse all" onClick={() => setExpanded(new Set(model.duts.map((d) => d[ID])))} />
                    </div>
                    <button type="button" onClick={() => setSelKey(CAL_KEY)} aria-pressed={selKey === CAL_KEY}
                        style={{ display: 'flex', alignItems: 'center', gap: 8, width: '100%', textAlign: 'left', padding: '0.45rem 0.75rem',
                            border: 0, borderBottom: '1px solid var(--border)', cursor: 'pointer', fontSize: '0.8rem',
                            background: selKey === CAL_KEY ? 'rgba(99,102,241,0.14)' : 'transparent', color: 'var(--text-primary)',
                            boxShadow: selKey === CAL_KEY ? 'inset 2px 0 0 var(--accent)' : 'none' }}>
                        <span style={{ color: '#d97706' }}>◎</span>
                        <span style={{ flex: 1 }}>Calibrations &amp; self-tests</span>
                        <span style={{ color: issueLevels.get(CAL_KEY) === 'error' ? '#ef4444' : 'var(--text-muted)', fontSize: '0.72rem' }}>
                            {(model.calibrations || []).length}{issueLevels.get(CAL_KEY) ? ' ⚠' : ''}
                        </span>
                    </button>
                    <div style={{ padding: '0.4rem 0.5rem', borderBottom: '1px solid var(--border)' }}>
                        <input className="dte-input" placeholder="Filter tree… (name, class, module)" aria-label="Filter tree" value={filter} onChange={(e) => setFilter(e.target.value)} />
                    </div>
                    <div style={{ flex: 1, overflow: 'auto' }}>
                        {meta ? (
                            <DutTree
                                rows={rows} index={index} selKey={selKey} expanded={expanded} filtering={!!filter}
                                changed={changed} issueLevels={issueLevels} readOnly={readOnly}
                                onSelect={setSelKey}
                                onToggle={(k) => setExpanded((e) => { const n = new Set(e); if (n.has(k)) n.delete(k); else n.add(k); return n; })}
                                onContextMenu={(k, x, y) => {
                                    if (readOnly) return;
                                    // The menu items are built at render time, after the selection has moved to `k`
                                    setSelKey(k);
                                    setMenu({ x, y });
                                }}
                                dropRuleFor={(src, tgt, zone) => (readOnly ? null : dropRule(model, src, tgt, zone))}
                                onDrop={(src, rule, copy) => {
                                    const [next, id] = applyDrop(model, src, rule, copy);
                                    commit(next, id);
                                    const n = describe(model, src, index);
                                    if (rule.link) showToast(`Added "${n.obj.name}" to the program`);
                                }}
                            />
                        ) : <div style={{ padding: '1rem', color: 'var(--text-muted)', fontSize: '0.8rem' }}>Loading…</div>}
                    </div>
                    <div style={{ borderTop: '1px solid var(--border)', padding: '0.45rem 0.75rem', display: 'flex', flexWrap: 'wrap', gap: '0.3rem 0.75rem', fontSize: '0.66rem', color: 'var(--text-muted)' }}>
                        {LEGEND.map((k) => (
                            <span key={k} style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                                <Icon name={k} size={12} color={typeMeta(k).color} />{typeMeta(k).label}
                            </span>
                        ))}
                    </div>
                </section>

                {/* Editor pane */}
                <section aria-label="Item editor" style={{ flex: 1, overflow: 'auto', padding: '1.25rem 1.5rem 2rem', minWidth: 0 }}>
                    <div style={{ maxWidth: 900 }}>
                        {selKey === CAL_KEY
                            ? <CalibrationsEditor model={model} issues={nodeIssues} readOnly={readOnly} onChange={onEditCalibrations} />
                            : <NodeEditor model={model} node={node} catalog={catalog} issues={nodeIssues} readOnly={readOnly} onEdit={onEdit} onSelect={select} />}
                    </div>
                </section>
            </div>

            {/* Status bar */}
            <div style={{ display: 'flex', alignItems: 'center', gap: '1rem', padding: '0.35rem 1rem', borderTop: '1px solid var(--border)', background: 'var(--bg-card)', fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                {errorCount
                    ? <button type="button" className="dte-link" style={{ color: 'var(--fail)', fontSize: '0.72rem' }} onClick={() => cycleIssues('error')}>⛔ {errorCount} error{errorCount > 1 ? 's' : ''}</button>
                    : <span style={{ color: 'var(--pass)' }}>✓ No errors</span>}
                {warningCount > 0 && <button type="button" className="dte-link" style={{ color: 'var(--error)', fontSize: '0.72rem' }} onClick={() => cycleIssues('warning')}>⚠ {warningCount} warning{warningCount > 1 ? 's' : ''}</button>}
                {issues.some((i) => !i.key) && <span style={{ color: 'var(--fail)' }}>{issues.filter((i) => !i.key).map((i) => i.msg).join('; ')}</span>}
                <span style={{ flex: 1 }} />
                {meta?.config_hash && <span>Config hash: <code>{meta.config_hash.slice(0, 12)}…</code></span>}
                <span>Drag = move · Ctrl+drag = copy · suite → program = add</span>
            </div>

            {menu && (
                <PopupMenu
                    x={menu.x} y={menu.y} label={menu.label || 'Actions'}
                    items={menu.items || [...addItems().map((i) => (i.header ? { header: `Add — ${i.header.replace(/^In /, '')}` } : i)), ...actionItems()]}
                    onClose={() => setMenu(null)}
                />
            )}

            {confirmSave && (
                <div role="dialog" aria-modal="true" aria-labelledby="dte-save-title" onClick={() => setConfirmSave(false)}
                    style={{ position: 'fixed', inset: 0, zIndex: 1400, background: 'rgba(0,0,0,0.6)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                    <div onClick={(e) => e.stopPropagation()} style={{ background: 'var(--bg-card)', border: '1px solid var(--border)', borderRadius: 12, padding: '1.4rem', width: 560, maxWidth: '92vw', boxShadow: '0 20px 60px rgba(0,0,0,0.5)' }}>
                        <h3 id="dte-save-title" style={{ margin: '0 0 0.75rem', color: 'var(--text-primary)' }}>Save &amp; apply the DUT configuration?</h3>
                        <div style={{ color: 'var(--text-secondary)', fontSize: '0.82rem', marginBottom: '0.75rem', lineHeight: 1.5 }}>
                            The tester first checks the new configuration by importing every test class and building all programs.
                            The current <code>duts.json</code> is kept as a timestamped backup, the DUTs are reloaded, and the following runs get a new config hash.
                        </div>
                        <div style={{ fontFamily: 'monospace', fontSize: '0.75rem', background: 'var(--bg-base)', border: '1px solid var(--border)', borderRadius: 6, padding: '0.6rem 0.75rem', maxHeight: 220, overflow: 'auto', lineHeight: 1.6 }}>
                            {changedLabels.map((l, i) => <div key={i} style={{ color: 'var(--error)' }}>~ {l}</div>)}
                            {removedCount > 0 && <div style={{ color: 'var(--fail)' }}>− {removedCount} item(s) removed</div>}
                        </div>
                        {meta?.json5 && (
                            <div style={{ marginTop: '0.75rem', fontSize: '0.78rem', padding: '0.55rem 0.75rem', borderRadius: 6, background: 'rgba(245,158,11,0.1)', border: '1px solid rgba(245,158,11,0.4)', color: 'var(--text-secondary)' }}>
                                ⚠ The current file uses JSON5 (e.g. <code>{'//'}</code> comments). Comments are not kept — use the Notes fields (saved as <code>_comment</code>). The original file stays in the backup.
                            </div>
                        )}
                        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.5rem', marginTop: '1rem' }}>
                            <Btn onClick={() => setConfirmSave(false)}>Cancel</Btn>
                            <Btn variant="primary" onClick={doSave}>Save &amp; Apply</Btn>
                        </div>
                    </div>
                </div>
            )}

            {toast && (
                <div role="status" style={{
                    position: 'fixed', bottom: 44, right: 20, zIndex: 1500, background: 'var(--bg-card)', color: 'var(--text-primary)',
                    border: `1px solid ${toast.tone === 'error' ? 'var(--fail)' : 'var(--pass)'}`, padding: '0.6rem 1rem', borderRadius: 8,
                    boxShadow: '0 8px 24px rgba(0,0,0,0.3)', fontSize: '0.82rem', maxWidth: 480,
                }}>{toast.msg}</div>
            )}
        </div>
    );
}

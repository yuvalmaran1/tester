// Pure data logic for the DUT editor: duts.json <-> editable model, tree flattening,
// drag & drop rules, structural edits and validation. No React in here.

export const ID = '__id';
/** Pseudo selection key of the calibrations & self-tests editor. */
export const CAL_KEY = '__calibrations__';

// Used when duts.json has no `maintenance_categories`. Keep in sync with
// tester/Maintenance.py DEFAULT_MAINTENANCE_CATEGORIES.
export const DEFAULT_MAINTENANCE_CATEGORIES = [
    'Fixture maintenance', 'Pogo pins or contacts', 'Cleaning', 'Instrument swap or repair',
    'Component service or replacement', 'Cable or adapter replacement', 'Software or configuration',
    'Calibration note', 'Downtime reason', 'Other',
];

// Offered when duts.json turns the downtime question on (`downtime_reasons: []`).
// Keep in sync with tester/StationHealth.py DEFAULT_DOWNTIME_REASONS.
export const DEFAULT_DOWNTIME_REASONS = [
    'Power loss', 'Instrument fault', 'Fixture or cable repair', 'Software or configuration change',
    'Planned maintenance', 'Network or IT problem', 'No operator or no material', 'Other',
];
export const FILE_KEY = '_file';

let counter = 0;
const newId = (prefix) => `${prefix}${++counter}`;

export const clone = (o) => JSON.parse(JSON.stringify(o));

// ── conversion ──────────────────────────────────────────────────────────────

function normalizeRef(r) {
    if (typeof r === 'string') return { [ID]: newId('r'), testsuite: r };
    const ref = { ...r, [ID]: newId('r') };
    if (!('testsuite' in ref)) {
        // Old format: {"name": <suite>, ...} selects the suite by name
        ref.testsuite = ref.name;
        delete ref.name;
    }
    return ref;
}

/** duts.json content → editor model (every editable object gets a stable __id). */
export function fromConfig(config) {
    const m = clone(config || { duts: [] });
    m.duts = (m.duts || []).map((d) => {
        d[ID] = newId('d');
        d.testsuites = (d.testsuites || []).map((s) => {
            s[ID] = newId('s');
            s.testcases = (s.testcases || []).map((t) => ({ ...t, [ID]: newId('t') }));
            return s;
        });
        d.programs = (d.programs || []).map((p) => {
            p[ID] = newId('p');
            p.testsuites = (p.testsuites || []).map(normalizeRef);
            return p;
        });
        return d;
    });
    return m;
}

/** Editor model → duts.json content (ids removed, plain references written as strings). */
export function toConfig(model) {
    const c = JSON.parse(JSON.stringify(model, (k, v) => (k === ID ? undefined : v)));
    c.duts.forEach((d) => {
        d.programs.forEach((p) => {
            p.testsuites = p.testsuites.map((r) => (Object.keys(r).length === 1 && 'testsuite' in r ? r.testsuite : r));
        });
    });
    return c;
}

// ── lookup ──────────────────────────────────────────────────────────────────

/** id → {kind, obj, arr, i, dut, parent} for every object in the model. */
export function buildIndex(model) {
    const ix = {};
    model.duts.forEach((d, di) => {
        ix[d[ID]] = { kind: 'dut', obj: d, arr: model.duts, i: di, dut: d, parent: null };
        d.testsuites.forEach((s, si) => {
            ix[s[ID]] = { kind: 'suite', obj: s, arr: d.testsuites, i: si, dut: d, parent: d };
            s.testcases.forEach((t, ti) => {
                ix[t[ID]] = { kind: 'testcase', obj: t, arr: s.testcases, i: ti, dut: d, parent: s };
            });
        });
        d.programs.forEach((p, pi) => {
            ix[p[ID]] = { kind: 'program', obj: p, arr: d.programs, i: pi, dut: d, parent: d };
            p.testsuites.forEach((r, ri) => {
                ix[r[ID]] = { kind: 'ref', obj: r, arr: p.testsuites, i: ri, dut: d, parent: p };
            });
        });
    });
    return ix;
}

export const splitKey = (key) => {
    const [id, sub] = String(key).split(':');
    return { id, sub };
};

/** Resolve a tree key (object id or `${id}:setup|cleanup|suites|programs|sn`) to a node descriptor. */
export function describe(model, key, ix = buildIndex(model)) {
    if (!key) return null;
    const { id, sub } = splitKey(key);
    const base = ix[id];
    if (!base) return null;
    if (!sub) return { key, ...base };
    if (sub === 'setup' || sub === 'cleanup') {
        if (!base.obj[sub]) return null;
        return { key, kind: 'hook', hook: sub, obj: base.obj, owner: base, dut: base.dut };
    }
    if (sub === 'suites' || sub === 'programs') return { key, kind: 'folder', folder: sub, obj: base.obj, dut: base.dut };
    if (sub === 'sn') return base.obj.sn_generator ? { key, kind: 'sn', obj: base.obj, owner: base, dut: base.dut } : null;
    return null;
}

export const resultType = (catalog, module, cls) => catalog?.[module]?.[cls];

export const testModule = (tc, suite) => tc.module || suite?.module || '';

export const suiteUsage = (dut, name) => dut.programs.filter((p) => p.testsuites.some((r) => r.testsuite === name));

export function uniqueName(base, arr) {
    let name = base;
    let i = 2;
    while (arr.some((x) => x.name === name)) name = `${base} ${i++}`;
    return name;
}

// ── tree flattening ─────────────────────────────────────────────────────────

/**
 * Visible tree rows. With `filter`, every matching row is shown together with its
 * ancestors, regardless of the expanded state.
 */
export function flatten(model, expanded, catalog, filter = '') {
    const rows = [];
    const all = !!filter;
    const open = (k) => all || expanded.has(k);
    const push = (row, ancestors) => rows.push({ ...row, ancestors });

    model.duts.forEach((d) => {
        const dk = d[ID];
        push({ key: dk, kind: 'dut', icon: 'dut', label: d.name, depth: 0, hasKids: true, meta: d.product_id, draggable: true }, []);
        if (!open(dk)) return;
        const a1 = [dk];
        if (d.setup) push({ key: `${dk}:setup`, kind: 'hook', icon: 'setup', label: `Setup · ${d.setup}`, depth: 1 }, a1);

        const fs = `${dk}:suites`;
        push({ key: fs, kind: 'folder', icon: 'folder', label: 'Test Suites', depth: 1, hasKids: true, meta: String(d.testsuites.length) }, a1);
        if (open(fs)) d.testsuites.forEach((s) => {
            const sk = s[ID];
            push({ key: sk, kind: 'suite', icon: 'suite', label: s.name, depth: 2, hasKids: true, meta: String(s.testcases.length), draggable: true, file: s[FILE_KEY] }, [...a1, fs]);
            if (!open(sk)) return;
            const a3 = [...a1, fs, sk];
            if (s.setup) push({ key: `${sk}:setup`, kind: 'hook', icon: 'setup', label: `Setup · ${s.setup}`, depth: 3 }, a3);
            s.testcases.forEach((t) => {
                const rt = resultType(catalog, testModule(t, s), t.test);
                push({ key: t[ID], kind: 'testcase', icon: rt || 'unknown', label: t.name, sub: t.test, depth: 3, draggable: true }, a3);
            });
            if (s.cleanup) push({ key: `${sk}:cleanup`, kind: 'hook', icon: 'cleanup', label: `Cleanup · ${s.cleanup}`, depth: 3 }, a3);
        });

        const fp = `${dk}:programs`;
        push({ key: fp, kind: 'folder', icon: 'folder', label: 'Programs', depth: 1, hasKids: true, meta: String(d.programs.length) }, a1);
        if (open(fp)) d.programs.forEach((p) => {
            const pk = p[ID];
            push({ key: pk, kind: 'program', icon: 'program', label: p.name, depth: 2, hasKids: true, meta: String(p.testsuites.length), draggable: true }, [...a1, fp]);
            if (!open(pk)) return;
            const a3 = [...a1, fp, pk];
            if (p.sn_generator) push({ key: `${pk}:sn`, kind: 'sn', icon: 'sn', label: `SN generator · ${p.sn_generator.test || ''}`, depth: 3 }, a3);
            p.testsuites.forEach((r) => push({
                key: r[ID], kind: 'ref', icon: 'ref', label: r.name || r.testsuite,
                sub: r.name ? r.testsuite : '', depth: 3, draggable: true,
            }, a3));
        });
        if (d.cleanup) push({ key: `${dk}:cleanup`, kind: 'hook', icon: 'cleanup', label: `Cleanup · ${d.cleanup}`, depth: 1 }, a1);
    });

    if (!filter) return rows;
    const f = filter.toLowerCase();
    const ix = buildIndex(model);
    const matches = rows.filter((r) => {
        if (r.kind === 'folder') return false;
        const o = ix[splitKey(r.key).id]?.obj || {};
        return [r.label, r.sub, o.test, o.module].some((s) => s && String(s).toLowerCase().includes(f));
    });
    const keep = new Set();
    matches.forEach((r) => { keep.add(r.key); r.ancestors.forEach((a) => keep.add(a)); });
    return rows.filter((r) => keep.has(r.key));
}

/** Keys that must be expanded for `key` to be visible. */
export function ancestorsOf(model, key) {
    const n = describe(model, key);
    if (!n) return [];
    const dk = n.dut[ID];
    switch (n.kind) {
        case 'suite': return [dk, `${dk}:suites`];
        case 'testcase': return [dk, `${dk}:suites`, n.parent[ID]];
        case 'program': return [dk, `${dk}:programs`];
        case 'ref': return [dk, `${dk}:programs`, n.parent[ID]];
        case 'sn': return [dk, `${dk}:programs`, n.owner.obj[ID]];
        case 'hook': return n.owner.kind === 'suite' ? [dk, `${dk}:suites`, n.owner.obj[ID]] : [dk];
        case 'folder': return [dk];
        default: return [];
    }
}

export function allContainerKeys(model) {
    const keys = [];
    model.duts.forEach((d) => {
        keys.push(d[ID], `${d[ID]}:suites`, `${d[ID]}:programs`);
        d.testsuites.forEach((s) => keys.push(s[ID]));
        d.programs.forEach((p) => keys.push(p[ID]));
    });
    return keys;
}

// ── drag & drop ─────────────────────────────────────────────────────────────

/**
 * Where `srcKey` would land when dropped on `tgtKey` (zone: 'before' | 'after' | 'into').
 * Returns {owner, field, index, link?} — `owner` is the id of the object whose `field`
 * array receives the item ('root' for the DUT list) — or null when the drop is not allowed.
 * `link` means a reference to the dragged suite is created instead of moving it.
 */
export function dropRule(model, srcKey, tgtKey, zone) {
    if (!srcKey || !tgtKey || srcKey === tgtKey) return null;
    const ix = buildIndex(model);
    const src = describe(model, srcKey, ix);
    const tgt = describe(model, tgtKey, ix);
    if (!src || !tgt || !src.arr) return null;
    const sameDut = src.dut === tgt.dut;
    const at = (n) => n.i + (zone === 'after' ? 1 : 0);
    const id = (o) => o[ID];

    switch (src.kind) {
        case 'testcase':
            if (tgt.kind === 'testcase' && zone !== 'into') return { owner: id(tgt.parent), field: 'testcases', index: at(tgt) };
            if (tgt.kind === 'suite' && zone === 'into') return { owner: id(tgt.obj), field: 'testcases', index: tgt.obj.testcases.length };
            return null;
        case 'suite':
            if (!sameDut) return null;
            if (tgt.kind === 'suite' && zone !== 'into') return { owner: id(tgt.dut), field: 'testsuites', index: at(tgt) };
            if (tgt.kind === 'program' && zone === 'into') return { owner: id(tgt.obj), field: 'testsuites', index: tgt.obj.testsuites.length, link: true };
            if (tgt.kind === 'ref' && zone !== 'into') return { owner: id(tgt.parent), field: 'testsuites', index: at(tgt), link: true };
            return null;
        case 'ref':
            if (!sameDut) return null;
            if (tgt.kind === 'ref' && zone !== 'into') return { owner: id(tgt.parent), field: 'testsuites', index: at(tgt) };
            if (tgt.kind === 'program' && zone === 'into') return { owner: id(tgt.obj), field: 'testsuites', index: tgt.obj.testsuites.length };
            return null;
        case 'program':
            if (sameDut && tgt.kind === 'program' && zone !== 'into') return { owner: id(tgt.dut), field: 'programs', index: at(tgt) };
            return null;
        case 'dut':
            if (tgt.kind === 'dut' && zone !== 'into') return { owner: 'root', field: 'duts', index: at(tgt) };
            return null;
        default:
            return null;
    }
}

function withNewIds(obj) {
    const c = clone(obj);
    const walk = (o) => {
        if (Array.isArray(o)) o.forEach(walk);
        else if (o && typeof o === 'object') {
            if (o[ID]) o[ID] = newId(o[ID][0]);
            Object.values(o).forEach(walk);
        }
    };
    walk(c);
    return c;
}

/** Apply a drop computed by dropRule. Returns [newModel, id of the moved/created item]. */
export function applyDrop(model, srcKey, rule, copy = false) {
    const m = clone(model);
    const ix = buildIndex(m);
    const src = ix[srcKey];
    const arr = rule.owner === 'root' ? m.duts : ix[rule.owner].obj[rule.field];
    if (rule.link) {
        const ref = { [ID]: newId('r'), testsuite: src.obj.name };
        arr.splice(rule.index, 0, ref);
        return [m, ref[ID]];
    }
    if (copy) {
        const c = withNewIds(src.obj);
        if (src.kind !== 'ref' && src.kind !== 'testcase') c.name = uniqueName(c.name, arr);
        arr.splice(rule.index, 0, c);
        return [m, c[ID]];
    }
    let index = rule.index;
    if (src.arr === arr && src.i < index) index--;
    src.arr.splice(src.i, 1);
    arr.splice(index, 0, src.obj);
    return [m, src.obj[ID]];
}

// ── structural edits (all return [newModel, id to select]) ──────────────────

/** Clone the model, let `fn(m, ix)` mutate it, return [clone, fn's return value]. */
export function mutate(model, fn) {
    const m = clone(model);
    const ret = fn(m, buildIndex(m));
    return [m, ret];
}

export const newTestCase = (name, module, test, type) => {
    const tc = { name, module, test };
    if (type === 'numeric' || type === 'numeric2d') tc.tolerance = { min: 0, max: 0 };
    else if (type === 'string') tc.tolerance = { expected: '' };
    else if (type === 'bool') tc.tolerance = { expected: true };
    tc[ID] = newId('t');
    return tc;
};

export function addTestCase(model, suiteId, afterId, catalog) {
    return mutate(model, (m, ix) => {
        const s = ix[suiteId].obj;
        // Default to the class of the neighbouring test, else the first class of the suite module
        const neighbour = afterId ? ix[afterId]?.obj : s.testcases[s.testcases.length - 1];
        let mod = neighbour ? testModule(neighbour, s) : s.module;
        let test = neighbour?.test;
        if (!test) {
            if (!catalog?.[mod]) mod = Object.keys(catalog || {})[0] || s.module || '';
            test = Object.keys(catalog?.[mod] || {})[0] || '';
        }
        const tc = newTestCase(uniqueName('New Test', s.testcases), mod, test, resultType(catalog, mod, test));
        if (mod === s.module) delete tc.module;
        const at = afterId && ix[afterId] ? ix[afterId].i + 1 : s.testcases.length;
        s.testcases.splice(at, 0, tc);
        return tc[ID];
    });
}

export function addSuite(model, dutId, catalog) {
    return mutate(model, (m, ix) => {
        const d = ix[dutId].obj;
        const mod = d.testsuites[0]?.module || Object.keys(catalog || {})[0] || '';
        const s = { name: uniqueName('New Suite', d.testsuites), module: mod, testcases: [], [ID]: newId('s') };
        d.testsuites.push(s);
        return s[ID];
    });
}

export function addProgram(model, dutId) {
    return mutate(model, (m, ix) => {
        const d = ix[dutId].obj;
        const p = { name: uniqueName('New Program', d.programs), description: '', testsuites: [], [ID]: newId('p') };
        d.programs.push(p);
        return p[ID];
    });
}

export function addDut(model) {
    return mutate(model, (m) => {
        const d = { name: uniqueName('New DUT', m.duts), description: '', product_id: '', testsuites: [], programs: [], [ID]: newId('d') };
        m.duts.push(d);
        return d[ID];
    });
}

export function addRef(model, programId, suiteName, afterId) {
    return mutate(model, (m, ix) => {
        const p = ix[programId].obj;
        const r = { [ID]: newId('r'), testsuite: suiteName };
        const at = afterId && ix[afterId] ? ix[afterId].i + 1 : p.testsuites.length;
        p.testsuites.splice(at, 0, r);
        return r[ID];
    });
}

export function duplicate(model, id) {
    return mutate(model, (m, ix) => {
        const n = ix[id];
        const c = withNewIds(n.obj);
        if (n.kind !== 'ref') c.name = uniqueName(`${n.obj.name} (copy)`, n.arr);
        n.arr.splice(n.i + 1, 0, c);
        return c[ID];
    });
}

export function move(model, id, delta) {
    return mutate(model, (m, ix) => {
        const n = ix[id];
        const j = n.i + delta;
        if (j < 0 || j >= n.arr.length) return id;
        const [x] = n.arr.splice(n.i, 1);
        n.arr.splice(j, 0, x);
        return id;
    });
}

/** Delete the item behind `key`. Deleting a suite also removes the program references to it. */
export function remove(model, key) {
    return mutate(model, (m, ix) => {
        const n = describe(m, key, ix);
        if (!n) return null;
        if (n.kind === 'hook') { delete n.obj[n.hook]; return n.obj[ID]; }
        if (n.kind === 'sn') { delete n.obj.sn_generator; return n.obj[ID]; }
        if (!n.arr) return null;
        if (n.kind === 'suite') {
            n.dut.programs.forEach((p) => { p.testsuites = p.testsuites.filter((r) => r.testsuite !== n.obj.name); });
        }
        n.arr.splice(n.i, 1);
        const next = n.arr[Math.min(n.i, n.arr.length - 1)];
        if (next) return next[ID];
        if (n.kind === 'testcase' || n.kind === 'ref') return n.parent[ID];
        if (n.kind === 'suite') return `${n.dut[ID]}:suites`;
        if (n.kind === 'program') return `${n.dut[ID]}:programs`;
        return null;
    });
}

/** Rename a suite and every program reference that points to it (mutates `m`). */
export function renameSuite(ix, suiteId, newName) {
    const n = ix[suiteId];
    const old = n.obj.name;
    n.obj.name = newName;
    n.dut.programs.forEach((p) => p.testsuites.forEach((r) => { if (r.testsuite === old) r.testsuite = newName; }));
}

// ── attributes ──────────────────────────────────────────────────────────────

/** Attributes inherited by the item behind `key`: {name: {v, from}} (later sources win). */
export function inheritedAttrs(model, key) {
    const n = describe(model, key);
    const out = {};
    if (!n) return out;
    const put = (attr, from) => Object.entries(attr || {}).forEach(([k, v]) => { out[k] = { v, from }; });
    if (n.kind !== 'dut') put(n.dut.attr, 'DUT');
    if (n.kind === 'testcase') put(n.parent.attr, 'suite');
    if (n.kind === 'ref') {
        put(n.dut.testsuites.find((s) => s.name === n.obj.testsuite)?.attr, 'suite');
        put(n.parent.attr, 'program');
    }
    return out;
}

// ── validation ──────────────────────────────────────────────────────────────

const isNum = (v) => typeof v === 'number' && !Number.isNaN(v);

/** Client-side checks; the backend repeats them (and imports every class) on save. */
export function validate(model, catalog) {
    const issues = [];
    const err = (key, msg) => issues.push({ sev: 'error', key, msg });
    const warn = (key, msg) => issues.push({ sev: 'warning', key, msg });
    const knownClass = (key, module, cls, label) => {
        if (!module) return err(key, `${label}: no module selected`);
        if (!catalog) return;
        if (!catalog[module]) warn(key, `${label}: module '${module}' was not found by class discovery (checked on save)`);
        else if (!catalog[module][cls]) err(key, `${label}: class '${cls}' not found in '${module}'`);
    };
    const names = (arr, kind) => {
        const seen = new Set();
        arr.forEach((o) => {
            const name = String(o.name ?? '').trim();
            if (!name) err(o[ID], `${kind} name is empty`);
            else if (seen.has(name)) err(o[ID], `Duplicate ${kind.toLowerCase()} name '${name}'`);
            seen.add(name);
        });
    };

    if (!model.duts.length) err(null, 'The configuration must contain at least one DUT');
    names(model.duts, 'DUT');
    model.duts.forEach((d) => {
        const dk = d[ID];
        if (d.setup) knownClass(`${dk}:setup`, d.module, d.setup, 'DUT setup');
        if (d.cleanup) knownClass(`${dk}:cleanup`, d.module, d.cleanup, 'DUT cleanup');
        names(d.testsuites, 'Suite');
        names(d.programs, 'Program');
        if (!d.programs.length) err(dk, `DUT '${d.name}' has no programs`);
        const suiteNames = new Set(d.testsuites.map((s) => s.name));

        d.testsuites.forEach((s) => {
            const sk = s[ID];
            if (!s.module) err(sk, `Suite '${s.name}': module is required`);
            if (s.setup) knownClass(`${sk}:setup`, s.module, s.setup, `Suite '${s.name}' setup`);
            if (s.cleanup) knownClass(`${sk}:cleanup`, s.module, s.cleanup, `Suite '${s.name}' cleanup`);
            if (!s.testcases.length) warn(sk, `Suite '${s.name}' has no test cases`);
            if (!suiteUsage(d, s.name).length) warn(sk, `Suite '${s.name}' is not used by any program`);
            const tcNames = new Set();
            s.testcases.forEach((t) => {
                const tk = t[ID];
                if (!String(t.name ?? '').trim()) err(tk, 'Test case name is empty');
                else if (tcNames.has(t.name)) warn(tk, `Duplicate test case name '${t.name}' in suite '${s.name}'`);
                tcNames.add(t.name);
                if (!t.test) err(tk, `Test case '${t.name}': no test class selected`);
                else knownClass(tk, testModule(t, s), t.test, `Test case '${t.name}'`);
                const tol = t.tolerance || {};
                if (isNum(tol.min) && isNum(tol.max) && tol.min > tol.max) err(tk, `Test case '${t.name}': min is greater than max`);
            });
        });

        d.programs.forEach((p) => {
            const pk = p[ID];
            if (!p.testsuites.length) warn(pk, `Program '${p.name}' is empty`);
            if (p.sn_generator) knownClass(`${pk}:sn`, p.sn_generator.module, p.sn_generator.test, `Program '${p.name}' SN generator`);
            p.testsuites.forEach((r) => {
                if (!suiteNames.has(r.testsuite)) err(r[ID], `Program '${p.name}' references unknown suite '${r.testsuite}'`);
                if (r.reps !== undefined && (!Number.isInteger(r.reps) || r.reps < 1)) err(r[ID], 'Repetitions must be a positive integer');
            });
        });
    });
    validateCalibrations(model, err, warn);
    return issues;
}

const CAL_KINDS = ['calibration', 'self_test', 'verification'];

function validateCalibrations(model, err, warn) {
    const cats = model.maintenance_categories;
    if (cats !== undefined) {
        if (!Array.isArray(cats)) err(CAL_KEY, 'Maintenance categories must be a list');
        else {
            const seen = new Set();
            cats.forEach((c) => {
                const name = typeof c === 'string' ? c.trim() : '';
                if (!name) err(CAL_KEY, 'Maintenance category without a name');
                else if (seen.has(name.toLowerCase())) err(CAL_KEY, `Duplicate maintenance category '${name}'`);
                seen.add(name.toLowerCase());
            });
        }
    }
    const reasons = model.downtime_reasons;
    if (reasons !== undefined) {
        if (!Array.isArray(reasons)) err(CAL_KEY, 'Downtime reasons must be a list');
        else {
            const seen = new Set();
            reasons.forEach((r) => {
                const name = typeof r === 'string' ? r.trim() : '';
                if (!name) err(CAL_KEY, 'Downtime reason without a name');
                else if (seen.has(name.toLowerCase())) err(CAL_KEY, `Duplicate downtime reason '${name}'`);
                seen.add(name.toLowerCase());
            });
        }
    }
    const refUnits = model.reference_units || [];
    const seenUnits = new Set();
    refUnits.forEach((u, i) => {
        const label = `Reference unit '${u.serial_number || u.name || i + 1}'`;
        if (!String(u.serial_number ?? '').trim()) err(CAL_KEY, `${label}: serial number is empty`);
        const dut = model.duts.find((d) => d.name === u.dut);
        if (!dut) err(CAL_KEY, `${label}: select its DUT`);
        const k = `${u.dut}\u0000${u.serial_number}`;
        if (seenUnits.has(k)) err(CAL_KEY, `${label} is declared twice for DUT '${u.dut}'`);
        seenUnits.add(k);
        const refs = u.references || [];
        if (!refs.length) err(CAL_KEY, `${label}: add at least one reference value`);
        refs.forEach((r) => {
            if (!r.test) { err(CAL_KEY, `${label}: a reference value has no test`); return; }
            if (dut && !dut.testsuites.some((s) => (!r.suite || s.name === r.suite) && s.testcases.some((t) => t.name === r.test))) {
                err(CAL_KEY, `${label}: no test '${r.test}' in DUT '${u.dut}'`);
            }
            if (!isNum(r.value)) err(CAL_KEY, `${label}, '${r.test}': reference value must be a number`);
            const hasAbs = r.max_diff !== undefined, hasPct = r.max_diff_pct !== undefined;
            if (hasAbs === hasPct) err(CAL_KEY, `${label}, '${r.test}': set one allowed difference`);
            else if (!(isNum(hasAbs ? r.max_diff : r.max_diff_pct) && (hasAbs ? r.max_diff : r.max_diff_pct) >= 0)) {
                err(CAL_KEY, `${label}, '${r.test}': allowed difference must be a non-negative number`);
            }
        });
        if (dut && !dut.programs.some((p) => p.kind === 'verification')) warn(CAL_KEY, `${label}: DUT '${u.dut}' has no verification program`);
    });
    const cals = model.calibrations || [];
    const ids = new Set();
    cals.forEach((c) => {
        const label = `Calibration '${c.name || c.id || '?'}'`;
        if (!String(c.id ?? '').trim()) err(CAL_KEY, `${label}: id is empty`);
        else if (ids.has(c.id)) err(CAL_KEY, `Duplicate calibration id '${c.id}'`);
        ids.add(c.id);
        const kind = c.kind || 'calibration';
        if (!CAL_KINDS.includes(kind)) err(CAL_KEY, `${label}: invalid kind '${kind}'`);
        const dut = model.duts.find((d) => d.name === c.dut);
        const prog = dut && dut.programs.find((p) => p.name === c.program);
        if (!c.dut || !c.program) err(CAL_KEY, `${label}: select the DUT and program that perform it`);
        else if (!prog) err(CAL_KEY, `${label}: program '${c.program}' not found in DUT '${c.dut}'`);
        else if ((prog.kind || 'production') !== kind) err(CAL_KEY, `${label} is a ${kind} but program '${c.program}' has kind '${prog.kind || 'production'}'`);
        if (!isNum(c.valid_days) && !isNum(c.valid_runs)) err(CAL_KEY, `${label}: set valid days and/or valid runs`);
        ['valid_days', 'valid_runs', 'lead_days', 'lead_runs'].forEach((k) => {
            if (c[k] !== undefined && !(isNum(c[k]) && c[k] >= 0)) err(CAL_KEY, `${label}: ${k} must be a non-negative number`);
        });
    });
    const check = (obj, key, label) => (obj.requires || []).forEach((r) => {
        if (!ids.has(r)) err(key, `${label} requires undeclared calibration '${r}'`);
    });
    model.duts.forEach((d) => {
        d.programs.forEach((p) => check(p, p[ID], `Program '${p.name}'`));
        d.testsuites.forEach((s) => { check(s, s[ID], `Suite '${s.name}'`); s.testcases.forEach((t) => check(t, t[ID], `Test case '${t.name}'`)); });
    });
    if (!cals.length) return;
    const used = new Set();
    model.duts.forEach((d) => {
        d.programs.forEach((p) => (p.requires || []).forEach((r) => used.add(r)));
        d.testsuites.forEach((s) => { (s.requires || []).forEach((r) => used.add(r)); s.testcases.forEach((t) => (t.requires || []).forEach((r) => used.add(r))); });
    });
    cals.forEach((c) => { if (c.id && !used.has(c.id)) warn(CAL_KEY, `Calibration '${c.name || c.id}' is not required by any program, suite or test`); });
}

/** Map a backend error path (e.g. ['duts', 0, 'testsuites', 2]) to a tree key. */
export function keyForPath(model, path) {
    let cur = model;
    let key = null;
    if (['calibrations', 'maintenance_categories', 'reference_units', 'downtime_reasons'].includes((path || [])[0])) return CAL_KEY;
    for (const seg of path || []) {
        if (seg === 'sn_generator') return key ? `${key}:sn` : null;
        cur = cur?.[seg];
        if (cur === undefined) break;
        if (cur && cur[ID]) key = cur[ID];
    }
    return key;
}

/** Ids of items that differ from the saved model (containers count as changed when a child changed). */
export function changedKeys(model, saved) {
    const walk = (o, fn) => {
        if (Array.isArray(o)) o.forEach((x) => walk(x, fn));
        else if (o && typeof o === 'object') {
            if (o[ID]) fn(o);
            Object.values(o).forEach((x) => walk(x, fn));
        }
    };
    const before = new Map();
    if (saved) walk(saved, (o) => before.set(o[ID], JSON.stringify(o)));
    const changed = new Set();
    walk(model, (o) => { if (before.get(o[ID]) !== JSON.stringify(o)) changed.add(o[ID]); });
    return changed;
}

import {
    ID, addRef, applyDrop, buildIndex, changedKeys, dropRule, flatten, fromConfig, keyForPath,
    mutate, remove, renameSuite, toConfig, validate,
} from '../app/components/dut-editor/treeModel';

const CONFIG = {
    duts: [{
        name: 'Board', module: 'm', setup: 'S', custom_key: 42,
        testsuites: [
            { name: 'Power', module: 'm', testcases: [{ name: 'V', test: 'Volt', tolerance: { min: 1, max: 2 } }, { name: 'I', test: 'Amp' }] },
            { name: 'Ext', module: 'm', _file: 'ext.json', testcases: [{ name: 'X', test: 'Volt' }] },
        ],
        programs: [
            { name: 'Quick', testsuites: ['Power'] },
            { name: 'Full', testsuites: [{ name: 'Power' }, { testsuite: 'Ext', reps: 2 }] },
        ],
    }, {
        name: 'Other', testsuites: [{ name: 'Power', module: 'm', testcases: [] }], programs: [{ name: 'P', testsuites: ['Power'] }],
    }],
};
const CATALOG = { m: { Volt: 'numeric', Amp: 'numeric', S: 'passfail' } };

const ids = (m) => {
    const [d] = m.duts;
    return {
        dut: d[ID], power: d.testsuites[0][ID], ext: d.testsuites[1][ID],
        v: d.testsuites[0].testcases[0][ID], i: d.testsuites[0].testcases[1][ID], x: d.testsuites[1].testcases[0][ID],
        quick: d.programs[0][ID], full: d.programs[1][ID], fullRef0: d.programs[1].testsuites[0][ID],
        otherSuite: m.duts[1].testsuites[0][ID], otherProg: m.duts[1].programs[0][ID],
    };
};

test('round-trips duts.json, keeping unknown keys and plain string references', () => {
    const out = toConfig(fromConfig(CONFIG));
    expect(out.duts[0].custom_key).toBe(42);
    expect(out.duts[0].testsuites[1]._file).toBe('ext.json');
    expect(out.duts[0].programs[0].testsuites).toEqual(['Power']);
    // The old {"name": suite} reference format is normalised to the "testsuite" key
    expect(out.duts[0].programs[1].testsuites).toEqual(['Power', { testsuite: 'Ext', reps: 2 }]);
    expect(JSON.stringify(out)).not.toContain(ID);
});

test('drop rules: suites link into programs, tests move between suites, invalid drops are refused', () => {
    const m = fromConfig(CONFIG);
    const k = ids(m);
    expect(dropRule(m, k.power, k.quick, 'into')).toEqual({ owner: k.quick, field: 'testsuites', index: 1, link: true });
    expect(dropRule(m, k.v, k.ext, 'into')).toEqual({ owner: k.ext, field: 'testcases', index: 1 });
    expect(dropRule(m, k.v, k.x, 'before')).toEqual({ owner: k.ext, field: 'testcases', index: 0 });
    expect(dropRule(m, k.v, k.quick, 'into')).toBeNull();
    expect(dropRule(m, k.power, k.otherProg, 'into')).toBeNull(); // suites are resolved per DUT
    expect(dropRule(m, k.v, k.v, 'after')).toBeNull();
});

test('applyDrop moves, copies and links', () => {
    const m = fromConfig(CONFIG);
    const k = ids(m);

    const [moved] = applyDrop(m, k.v, dropRule(m, k.v, k.i, 'after'));
    expect(moved.duts[0].testsuites[0].testcases.map((t) => t.name)).toEqual(['I', 'V']);

    const [copied, copyId] = applyDrop(m, k.v, dropRule(m, k.v, k.ext, 'into'), true);
    expect(copied.duts[0].testsuites[0].testcases).toHaveLength(2);
    expect(copied.duts[0].testsuites[1].testcases.map((t) => t.name)).toEqual(['X', 'V']);
    expect(copyId).not.toBe(k.v);

    const [linked] = applyDrop(m, k.ext, dropRule(m, k.ext, k.quick, 'into'));
    expect(toConfig(linked).duts[0].programs[0].testsuites).toEqual(['Power', 'Ext']);
    expect(linked.duts[0].testsuites).toHaveLength(2); // the suite stays in the library
});

test('renaming a suite updates its references; deleting it removes them', () => {
    const m = fromConfig(CONFIG);
    const k = ids(m);
    const [renamed] = mutate(m, (mm, ix) => renameSuite(ix, k.power, 'Rails'));
    const progs = toConfig(renamed).duts[0].programs;
    expect(progs[0].testsuites).toEqual(['Rails']);
    expect(progs[1].testsuites[0]).toBe('Rails');
    expect(toConfig(renamed).duts[1].programs[0].testsuites).toEqual(['Power']); // other DUT untouched

    const [removed] = remove(m, k.power);
    expect(toConfig(removed).duts[0].programs.map((p) => p.testsuites)).toEqual([[], [{ testsuite: 'Ext', reps: 2 }]]);
});

test('validation reports errors on the offending item', () => {
    const m = fromConfig(CONFIG);
    const k = ids(m);
    expect(validate(m, CATALOG).filter((i) => i.sev === 'error')).toEqual([]);

    const [bad] = mutate(m, (mm, ix) => {
        ix[k.v].obj.tolerance = { min: 5, max: 1 };
        ix[k.i].obj.test = 'Nope';
        ix[k.ext].obj.name = 'Power';
    });
    const [bad2] = addRef(bad, k.quick, 'Missing');
    const errors = validate(bad2, CATALOG).filter((i) => i.sev === 'error');
    expect(errors.map((e) => e.key)).toEqual(expect.arrayContaining([k.v, k.i, k.ext]));
    expect(errors.some((e) => e.msg.includes("unknown suite 'Missing'"))).toBe(true);
});

test('maps backend error paths to tree keys', () => {
    const m = fromConfig(CONFIG);
    const k = ids(m);
    expect(keyForPath(m, ['duts', 0, 'testsuites', 0, 'testcases', 1])).toBe(k.i);
    expect(keyForPath(m, ['duts', 0, 'programs', 1, 'testsuites', 0])).toBe(k.fullRef0);
    expect(keyForPath(m, ['duts', 0, 'programs', 0, 'sn_generator'])).toBe(`${k.quick}:sn`);
});

test('flatten shows hooks, folders and filter matches with their ancestors', () => {
    const m = fromConfig(CONFIG);
    const k = ids(m);
    const rows = flatten(m, new Set([k.dut, `${k.dut}:suites`, k.power]), CATALOG);
    expect(rows.slice(0, 5).map((r) => r.label)).toEqual(['Board', 'Setup · S', 'Test Suites', 'Power', 'V']);
    expect(rows.find((r) => r.key === k.v).icon).toBe('numeric');

    const filtered = flatten(m, new Set(), CATALOG, 'amp');
    expect(filtered.map((r) => r.label)).toEqual(['Board', 'Test Suites', 'Power', 'I']);
});

test('changedKeys marks edited items and their containers', () => {
    const m = fromConfig(CONFIG);
    const k = ids(m);
    const [next] = mutate(m, (mm, ix) => { ix[k.x].obj.name = 'Y'; });
    const changed = changedKeys(next, m);
    expect(changed.has(k.x)).toBe(true);
    expect(changed.has(k.ext)).toBe(true);
    expect(changed.has(k.power)).toBe(false);
    expect(Object.keys(buildIndex(next))).toHaveLength(Object.keys(buildIndex(m)).length);
});

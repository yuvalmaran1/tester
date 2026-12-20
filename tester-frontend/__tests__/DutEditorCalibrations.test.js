import { CAL_KEY, fromConfig, keyForPath, toConfig, validate } from '../app/components/dut-editor/treeModel';

const config = () => ({
    calibrations: [
        { id: 'dmm', name: 'DMM calibration', kind: 'calibration', dut: 'Board', program: 'DMM Cal', valid_days: 90, lead_days: 7 },
    ],
    duts: [{
        name: 'Board', module: 'm',
        programs: [
            { name: 'Production', requires: ['dmm'], testsuites: ['Main'] },
            { name: 'DMM Cal', kind: 'calibration', testsuites: ['Main'] },
        ],
        testsuites: [{ name: 'Main', module: 'm', testcases: [{ name: 'T', test: 'X' }] }],
    }],
});

const msgs = (model) => validate(model, null).map((i) => `${i.key === CAL_KEY ? 'CAL ' : ''}${i.msg}`);

test('calibrations survive the editor round trip', () => {
    const c = config();
    expect(toConfig(fromConfig(c)).calibrations).toEqual(c.calibrations);
});

test('a valid calibration setup has no calibration issues', () => {
    expect(msgs(fromConfig(config())).filter((m) => /alibration/.test(m))).toEqual([]);
});

test('kind mismatch, missing validity and undeclared requires are reported', () => {
    const c = config();
    c.calibrations[0].kind = 'self_test';
    delete c.calibrations[0].valid_days;
    c.duts[0].testsuites[0].testcases[0].requires = ['nope'];
    const m = msgs(fromConfig(c));
    expect(m).toContain("CAL Calibration 'DMM calibration' is a self_test but program 'DMM Cal' has kind 'calibration'");
    expect(m).toContain("CAL Calibration 'DMM calibration': set valid days and/or valid runs");
    expect(m).toContain("Test case 'T' requires undeclared calibration 'nope'");
});

test('unused calibrations warn and backend paths map to the calibrations editor', () => {
    const c = config();
    delete c.duts[0].programs[0].requires;
    const issues = validate(fromConfig(c), null);
    expect(issues.some((i) => i.sev === 'warning' && i.key === CAL_KEY && /not required/.test(i.msg))).toBe(true);
    expect(keyForPath(fromConfig(c), ['calibrations', 0])).toBe(CAL_KEY);
});

test('maintenance categories round trip, and empty or duplicate names are errors', () => {
    const c = config();
    c.maintenance_categories = ['Cleaning', 'Pogo pins'];
    expect(toConfig(fromConfig(c)).maintenance_categories).toEqual(['Cleaning', 'Pogo pins']);
    expect(msgs(fromConfig(c)).filter((m) => /category/.test(m))).toEqual([]);

    c.maintenance_categories = ['Cleaning', ' cleaning ', ''];
    const m = msgs(fromConfig(c));
    expect(m).toContain("CAL Duplicate maintenance category 'cleaning'");
    expect(m).toContain('CAL Maintenance category without a name');
    expect(keyForPath(fromConfig(c), ['maintenance_categories'])).toBe(CAL_KEY);
});

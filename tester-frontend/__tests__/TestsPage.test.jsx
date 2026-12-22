import '@testing-library/jest-dom';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import axios from 'axios';
import { pct, ticks, valueRange } from '../app/components/analysis/format';
import { ConnectionProvider } from '../app/contexts/ConnectionContext';
import { socket } from '../app/socket';
import TestsPage, { readView, viewParams } from '../app/test-query/page';

jest.mock('axios');
jest.mock('../app/socket', () => {
    const handlers = {};
    return { socket: {
        connected: true, handlers, emit: jest.fn(),
        on: jest.fn((e, cb) => { (handlers[e] = handlers[e] || new Set()).add(cb); }),
        off: jest.fn((e, cb) => handlers[e]?.delete(cb)),
    } };
});
global.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} };

const row = (name, over = {}) => ({ suite: 'Power', name, type: 'numeric', unit: 'V', decimals: 2, stat_decimals: 3, results: 50, units: 50, n: 50,
    passed: 50, failed: 0, errors: 0, skipped: 0, fail_rate: 0, lo: 1, hi: 3, mean: 2, sd: 0.1, min: 1.8, max: 2.2, median: 2, p5: 1.9, p95: 2.1,
    ppk: 3.3, pp: 3.3, ppk_low: 2.9, seconds: 1, ...over });
const group = (g, n) => ({ group: g, units: n, first_pass: n, final_pass: n, first_pass_yield: 1, final_yield: 1, first_pass_ci: [0.9, 1], retested: 0 });
const analysis = {
    group_label: 'Station', compared: ['Station', 'batch'], notes: ['A note'], pareto: [{ suite: 'Power', name: 'Rail B', count: 5, share: 0.5 }],
    yield: { ...group('', 50), runs: 60, results: { PASS: 50, FAIL: 10 }, median_seconds: 33, trend_by: 'week', trend: [group('W1', 25), group('W2', 25)], groups: [group('ST-1', 50)] },
    tests: [row('Rail A'), row('Rail B', { ppk: 0.8, fail_rate: 0.1 }), row('Button', { type: 'passfail', n: 0, mean: null, sd: null, ppk: null, lo: null, hi: null })],
    findings: [{ kind: 'group_shift', severity: 'high', title: 'Rail B differs by batch', detail: 'Batch C is off.', action: 'Look.', tests: [['Power', 'Rail B']], evidence: { dimension: 'meta:batch' } }],
};
const detail = { stats: row('Rail B'), group_label: 'batch', histogram: [{ x0: 1.8, x1: 2, count: 20 }, { x0: 2, x1: 2.2, count: 30 }], points: [], points_total: 0,
    groups: [], rows_total: 1, rows: [{ run_id: 7, time: '2026-12-01 10:00:00', serial: 'SN-7', station: 'ST-1', program: 'P', operator: '', group: 'C', value: 2.123, result: 'PASS' }] };
const options = { duts: [{ dut: 'Widget', programs: ['Final, long'], stations: ['ST-1', 'ST-2'], kinds: ['production'], runs: 60, demo_runs: 0, metadata: ['batch'], last: '2026-12-01 10:00' }] };

const answer = (url) => Promise.resolve({ data: url.includes('/options') ? options : url.includes('/analysis/test?') ? detail : analysis });
const calls = (path) => axios.get.mock.calls.map(([u]) => u).filter((u) => u.startsWith(path));
const show = () => render(<ConnectionProvider><TestsPage /></ConnectionProvider>);

beforeEach(() => { window.history.replaceState(null, '', '/test-query'); axios.get.mockReset(); axios.get.mockImplementation(answer); });

test('shows findings, yield and tests without choosing anything first', async () => {
    show();
    expect(await screen.findByText('Rail B differs by batch')).toBeInTheDocument();
    expect(calls('/api/analysis?')[0]).toContain('dut=Widget');
    expect(screen.getByText('A note')).toBeInTheDocument();
    expect(screen.getByText('PDF report')).toHaveAttribute('href', expect.stringContaining('/api/analysis/report.pdf?dut=Widget&period=90'));
});

test('a finding opens its test compared by the dimension it is about, and back returns', async () => {
    show();
    fireEvent.click(await screen.findByText('Show Rail B', { selector: 'button' }));
    expect(await screen.findByText('SN-7')).toBeInTheDocument();
    expect(window.location.search).toBe('?group_by=meta%3Abatch&suite=Power&name=Rail+B');
    expect(screen.getByText('2.12')).toBeInTheDocument();       // the value uses the test's decimals
    expect(screen.getByText('PDF report').href).toContain('name=Rail+B');
    fireEvent.click(screen.getByText('← All tests'));
    expect(await screen.findByLabelText('Find a test')).toBeInTheDocument();
});

test('sorting by Ppk puts the weakest first and tests without one last; search filters', async () => {
    show();
    const box = await screen.findByLabelText('Find a test');
    const names = () => screen.getAllByRole('button', { name: /^Show / }).filter((b) => b.closest('table')).map((b) => b.textContent);
    fireEvent.click(screen.getByRole('button', { name: /^Ppk/ }));
    expect(names()).toEqual(['Rail B', 'Rail A', 'Button']);
    fireEvent.click(screen.getByRole('button', { name: /^Ppk/ }));
    expect(names()).toEqual(['Rail A', 'Rail B', 'Button']);
    fireEvent.change(box, { target: { value: 'button' } });
    expect(names()).toEqual(['Button']);
});

test('filters with commas are sent whole and kept in the address', async () => {
    show();
    fireEvent.click(await screen.findByRole('button', { name: /^Programs/ }));
    fireEvent.click(await screen.findByLabelText('Final, long'));
    await waitFor(() => expect(calls('/api/analysis?').pop()).toContain('program=Final%2C+long'));
    expect(readView(window.location.search).program).toEqual(['Final, long']);
    expect(viewParams(readView('?station=A&station=B&period=30')).toString()).toBe('period=30&station=A&station=B');
});

test('errors are shown and a logout clears the data', async () => {
    show();
    await screen.findByText('Rail B differs by batch');
    axios.get.mockRejectedValue({ response: { status: 401, data: { error: 'Authentication required' } } });
    await act(async () => socket.handlers.tester.forEach((cb) => cb({ operator: { username: 'x', role: 'operator' } })));
    await waitFor(() => expect(screen.queryByText('Rail B differs by batch')).toBeNull());
});

test('number helpers', () => {
    expect([pct(0), pct(1), pct(0.0001), pct(0.9999), pct(0.125)]).toEqual(['0 %', '100 %', '< 0.1 %', '> 99.9 %', '12.5 %']);
    expect(ticks([3.18, 3.42])).toEqual([3.2, 3.25, 3.3, 3.35, 3.4]);
    const near = valueRange(3.29, 3.31, [{ name: 'min', value: 3.2 }, { name: 'max', value: 99 }]);
    expect(near.shown.map((l) => l.name)).toEqual(['min']);     // a limit far away does not flatten the data
});

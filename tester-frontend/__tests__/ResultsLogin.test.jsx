import '@testing-library/jest-dom';
import { act, render, screen, waitFor } from '@testing-library/react';
import axios from 'axios';
import ResultsPage from '../app/results/page';
import { ConnectionProvider } from '../app/contexts/ConnectionContext';
import { socket } from '../app/socket';

jest.mock('axios');
jest.mock('../app/socket', () => {
    const handlers = {};
    return { socket: {
        connected: true, handlers, emit: jest.fn(),
        on: jest.fn((e, cb) => { (handlers[e] = handlers[e] || new Set()).add(cb); }),
        off: jest.fn((e, cb) => handlers[e]?.delete(cb)),
    } };
});

const tester = (operator) => act(async () => socket.handlers.tester.forEach((cb) => cb({ operator })));

test('runs load after login and disappear after logout', async () => {
    axios.get.mockRejectedValue({ response: { status: 401 } });
    render(<ConnectionProvider><ResultsPage /></ConnectionProvider>);
    await waitFor(() => expect(axios.get).toHaveBeenCalledWith('/get_runs'));
    expect(screen.queryByText('SN-7')).toBeNull();

    axios.get.mockResolvedValue({ data: [{ run_id: 1, dut: 'Board', program: 'P', serial_number: 'SN-7',
        start_date: '2026-12-22 08:00:00.000000', end_date: '2026-12-22 08:01:00.000000', result: 'PASS' }] });
    await tester({ username: 'op1', role: 'operator' });
    expect(await screen.findByText('SN-7')).toBeInTheDocument();
    const calls = axios.get.mock.calls.length;
    await tester({ username: 'op1', role: 'operator' });       // same operator: no reload on every update
    expect(axios.get.mock.calls.length).toBe(calls);

    axios.get.mockRejectedValue({ response: { status: 401 } });
    await tester(null);
    await waitFor(() => expect(screen.queryByText('SN-7')).toBeNull());
});

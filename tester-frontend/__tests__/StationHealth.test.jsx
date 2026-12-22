import '@testing-library/jest-dom';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import axios from 'axios';
import HealthPanel, { formatBytes, formatUptime } from '../app/components/HealthPanel';
import DowntimePrompt from '../app/components/DowntimePrompt';

jest.mock('axios');

const snapshot = {
    station_id: 'ST-1', started_at: '2026-12-21T08:00:00+02:00', uptime_s: 3700,
    disk: { path: '/data', free_bytes: 5 * 1024 ** 3, total_bytes: 100 * 1024 ** 3, free_pct: 5.0 },
    database: { backend: 'sqlite', size_bytes: 12 * 1024 ** 2, schema: { database: 2, framework: 2, state: 'current' } },
    backup: { last_at: '' },
    exceptions: { today: 1, days: [{ day: '2026-12-21', count: 1 }, { day: '2026-12-20', count: 0 }], by_source: { run: 1 } },
    instruments: [{ instrument: 'dmm', today: 2, total: 3, last_error: 'read timeout', last_error_at: '2026-12-21T09:15:00+02:00',
        days: [{ day: '2026-12-21', count: 2 }, { day: '2026-12-20', count: 1 }] }],
    unclean_shutdown: { detected: true, previous_start: '2026-12-20T07:00:00+02:00' },
    downtime: { enabled: true, open: null },
    warnings: ['Only 5.0% disk space left on the data drive'],
};

test('formatters', () => {
    expect(formatBytes(512)).toBe('512 B');
    expect(formatBytes(5 * 1024 ** 3)).toBe('5.0 GB');
    expect(formatBytes(null)).toBe('—');
    expect(formatUptime(3700)).toBe('1 h 1 min');
    expect(formatUptime(90000)).toBe('1 d 1 h');
});

test('health panel shows tiles, warnings and per-day errors', async () => {
    axios.get.mockResolvedValue({ status: 200, data: snapshot });
    render(<HealthPanel />);
    expect(await screen.findByText('5.0 GB')).toBeInTheDocument();
    expect(screen.getByRole('status', { name: 'Health warnings' })).toHaveTextContent('Only 5.0% disk space left');
    expect(screen.getByText('Never')).toBeInTheDocument();
    expect(screen.getByText(/did not shut down normally/)).toBeInTheDocument();
    const table = screen.getByRole('table', { name: 'Errors per day' });
    expect(table).toHaveTextContent('dmm');
    expect(table).toHaveTextContent('09:15 read timeout');
    expect(table).toHaveTextContent('run: 1');
    expect(axios.get).toHaveBeenCalledWith('/api/health', expect.anything());
});

test('health panel shows the error for non-admins', async () => {
    axios.get.mockResolvedValue({ status: 403, data: { error: 'Admin access required' } });
    render(<HealthPanel />);
    expect(await screen.findByRole('alert')).toHaveTextContent('Admin access required');
});

const prompt = { trigger: 'unclean_shutdown', trigger_label: 'The tester did not shut down normally',
    since: '2026-12-20T07:00:00+02:00', until: '2026-12-21T08:00:00+02:00', detail: '', reasons: ['Power loss', 'Other'] };

test('downtime prompt is hidden without a question', () => {
    const { container } = render(<DowntimePrompt prompt={null} />);
    expect(container).toBeEmptyDOMElement();
});

test('downtime prompt saves a reason or skips', async () => {
    axios.post.mockResolvedValue({ status: 200, data: { success: true } });
    render(<DowntimePrompt prompt={prompt} />);
    expect(screen.getByText(/why was the station down/)).toBeInTheDocument();
    expect(screen.getByText('Down from 2026-12-20 07:00 to 2026-12-21 08:00.')).toBeInTheDocument();
    const save = screen.getByRole('button', { name: 'Save' });
    expect(save).toBeDisabled();
    fireEvent.change(screen.getByRole('combobox', { name: 'Downtime reason' }), { target: { value: 'Power loss' } });
    fireEvent.change(screen.getByLabelText('Downtime note'), { target: { value: 'UPS' } });
    fireEvent.click(save);
    await waitFor(() => expect(axios.post).toHaveBeenCalledWith('/api/health/downtime', { reason: 'Power loss', note: 'UPS' }, expect.anything()));
    fireEvent.click(screen.getByRole('button', { name: 'Skip' }));
    await waitFor(() => expect(axios.post).toHaveBeenLastCalledWith('/api/health/downtime', { dismiss: true, note: 'UPS' }, expect.anything()));
});

test('downtime prompt shows a server error', async () => {
    axios.post.mockResolvedValue({ status: 400, data: { error: 'no downtime question is open' } });
    render(<DowntimePrompt prompt={prompt} />);
    fireEvent.click(screen.getByRole('button', { name: 'Skip' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('no downtime question is open');
});

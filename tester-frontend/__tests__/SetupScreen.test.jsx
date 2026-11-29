import '@testing-library/jest-dom';
import { fireEvent, render, screen } from '@testing-library/react';
import SetupScreen from '../app/components/SetupScreen';
import { socket } from '../app/socket';

jest.mock('../app/socket', () => ({ socket: { emit: jest.fn(), on: jest.fn(), off: jest.fn() } }));
jest.mock('../app/components/StationConfigForm', () => (props) => (
    <div data-testid="station-form" data-show-setup-error={String(props.showSetupError)} />
));

const initFailed = {
    reason: 'init_failed',
    error: 'Tester initialization failed: ConnectionError: PSU not reachable',
    errors: [],
    detail: 'Traceback (most recent call last):\n  ...',
};
const operator = { id: 2, username: 'op', role: 'operator' };
const admin = { id: 1, username: 'admin', role: 'admin' };

beforeEach(() => socket.emit.mockClear());

test('init failure overlay shows the reason and details even before login', () => {
    render(<SetupScreen setup={initFailed} operator={null} />);

    expect(screen.getByTestId('init-failure')).toHaveTextContent('Tester initialization failed');
    expect(screen.getByTestId('init-failure')).toHaveTextContent('ConnectionError: PSU not reachable');
    expect(screen.queryByRole('button', { name: 'Retry initialization' })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Show details' }));
    expect(screen.getByTestId('init-failure-detail')).toHaveTextContent('Traceback');
});

test('operators can retry but cannot edit station settings', () => {
    render(<SetupScreen setup={initFailed} operator={operator} />);

    fireEvent.click(screen.getByRole('button', { name: 'Retry initialization' }));

    expect(socket.emit).toHaveBeenCalledWith('retry_init');
    expect(screen.getByRole('button', { name: 'Retrying…' })).toBeDisabled();
    expect(screen.queryByTestId('station-form')).not.toBeInTheDocument();
});

test('admins get the station settings form without a duplicated error', () => {
    render(<SetupScreen setup={initFailed} operator={admin} />);

    expect(screen.getByTestId('station-form')).toHaveAttribute('data-show-setup-error', 'false');
});

test('missing configuration shows the station setup screen instead', () => {
    render(<SetupScreen setup={{ reason: 'missing_config', error: 'not found', errors: [] }} operator={admin} />);

    expect(screen.queryByTestId('init-failure')).not.toBeInTheDocument();
    expect(screen.getByText('Station setup')).toBeInTheDocument();
    expect(screen.getByTestId('station-form')).toHaveAttribute('data-show-setup-error', 'true');
});

test('renders nothing when the tester is ready', () => {
    const { container } = render(<SetupScreen setup={null} operator={admin} />);
    expect(container).toBeEmptyDOMElement();
});

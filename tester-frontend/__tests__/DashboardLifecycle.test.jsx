import '@testing-library/jest-dom';
import { act, render } from '@testing-library/react';
import Home from '../app/page';
import { socket } from '../app/socket';

jest.mock('../app/socket', () => {
    const React = require('react');
    const mockedSocket = {
        emit: jest.fn(),
        on: jest.fn(),
        off: jest.fn(),
    };
    mockedSocket.emit.mockImplementation(() => mockedSocket);
    return {
        socket: mockedSocket,
        SocketContext: React.createContext(mockedSocket),
    };
});

jest.mock('../app/contexts/ConnectionContext', () => ({
    useConnection: () => ({ connected: true, connecting: false, isOnline: true }),
}));

jest.mock('../app/components/LoginDialog', () => () => null);
jest.mock('../app/components/LogModal', () => () => null);
jest.mock('../app/components/TestDialog', () => () => null);
jest.mock('../app/components/TestResultRow', () => () => null);

test('dashboard unmount does not treat the socket as an effect cleanup', () => {
    const { unmount } = render(<Home />);

    expect(socket.emit).toHaveBeenCalledWith('get_state');
    expect(() => unmount()).not.toThrow();
});
test('dashboard tolerates a partial state event without run data', () => {
    render(<Home />);
    const handleState = socket.on.mock.calls.filter(([event]) => event === 'state').at(-1)[1];

    expect(() => act(() => handleState({ tester: {}, duts: ['DUT'] }))).not.toThrow();
});

test('verification program with reference units offers a reference-unit picker', async () => {
    const { findByLabelText, getByText, queryByPlaceholderText } = render(<Home />);
    const handleState = socket.on.mock.calls.filter(([event]) => event === 'state').at(-1)[1];
    act(() => handleState({
        tester: { serial_number: 'SN-OTHER' }, duts: ['Board'],
        program: { name: 'Verify', kind: 'verification', needs_serial_number: true, test_cases: [],
            reference_units: [{ serial_number: 'GOLD-1', name: 'Golden board', description: '' }] },
    }));
    const select = await findByLabelText('Reference unit');
    expect(select).toHaveValue('');
    expect(getByText('Golden board — GOLD-1')).toBeInTheDocument();
    expect(getByText("'SN-OTHER' is not a registered reference unit.")).toBeInTheDocument();
    expect(queryByPlaceholderText('Scan or enter serial number…')).toBeNull();
});

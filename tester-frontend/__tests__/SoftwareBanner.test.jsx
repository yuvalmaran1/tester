import '@testing-library/jest-dom';
import { act, render, screen } from '@testing-library/react';
import StationLockBanner from '../app/components/StationLockBanner';
import { socket } from '../app/socket';

jest.mock('../app/socket', () => ({ socket: { on: jest.fn(), off: jest.fn(), emit: jest.fn() } }));

const sendTester = (tester) => {
    const onTester = socket.on.mock.calls.filter(([event]) => event === 'tester').at(-1)[1];
    act(() => onTester(tester));
};

test('modified software shows a red banner with the release and number of changed files', () => {
    render(<StationLockBanner />);
    sendTester({ station_lock: { status: 'locked' },
        software: { state: 'modified', version: '1.9.0', deviations: ['file modified: a.py', 'file added: b.py'] } });
    const banner = screen.getByTestId('software-modified-banner');
    expect(banner).toHaveTextContent('SOFTWARE MODIFIED — NOT THE RELEASED VERSION 1.9.0');
    expect(banner).toHaveTextContent('2 installed files changed. Runs are blocked');
    expect(screen.queryByTestId('development-build-banner')).toBeNull();
});

test('a development build shows a low-key banner and a verified release shows none', () => {
    const { container } = render(<StationLockBanner />);
    sendTester({ station_lock: { status: 'locked' }, software: { state: 'development' } });
    expect(screen.getByTestId('development-build-banner')).toHaveTextContent('DEVELOPMENT BUILD');

    sendTester({ software: { state: 'verified', version: '1.9.0' } });
    expect(container).toBeEmptyDOMElement();
});

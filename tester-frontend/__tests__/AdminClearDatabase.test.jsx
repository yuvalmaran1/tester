import '@testing-library/jest-dom';
import { act, fireEvent, render, screen } from '@testing-library/react';
import AdminPage from '../app/admin/page';
import { socket } from '../app/socket';

jest.mock('../app/socket', () => {
    const handlers = {};
    return {
        socket: {
            handlers,
            emit: jest.fn(),
            on: jest.fn((event, cb) => { handlers[event] = cb; }),
            off: jest.fn(),
        },
    };
});

const renderAsAdmin = () => {
    render(<AdminPage />);
    act(() => socket.handlers.tester({ operator: { id: 1, username: 'admin', role: 'admin' } }));
};

beforeEach(() => socket.emit.mockClear());

test('clear database requires typing the confirmation text before emitting', () => {
    renderAsAdmin();
    fireEvent.click(screen.getByRole('button', { name: 'Clear Database' }));

    expect(screen.getByRole('dialog')).toHaveTextContent('cannot be undone');
    const confirm = screen.getByRole('button', { name: 'Delete everything' });
    expect(confirm).toBeDisabled();

    fireEvent.change(screen.getByPlaceholderText('DELETE'), { target: { value: 'delete' } });
    expect(confirm).toBeDisabled();

    fireEvent.change(screen.getByPlaceholderText('DELETE'), { target: { value: 'DELETE' } });
    fireEvent.click(confirm);
    expect(socket.emit).toHaveBeenCalledWith('clear_database', { confirm: 'DELETE' });

    act(() => socket.handlers.clear_database_result({ success: true }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('deleted');
});

test('cancel closes the warning without clearing', () => {
    renderAsAdmin();
    fireEvent.click(screen.getByRole('button', { name: 'Clear Database' }));
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(socket.emit).not.toHaveBeenCalledWith('clear_database', expect.anything());
});

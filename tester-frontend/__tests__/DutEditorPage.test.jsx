import '@testing-library/jest-dom';
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import DutEditorPage from '../app/dut-editor/page';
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

const CONFIG = {
    duts: [{
        name: 'Board',
        testsuites: [{ name: 'Power', module: 'tests.power', testcases: [{ name: 'Rail', test: 'Volt', tolerance: { min: 1, max: 2 } }] }],
        programs: [{ name: 'Quick', testsuites: ['Power'] }],
    }],
};

const load = ({ running = false } = {}) => {
    render(<DutEditorPage />);
    act(() => socket.handlers.tester({ operator: { role: 'admin' }, running }));
    act(() => socket.handlers.test_catalog({ 'tests.power': { Volt: 'numeric', Check: 'passfail' } }));
    act(() => socket.handlers.dut_config({ editable: true, config: CONFIG, config_hash: 'abc', file: '/x/duts.json', json5: true }));
};

const treeItem = (name) => within(screen.getByRole('tree')).getByText(name).closest('[role="treeitem"]');

beforeEach(() => socket.emit.mockClear());

test('requests the configuration and class catalog on mount', () => {
    load();
    expect(socket.emit).toHaveBeenCalledWith('get_dut_config');
    expect(socket.emit).toHaveBeenCalledWith('get_test_catalog');
});

test('edit a test case limit, save, and apply the backend result', () => {
    load();
    fireEvent.click(treeItem('Power'));
    fireEvent.doubleClick(treeItem('Power'));
    fireEvent.click(treeItem('Rail'));

    const max = screen.getByLabelText('Max');
    fireEvent.change(max, { target: { value: '2.5' } });
    fireEvent.blur(max);
    expect(screen.getByText(/Unsaved changes/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Save & Apply' }));
    const dialog = screen.getByRole('dialog');
    expect(dialog).toHaveTextContent('Rail');
    expect(dialog).toHaveTextContent('Comments are not kept');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Save & Apply' }));

    const [, payload] = socket.emit.mock.calls.find(([e]) => e === 'save_dut_config');
    expect(payload.config_hash).toBe('abc');
    expect(payload.config.duts[0].testsuites[0].testcases[0].tolerance).toEqual({ min: 1, max: 2.5 });
    expect(payload.config.duts[0].programs[0].testsuites).toEqual(['Power']);

    act(() => socket.handlers.save_dut_config_result({ success: true, config_hash: 'def', backups: ['/x/duts.json.1.bak'] }));
    expect(screen.getByText('Saved')).toBeInTheDocument();
});

test('backend validation errors are shown on the matching tree item', () => {
    load();
    fireEvent.click(treeItem('Board'));
    const name = screen.getByLabelText('Name');
    fireEvent.change(name, { target: { value: 'Board 2' } });
    fireEvent.blur(name);
    fireEvent.click(screen.getByRole('button', { name: 'Save & Apply' }));
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Save & Apply' }));

    act(() => socket.handlers.save_dut_config_result({
        success: false, error: 'The configuration has errors',
        errors: [{ path: ['duts', 0, 'testsuites', 0, 'testcases', 0], message: "cannot import module 'tests.power'" }],
    }));
    expect(treeItem('Rail')).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByText(/cannot import module/)).toBeInTheDocument();
});

test('the editor is read-only while a run is in progress', () => {
    load({ running: true });
    expect(screen.getByRole('alert')).toHaveTextContent('run is in progress');
    expect(screen.getByRole('button', { name: 'Add' })).toBeDisabled();
});

test('non-admins see no editor', () => {
    render(<DutEditorPage />);
    act(() => socket.handlers.tester({ operator: { role: 'operator' } }));
    expect(screen.getByText('Admin access required.')).toBeInTheDocument();
    expect(screen.queryByRole('tree')).not.toBeInTheDocument();
});

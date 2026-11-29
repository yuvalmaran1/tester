import '@testing-library/jest-dom';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { JsonForms } from '@jsonforms/react';
import StationConfigForm from '../app/components/StationConfigForm';
import { socket } from '../app/socket';

jest.mock('@jsonforms/react', () => ({ JsonForms: jest.fn(() => null) }));
jest.mock('@jsonforms/material-renderers', () => ({ materialRenderers: [], materialCells: [] }));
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

const schema = {
    type: 'object',
    properties: {
        psu_address: { type: 'string', title: 'PSU address' },
        api_key: { type: 'string', format: 'password', writeOnly: true },
    },
    required: ['psu_address'],
};

const sendConfig = (overrides = {}) => act(() => socket.handlers.station_config({
    schema, values: { psu_address: '10.0.0.1', api_key: '' },
    setup_required: false, error: null, errors: [], require_admin_password: false, ...overrides,
}));

const lastFormProps = () => JsonForms.mock.calls.at(-1)[0];
const saveButton = () => screen.getByRole('button', { name: 'Save and apply' });

beforeEach(() => {
    socket.emit.mockClear();
    JsonForms.mockClear();
});

test('renders the backend schema with secret fields as password inputs and saves edited values', () => {
    render(<StationConfigForm />);
    expect(socket.emit).toHaveBeenCalledWith('get_station_config');
    sendConfig();

    const props = lastFormProps();
    expect(props.schema).toBe(schema);
    expect(props.uischema.elements).toEqual([
        { type: 'Control', scope: '#/properties/psu_address' },
        { type: 'Control', scope: '#/properties/api_key', options: { format: 'password' } },
    ]);

    act(() => props.onChange({ data: { psu_address: '10.0.0.2', api_key: '' }, errors: [] }));
    fireEvent.click(saveButton());

    expect(socket.emit).toHaveBeenCalledWith('save_station_config', {
        values: { psu_address: '10.0.0.2', api_key: '' },
    });
});

test('save is disabled while the form has validation errors', () => {
    render(<StationConfigForm />);
    sendConfig();

    act(() => lastFormProps().onChange({ data: {}, errors: [{ message: 'required' }] }));

    expect(saveButton()).toBeDisabled();
});

test('first-run setup requires a confirmed new admin password', () => {
    render(<StationConfigForm />);
    sendConfig({ setup_required: true, error: 'Station configuration file not found', require_admin_password: true });

    expect(screen.getByRole('alert')).toHaveTextContent('Station configuration file not found');
    expect(saveButton()).toBeDisabled();

    fireEvent.change(screen.getByLabelText('New admin password'), { target: { value: 'n3w-pass' } });
    fireEvent.change(screen.getByLabelText('Confirm admin password'), { target: { value: 'other' } });
    expect(saveButton()).toBeDisabled();

    fireEvent.change(screen.getByLabelText('Confirm admin password'), { target: { value: 'n3w-pass' } });
    fireEvent.click(saveButton());

    expect(socket.emit).toHaveBeenCalledWith('save_station_config', {
        values: { psu_address: '10.0.0.1', api_key: '' },
        admin_password: 'n3w-pass',
    });
});

test('shows field errors returned by the backend', () => {
    render(<StationConfigForm />);
    sendConfig();
    fireEvent.click(saveButton());

    act(() => socket.handlers.save_station_config_result({
        success: false, saved: false, error: 'Invalid station configuration',
        errors: [{ field: 'psu_address', message: 'Field required' }],
    }));

    expect(screen.getByRole('alert')).toHaveTextContent('Invalid station configuration');
    expect(screen.getByRole('alert')).toHaveTextContent('psu_address: Field required');
});

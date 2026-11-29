import { createTheme, ThemeProvider } from '@mui/material/styles';
import '@testing-library/jest-dom';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { JsonForms } from '@jsonforms/react';
import TestDialog from '../app/components/TestDialog';

jest.mock('@jsonforms/react', () => ({
    ...jest.requireActual('@jsonforms/react'),
    JsonForms: jest.fn(() => null)
}));

const base = { show: true, title: '', text: '', responses: [], progress: 0 };

const renderDialog = (dataOverrides = {}) =>
    render(
        <TestDialog
            data={{ ...base, ...dataOverrides }}
            onClose={jest.fn()}
        />
    );

// ── Content rendering ─────────────────────────────────────────────────────────

test('renders the dialog title', () => {
    renderDialog({ title: 'Scan barcode' });
    expect(screen.getByText('Scan barcode')).toBeInTheDocument();
});

test('renders the dialog description text', () => {
    renderDialog({ text: 'Place the board on the fixture and press OK.' });
    expect(
        screen.getByText('Place the board on the fixture and press OK.')
    ).toBeInTheDocument();
});

test('renders styled markdown content', () => {
    renderDialog({ markdown: '# Connect fixture\n\nUse the **red cable**.' });

    expect(screen.getByRole('heading', { name: 'Connect fixture' })).toBeInTheDocument();
    expect(screen.getByText('red cable')).toHaveStyle({ fontWeight: 'bold' });
});

test('renders markdown images from the packaged image map', () => {
    renderDialog({
        markdown: '![Fixture wiring](fixture.png)',
        markdown_images: { 'fixture.png': 'data:image/png;base64,cG5n' }
    });

    expect(screen.getByRole('img', { name: 'Fixture wiring' })).toHaveAttribute(
        'src',
        'data:image/png;base64,cG5n'
    );
});

test('applies the configured markdown image width', () => {
    renderDialog({
        markdown: '![Fixture wiring](fixture.png)',
        markdown_images: { 'fixture.png': 'data:image/png;base64,cG5n' },
        image_max_width: 82
    });

    expect(screen.getByRole('img', { name: 'Fixture wiring' })).toHaveStyle({
        maxWidth: '82%'
    });
});

test('renders controls from a horizontal UI schema', () => {
    const uischema = {
        type: 'HorizontalLayout',
        elements: [
            { type: 'Control', scope: '#/properties/connector_1' },
            { type: 'Control', scope: '#/properties/connector_2' }
        ]
    };
    renderDialog({
        schema: {
            type: 'object',
            properties: {
                connector_1: { type: 'boolean', title: '1 — JTAG' },
                connector_2: { type: 'boolean', title: '2 — Power' }
            }
        },
        uischema,
        defaults: { connector_1: false, connector_2: false }
    });

    expect(JsonForms.mock.calls.at(-1)[0]).toEqual(expect.objectContaining({
        uischema
    }));
});

test('uses high-contrast text in dark mode', () => {
    const darkTheme = createTheme({
        palette: {
            mode: 'dark',
            background: { paper: '#161b2e' },
            text: { primary: '#f1f5f9', secondary: '#cbd5e1' },
            divider: '#3d4a5f'
        }
    });

    render(
        <ThemeProvider theme={darkTheme}>
            <TestDialog
                data={{ ...base, title: 'Dark dialog', markdown: 'Readable instructions' }}
                onClose={jest.fn()}
            />
        </ThemeProvider>
    );

    expect(screen.getByText('Dark dialog')).toHaveStyle({ color: '#f1f5f9' });
    expect(screen.getByTestId('dialog-markdown')).toHaveStyle({ color: '#f1f5f9' });
});

test('renders all response buttons', () => {
    renderDialog({ responses: ['OK', 'Cancel', 'Retry'] });
    expect(screen.getByRole('button', { name: 'OK' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument();
});

// ── Button variant rules ──────────────────────────────────────────────────────
// Positive responses (OK / Yes) → MUI "contained"; everything else → "outlined"

test('"OK" button uses contained variant', () => {
    renderDialog({ responses: ['OK'] });
    expect(screen.getByRole('button', { name: 'OK' })).toHaveClass('MuiButton-contained');
});

test('"Yes" button uses contained variant', () => {
    renderDialog({ responses: ['Yes'] });
    expect(screen.getByRole('button', { name: 'Yes' })).toHaveClass('MuiButton-contained');
});

test('"Cancel" button uses outlined variant', () => {
    renderDialog({ responses: ['Cancel'] });
    expect(screen.getByRole('button', { name: 'Cancel' })).toHaveClass('MuiButton-outlined');
});

test('"No" button uses outlined variant', () => {
    renderDialog({ responses: ['No'] });
    expect(screen.getByRole('button', { name: 'No' })).toHaveClass('MuiButton-outlined');
});

// ── Progress bar ──────────────────────────────────────────────────────────────

test('progress label shows rounded percentage', () => {
    renderDialog({ progress: 66.7 });
    expect(screen.getByText('Progress: 67%')).toBeInTheDocument();
});

test('progress bar defaults to 0%', () => {
    renderDialog({});
    expect(screen.getByText('Progress: 0%')).toBeInTheDocument();
});

// ── onClose callback ──────────────────────────────────────────────────────────

test('onClose is called with {rsp} and data when a button is clicked', async () => {
    const user = userEvent.setup();
    const onClose = jest.fn();
    render(
        <TestDialog
            data={{ ...base, responses: ['OK'] }}
            onClose={onClose}
        />
    );
    await user.click(screen.getByRole('button', { name: 'OK' }));
    expect(onClose).toHaveBeenCalledWith({ rsp: 'OK' }, expect.anything());
});

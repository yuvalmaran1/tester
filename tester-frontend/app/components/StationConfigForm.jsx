'use client';
import { materialCells, materialRenderers } from '@jsonforms/material-renderers';
import { JsonForms } from '@jsonforms/react';
import { Box } from '@mui/material';
import * as React from 'react';
import { socket } from '../socket';

const UPSTREAM_DB_FIELDS = new Set([
    'upstream_pg_host',
    'upstream_pg_port',
    'upstream_pg_database',
    'upstream_pg_user',
    'upstream_pg_password',
    'upstream_sync_interval_s',
]);

export function buildUiSchema(schema, { exclude = UPSTREAM_DB_FIELDS } = {}) {
    return {
        type: 'VerticalLayout',
        elements: Object.entries(schema?.properties || {})
            .filter(([name]) => !exclude || !exclude.has(name))
            .map(([name, prop]) => ({
                type: 'Control',
                scope: `#/properties/${name}`,
                ...(prop.format === 'password' ? { options: { format: 'password' } } : {}),
            })),
    };
}

const inputStyle = {
    width: '100%', padding: '0.45rem 0.65rem',
    background: 'var(--bg-base)', border: '1px solid var(--border)',
    borderRadius: 6, color: 'var(--text-primary)', fontSize: '0.85rem',
    outline: 'none', boxSizing: 'border-box',
};

const buttonStyle = (variant, disabled) => ({
    padding: '0.5rem 1rem', border: 'none', borderRadius: 6,
    fontSize: '0.85rem', fontWeight: 600,
    background: disabled ? 'var(--border)' : variant === 'primary' ? '#6366f1' : 'var(--border)',
    color: disabled ? 'var(--text-muted)' : variant === 'primary' ? '#fff' : 'var(--text-primary)',
    cursor: disabled ? 'not-allowed' : 'pointer',
});

function ErrorBox({ title, errors }) {
    if (!title && !errors?.length) return null;
    return (
        <div role="alert" style={{
            color: '#f87171', fontSize: '0.8rem', marginBottom: '0.75rem',
            padding: '0.5rem 0.75rem', background: 'rgba(239,68,68,0.1)',
            borderRadius: 6, border: '1px solid rgba(239,68,68,0.3)',
        }}>
            {title && <div style={{ fontWeight: 600 }}>{title}</div>}
            {errors?.length > 0 && (
                <ul style={{ margin: '0.25rem 0 0', paddingLeft: '1.1rem' }}>
                    {errors.map((e, i) => (
                        <li key={i}>{e.field ? <code>{e.field}</code> : null}{e.field ? ': ' : ''}{e.message}</li>
                    ))}
                </ul>
            )}
        </div>
    );
}

/**
 * Schema-driven editor for station.json. The schema comes from the tester's
 * StationConfig Pydantic model, so every tester gets a form for its own fields.
 */
export default function StationConfigForm({ onSaved, showSetupError = true }) {
    const [config, setConfig] = React.useState(null);
    const [values, setValues] = React.useState({});
    const [clientErrors, setClientErrors] = React.useState([]);
    const [password, setPassword] = React.useState('');
    const [passwordConfirm, setPasswordConfirm] = React.useState('');
    const [pending, setPending] = React.useState(false);
    const [result, setResult] = React.useState(null);
    const onSavedRef = React.useRef(onSaved);
    onSavedRef.current = onSaved;

    React.useEffect(() => {
        const onConfig = (data) => {
            setConfig(data);
            setValues(data?.values || {});
        };
        const onResult = (data) => {
            setPending(false);
            setResult(data);
            if (data?.saved) {
                setPassword('');
                setPasswordConfirm('');
                socket.emit('get_station_config');
            }
            if (data?.success && onSavedRef.current) onSavedRef.current();
        };
        socket.on('station_config', onConfig);
        socket.on('save_station_config_result', onResult);
        socket.emit('get_station_config');
        return () => {
            socket.off('station_config', onConfig);
            socket.off('save_station_config_result', onResult);
        };
    }, []);

    const uischema = React.useMemo(() => buildUiSchema(config?.schema), [config?.schema]);

    if (!config) {
        return <div style={{ color: 'var(--text-muted)', fontSize: '0.85rem' }}>Loading station configuration…</div>;
    }

    const needsPassword = Boolean(config.require_admin_password);
    const passwordMismatch = needsPassword && password !== passwordConfirm;
    const passwordInvalid = needsPassword && (password.length < 4 || password === 'admin');
    const canSave = !pending && clientErrors.length === 0 && !passwordInvalid && !passwordMismatch;

    const handleSave = () => {
        if (!canSave) return;
        setPending(true);
        setResult(null);
        const payload = { values };
        if (needsPassword) payload.admin_password = password;
        socket.emit('save_station_config', payload);
    };

    const showLoadError = showSetupError && !result && config.setup_required;

    return (
        <div>
            {showLoadError && <ErrorBox title={config.error} errors={config.errors} />}
            {result && !result.success && <ErrorBox title={result.error} errors={result.errors} />}
            {result?.success && (
                <div role="status" style={{
                    color: '#10b981', fontSize: '0.8rem', marginBottom: '0.75rem',
                    padding: '0.5rem 0.75rem', background: 'rgba(16,185,129,0.1)', borderRadius: 6,
                }}>
                    Station configuration saved and hardware re-initialized.
                </div>
            )}

            <Box data-testid="station-config-form" sx={{
                pt: 1,
                // JSONForms vertical layouts render controls with zero vertical spacing
                '& .MuiGrid-container.MuiGrid-direction-xs-column': { rowGap: 2.5 },
            }}>
                <JsonForms
                    schema={config.schema}
                    uischema={uischema}
                    data={values}
                    renderers={materialRenderers}
                    cells={materialCells}
                    config={{ showUnfocusedDescription: true }}
                    readonly={pending}
                    onChange={({ data, errors }) => {
                        setValues(data);
                        setClientErrors(errors || []);
                    }}
                />
            </Box>

            {needsPassword && (
                <div style={{ marginTop: '1rem', padding: '0.75rem', border: '1px solid var(--border)', borderRadius: 8 }}>
                    <div style={{ color: 'var(--text-primary)', fontWeight: 600, fontSize: '0.85rem', marginBottom: 4 }}>
                        New admin password
                    </div>
                    <div style={{ color: 'var(--text-secondary)', fontSize: '0.75rem', marginBottom: '0.5rem' }}>
                        The default <code>admin</code> password must be changed before the station can be used.
                    </div>
                    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.5rem' }}>
                        <input type="password" aria-label="New admin password" placeholder="New password"
                            value={password} onChange={e => setPassword(e.target.value)} style={inputStyle} />
                        <input type="password" aria-label="Confirm admin password" placeholder="Confirm password"
                            value={passwordConfirm} onChange={e => setPasswordConfirm(e.target.value)} style={inputStyle} />
                    </div>
                    {password && passwordInvalid && (
                        <div style={{ color: '#f87171', fontSize: '0.75rem', marginTop: 4 }}>
                            At least 4 characters, and not &quot;admin&quot;.
                        </div>
                    )}
                    {passwordConfirm && passwordMismatch && (
                        <div style={{ color: '#f87171', fontSize: '0.75rem', marginTop: 4 }}>Passwords do not match.</div>
                    )}
                </div>
            )}

            <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginTop: '1rem' }}>
                <button onClick={handleSave} disabled={!canSave} style={buttonStyle('primary', !canSave)}>
                    {pending ? 'Saving…' : 'Save and apply'}
                </button>
                <button onClick={() => { setValues(config.values || {}); setResult(null); }}
                    disabled={pending} style={buttonStyle('secondary', pending)}>
                    Revert
                </button>
                {config.file && (
                    <span style={{ color: 'var(--text-muted)', fontSize: '0.7rem', marginLeft: 'auto' }}>
                        {config.file}
                    </span>
                )}
            </div>
        </div>
    );
}

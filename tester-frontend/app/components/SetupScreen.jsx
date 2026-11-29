'use client';
import * as React from 'react';
import { socket } from '../socket';
import StationConfigForm from './StationConfigForm';

const card = {
    width: '100%', maxWidth: 680, height: 'fit-content',
    background: 'var(--bg-card)', border: '1px solid var(--border)',
    borderRadius: 12, padding: '1.75rem',
};

const smallButton = (primary, disabled) => ({
    padding: '0.45rem 0.95rem', borderRadius: 6, fontSize: '0.8rem', fontWeight: 600,
    border: primary ? 'none' : '1px solid var(--border)',
    background: disabled ? 'var(--border)' : primary ? '#6366f1' : 'transparent',
    color: disabled ? 'var(--text-muted)' : primary ? '#fff' : 'var(--text-secondary)',
    cursor: disabled ? 'not-allowed' : 'pointer',
});

function InitFailure({ setup, operator }) {
    const [showDetail, setShowDetail] = React.useState(false);
    const [retrying, setRetrying] = React.useState(false);

    // A new failure (or recovery) arrives as a new setup object
    React.useEffect(() => setRetrying(false), [setup]);

    const retry = () => {
        setRetrying(true);
        socket.emit('retry_init');
    };

    return (
        <div role="alert" data-testid="init-failure" style={{
            border: '1px solid rgba(239,68,68,0.5)', background: 'rgba(239,68,68,0.08)',
            borderRadius: 8, padding: '1rem', marginBottom: '1.25rem',
        }}>
            <div style={{ color: '#ef4444', fontWeight: 700, fontSize: '1.05rem', marginBottom: '0.4rem' }}>
                ⚠ Tester initialization failed
            </div>
            <div style={{ color: 'var(--text-secondary)', fontSize: '0.8rem', marginBottom: '0.6rem' }}>
                The tester could not initialize its hardware. Tests cannot be run until this is resolved.
            </div>
            <div style={{
                fontFamily: 'monospace', fontSize: '0.8rem', color: 'var(--text-primary)',
                background: 'var(--bg-base)', borderRadius: 6, padding: '0.5rem 0.65rem',
                whiteSpace: 'pre-wrap', overflowWrap: 'anywhere',
            }}>
                {setup.error}
            </div>
            {setup.detail && (
                <>
                    <button onClick={() => setShowDetail(!showDetail)} style={{
                        background: 'none', border: 'none', color: '#818cf8', fontSize: '0.75rem',
                        cursor: 'pointer', padding: '0.4rem 0 0',
                    }}>
                        {showDetail ? 'Hide details' : 'Show details'}
                    </button>
                    {showDetail && (
                        <pre data-testid="init-failure-detail" style={{
                            fontSize: '0.7rem', color: 'var(--text-secondary)', background: 'var(--bg-base)',
                            borderRadius: 6, padding: '0.5rem 0.65rem', maxHeight: 260, overflow: 'auto',
                            margin: '0.4rem 0 0',
                        }}>
                            {setup.detail}
                        </pre>
                    )}
                </>
            )}
            {operator && (
                <div style={{ marginTop: '0.8rem' }}>
                    <button onClick={retry} disabled={retrying} style={smallButton(true, retrying)}>
                        {retrying ? 'Retrying…' : 'Retry initialization'}
                    </button>
                </div>
            )}
        </div>
    );
}

/** Full-screen overlay shown while the backend reports the tester is not ready. */
export default function SetupScreen({ setup, operator, testerName, onLogout }) {
    if (!setup) return null;

    const isAdmin = operator?.role === 'admin';
    const initFailed = setup.reason === 'init_failed';

    return (
        <div style={{
            position: 'fixed', inset: 0, zIndex: 9000,
            background: 'var(--bg-base)', overflowY: 'auto',
            display: 'flex', justifyContent: 'center', padding: '3rem 1rem',
        }}>
            <div style={card}>
                <div style={{ color: '#6366f1', fontSize: '0.7rem', textTransform: 'uppercase', letterSpacing: '0.07em' }}>
                    {testerName || 'Tester'}
                </div>
                <div style={{ color: 'var(--text-primary)', fontWeight: 700, fontSize: '1.15rem', margin: '0.25rem 0 0.75rem' }}>
                    {initFailed ? 'Tester not ready' : 'Station setup'}
                </div>

                {initFailed && <InitFailure setup={setup} operator={operator} />}

                {!initFailed && (
                    <div style={{ color: 'var(--text-secondary)', fontSize: '0.85rem', marginBottom: '1.25rem' }}>
                        This station needs to be configured before tests can run.
                        {isAdmin && ' Enter the settings for this station\u2019s hardware and save to initialize it.'}
                    </div>
                )}

                {isAdmin ? (
                    <>
                        {initFailed && (
                            <div style={{ color: 'var(--text-primary)', fontWeight: 600, fontSize: '0.9rem', marginBottom: '0.5rem' }}>
                                Station settings
                            </div>
                        )}
                        <StationConfigForm showSetupError={!initFailed} />
                    </>
                ) : operator ? (
                    <div style={{ color: 'var(--text-secondary)', fontSize: '0.85rem' }}>
                        {initFailed
                            ? 'If retrying does not help, an administrator must check the station settings.'
                            : 'An administrator must log in to complete the setup.'}
                    </div>
                ) : null}

                {operator && (
                    <div style={{ marginTop: '1.25rem', textAlign: 'right' }}>
                        <button onClick={onLogout} style={smallButton(false, false)}>Log out</button>
                    </div>
                )}
            </div>
        </div>
    );
}

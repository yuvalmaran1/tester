'use client';
import StationConfigForm from './StationConfigForm';

/** Full-screen station setup shown while the backend reports setup_required. */
export default function SetupScreen({ show, operator, testerName, onLogout }) {
    // Not logged in: the login dialog is shown on top of this screen.
    if (!show || !operator) return null;

    const isAdmin = operator.role === 'admin';

    return (
        <div style={{
            position: 'fixed', inset: 0, zIndex: 9000,
            background: 'var(--bg-base)', overflowY: 'auto',
            display: 'flex', justifyContent: 'center', padding: '3rem 1rem',
        }}>
            <div style={{
                width: '100%', maxWidth: 640, height: 'fit-content',
                background: 'var(--bg-card)', border: '1px solid var(--border)',
                borderRadius: 12, padding: '1.75rem',
            }}>
                <div style={{ color: '#6366f1', fontSize: '0.7rem', textTransform: 'uppercase', letterSpacing: '0.07em' }}>
                    {testerName || 'Tester'}
                </div>
                <div style={{ color: 'var(--text-primary)', fontWeight: 700, fontSize: '1.15rem', margin: '0.25rem 0 0.5rem' }}>
                    Station setup
                </div>
                {isAdmin ? (
                    <>
                        <div style={{ color: 'var(--text-secondary)', fontSize: '0.85rem', marginBottom: '1.25rem' }}>
                            This station needs to be configured before tests can run. Enter the settings
                            for this station&apos;s hardware and save to initialize it.
                        </div>
                        <StationConfigForm />
                    </>
                ) : (
                    <div style={{ color: 'var(--text-secondary)', fontSize: '0.85rem' }}>
                        This station is not configured yet. An administrator must log in to complete the setup.
                    </div>
                )}
                <div style={{ marginTop: '1.25rem', textAlign: 'right' }}>
                    <button onClick={onLogout} style={{
                        background: 'none', border: '1px solid var(--border)', borderRadius: 6,
                        color: 'var(--text-secondary)', padding: '0.35rem 0.8rem', fontSize: '0.75rem', cursor: 'pointer',
                    }}>
                        Log out
                    </button>
                </div>
            </div>
        </div>
    );
}

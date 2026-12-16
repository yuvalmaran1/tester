'use client';
import * as React from 'react';
import StationConfigForm from '../components/StationConfigForm';
import { socket } from '../socket';

export default function StationSettingsPage() {
    const [currentOp, setCurrentOp] = React.useState(undefined);

    React.useEffect(() => {
        const onState = (data) => setCurrentOp(data?.tester?.operator ?? null);
        const onTester = (data) => {
            if (data && 'operator' in data) setCurrentOp(data.operator ?? null);
        };
        socket.on('state', onState);
        socket.on('tester', onTester);
        socket.emit('get_state');
        return () => {
            socket.off('state', onState);
            socket.off('tester', onTester);
        };
    }, []);

    if (currentOp === undefined) return null;
    if (!currentOp || currentOp.role !== 'admin') {
        return (
            <div style={{ padding: '2rem', color: 'var(--text-secondary)', fontSize: '0.9rem' }}>
                Admin access required.
            </div>
        );
    }

    return (
        <div style={{ padding: '1.5rem', maxWidth: 820, margin: '0 auto' }}>
            <div style={{ color: 'var(--text-primary)', fontWeight: 700, fontSize: '1.1rem', marginBottom: '0.25rem' }}>
                Station Settings
            </div>
            <div style={{ color: 'var(--text-secondary)', fontSize: '0.8rem', marginBottom: '1rem' }}>
                Hardware and upstream sync settings for this station (<code>station.json</code>). Saving keeps a backup
                of the previous file, re-initializes the hardware, and is recorded in the configuration history.
            </div>
            <div style={{
                background: 'var(--bg-card)', border: '1px solid var(--border)', borderRadius: 8, padding: '1rem',
            }}>
                <StationConfigForm />
            </div>
        </div>
    );
}

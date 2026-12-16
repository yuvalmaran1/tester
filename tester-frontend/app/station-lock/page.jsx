'use client';
import * as React from 'react';
import StationLockPanel from '../components/StationLockPanel';
import { socket } from '../socket';

export default function StationLockPage() {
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
        <div style={{ padding: '1.5rem', maxWidth: 960, margin: '0 auto' }}>
            <StationLockPanel />
        </div>
    );
}

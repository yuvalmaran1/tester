'use client';
import * as React from 'react';
import { socket } from '../socket';

export default function StationLockBanner() {
    const [lock, setLock] = React.useState(null);
    const [demoMode, setDemoMode] = React.useState(false);

    React.useEffect(() => {
        const applyTester = (tester) => {
            if (!tester) return;
            if ('station_lock' in tester) {
                setLock(tester.station_lock || null);
            }
            if ('demo_mode' in tester) {
                setDemoMode(Boolean(tester.demo_mode));
            }
        };
        const onState = (data) => applyTester(data?.tester);
        const onTester = (data) => applyTester(data);

        socket.on('state', onState);
        socket.on('tester', onTester);
        return () => {
            socket.off('state', onState);
            socket.off('tester', onTester);
        };
    }, []);

    const showLock = Boolean(lock && lock.status !== 'locked');
    if (!demoMode && !showLock) return null;

    const isDrifted = lock?.status === 'drifted';
    const deviations = Array.isArray(lock?.deviations) ? lock.deviations : [];

    return (
        <div>
            {demoMode && (
                <div
                    role="alert"
                    data-testid="demo-mode-banner"
                    style={{
                        padding: '0.55rem 1.25rem',
                        borderBottom: '2px solid #dc2626',
                        background: 'rgba(220, 38, 38, 0.16)',
                        color: '#dc2626',
                        fontSize: '0.82rem',
                        lineHeight: 1.4,
                        display: 'flex',
                        flexWrap: 'wrap',
                        alignItems: 'center',
                        gap: '0.5rem',
                    }}
                >
                    <strong style={{ letterSpacing: '0.02em' }}>
                        ⚠ DEMO MODE — SIMULATED HARDWARE — NOT FOR DUT ACCEPTANCE:
                    </strong>
                    <span style={{ color: 'var(--text-primary)' }}>
                        Running with simulated hardware for development/demonstration. Reports are watermarked DEMO and invalid for acceptance.
                    </span>
                </div>
            )}
            {showLock && (
                <div
                    role="alert"
                    data-testid="station-lock-banner"
                    style={{
                        padding: '0.55rem 1.25rem',
                        borderBottom: `2px solid ${isDrifted ? '#dc2626' : '#d97706'}`,
                        background: isDrifted ? 'rgba(220, 38, 38, 0.14)' : 'rgba(217, 119, 6, 0.14)',
                        color: isDrifted ? '#dc2626' : '#b45309',
                        fontSize: '0.82rem',
                        lineHeight: 1.4,
                        display: 'flex',
                        flexWrap: 'wrap',
                        alignItems: 'center',
                        gap: '0.5rem',
                    }}
                >
                    <strong style={{ letterSpacing: '0.02em' }}>
                        {isDrifted
                            ? '⚠ CONFIGURATION DEVIATION — DO NOT ACCEPT DUT:'
                            : '⚠ STATION UNLOCKED — NOT FOR DUT ACCEPTANCE:'}
                    </strong>
                    <span style={{ color: 'var(--text-primary)' }}>
                        {isDrifted
                            ? (deviations.length > 0
                                ? deviations.join(' · ')
                                : 'Station configuration or files changed since lock.')
                            : 'An administrator must lock the station in Station Lock after configuration is verified.'}
                    </span>
                </div>
            )}
        </div>
    );
}

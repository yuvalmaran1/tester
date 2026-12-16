'use client';
import { Backdrop, CircularProgress } from '@mui/material';
import * as React from 'react';
import { useConnection } from '../contexts/ConnectionContext';

export default function BackendOfflineOverlay() {
    const { connecting, isOnline } = useConnection();

    if (isOnline) return null;

    return (
        <Backdrop
            open
            data-testid="backend-offline-overlay"
            sx={{
                color: '#fff',
                zIndex: 13000,
                backdropFilter: 'blur(6px)',
                backgroundColor: 'rgba(15, 23, 42, 0.78)',
                p: 2,
            }}
        >
            <div
                role="alert"
                style={{
                    maxWidth: 420,
                    width: '100%',
                    padding: '1.75rem 2rem',
                    borderRadius: 12,
                    textAlign: 'center',
                    backgroundColor: 'var(--bg-card)',
                    color: 'var(--text-primary)',
                    border: `2px solid ${connecting ? '#f59e0b' : '#ef4444'}`,
                    boxShadow: '0 24px 60px rgba(0, 0, 0, 0.5)',
                }}
            >
                <div style={{ display: 'flex', justifyContent: 'center', marginBottom: '1rem' }}>
                    {connecting ? (
                        <CircularProgress size={40} sx={{ color: '#f59e0b' }} />
                    ) : (
                        <div
                            style={{
                                width: 48,
                                height: 48,
                                borderRadius: '50%',
                                background: 'rgba(239, 68, 68, 0.14)',
                                border: '1px solid rgba(239, 68, 68, 0.45)',
                                display: 'flex',
                                alignItems: 'center',
                                justifyContent: 'center',
                                color: '#ef4444',
                            }}
                        >
                            <svg width="24" height="24" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                                    d="M12 9v2m0 4h.01M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z" />
                            </svg>
                        </div>
                    )}
                </div>
                <div style={{ fontWeight: 700, fontSize: '1.1rem', marginBottom: '0.4rem' }}>
                    {connecting ? 'Connecting to Tester Backend…' : 'Backend Disconnected'}
                </div>
                <div style={{ color: 'var(--text-secondary)', fontSize: '0.84rem', lineHeight: 1.5 }}>
                    {connecting
                        ? 'Establishing connection to the test station server.'
                        : 'The tester backend is not running or is unreachable. If you exited the application you can close this tab; otherwise this page will reconnect automatically once the backend is back online.'}
                </div>
            </div>
        </Backdrop>
    );
}

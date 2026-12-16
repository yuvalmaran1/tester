'use client';
import { Alert, Box, CircularProgress, Paper, Typography } from '@mui/material';
import axios from 'axios';
import { useSearchParams } from 'next/navigation';
import * as React from 'react';
import ManualControlPanel from '../components/ManualControlPanel';
import { socket } from '../socket';

function ControlsPageContent() {
    const searchParams = useSearchParams();
    const requestedDevice = searchParams.get('device');

    const [controls, setControls] = React.useState([]);
    const [running, setRunning] = React.useState(false);
    const [ready, setReady] = React.useState(true);
    const [setupError, setSetupError] = React.useState('');
    const [stateLoaded, setStateLoaded] = React.useState(false);

    const [descriptor, setDescriptor] = React.useState(null);
    const [loading, setLoading] = React.useState(false);
    const [error, setError] = React.useState('');

    React.useEffect(() => {
        const applyTester = (tester) => {
            if (!tester) return;
            if ('manual_controls' in tester) {
                setControls(Array.isArray(tester.manual_controls) ? tester.manual_controls : []);
            }
            if ('running' in tester) setRunning(Boolean(tester.running));
            if ('ready' in tester) setReady(Boolean(tester.ready));
            if ('setup_error' in tester) setSetupError(tester.setup_error || '');
            setStateLoaded(true);
        };
        const onTester = (data) => applyTester(data);
        const onState = (data) => applyTester(data?.tester);

        socket.on('tester', onTester);
        socket.on('state', onState);
        if (socket.connected) {
            socket.emit('get_state');
        }
        return () => {
            socket.off('tester', onTester);
            socket.off('state', onState);
        };
    }, []);

    const activeId = requestedDevice || controls[0]?.id || '';

    React.useEffect(() => {
        if (!activeId) {
            setDescriptor(null);
            setError('');
            return;
        }
        let cancelled = false;
        setLoading(true);
        setError('');
        axios
            .get(`/api/controls/${encodeURIComponent(activeId)}`, { validateStatus: () => true })
            .then((resp) => {
                if (cancelled) return;
                if (resp.status >= 400) {
                    setDescriptor(null);
                    setError(resp.data?.error || `Unable to load control '${activeId}' (HTTP ${resp.status})`);
                } else {
                    setDescriptor(resp.data);
                }
            })
            .catch((err) => {
                if (cancelled) return;
                setDescriptor(null);
                setError(err?.message || 'Failed to load control descriptor');
            })
            .finally(() => {
                if (!cancelled) setLoading(false);
            });
        return () => {
            cancelled = true;
        };
    }, [activeId, controls.length]);

    const disabled = running || !ready;
    const disabledReason = running
        ? 'Manual control is disabled while a test run is in progress.'
        : !ready
            ? (setupError || 'Tester is not ready for manual control.')
            : '';

    return (
        <Box sx={{ p: 2, maxWidth: 1440, mx: 'auto' }}>
            {loading && !descriptor ? (
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, py: 4 }}>
                    <CircularProgress size={22} />
                    <Typography variant="body2" color="text.secondary">
                        Loading component controls…
                    </Typography>
                </Box>
            ) : error ? (
                <Alert severity="error">{error}</Alert>
            ) : !activeId && stateLoaded ? (
                <Paper variant="outlined" sx={{ p: 4, textAlign: 'center' }}>
                    <Typography variant="h6" sx={{ fontWeight: 600, mb: 1 }}>
                        No Manual Controls Available
                    </Typography>
                    <Typography variant="body2" color="text.secondary">
                        No manual instrument controls are registered for this station, or your account does not have permission to access them.
                    </Typography>
                </Paper>
            ) : (
                <ManualControlPanel
                    descriptor={descriptor}
                    disabled={disabled}
                    disabledReason={disabledReason}
                />
            )}
        </Box>
    );
}

export default function ControlsPage() {
    return (
        <React.Suspense
            fallback={
                <Box sx={{ p: 3, display: 'flex', alignItems: 'center', gap: 1.5 }}>
                    <CircularProgress size={22} />
                    <Typography variant="body2" color="text.secondary">
                        Loading…
                    </Typography>
                </Box>
            }
        >
            <ControlsPageContent />
        </React.Suspense>
    );
}

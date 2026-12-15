'use client';
import { materialCells, materialRenderers } from '@jsonforms/material-renderers';
import { JsonForms } from '@jsonforms/react';
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import RefreshIcon from '@mui/icons-material/Refresh';
import SendIcon from '@mui/icons-material/Send';
import TerminalIcon from '@mui/icons-material/Terminal';
import {
    Alert,
    Box,
    Button,
    Card,
    CardContent,
    Chip,
    CircularProgress,
    Dialog,
    DialogActions,
    DialogContent,
    DialogContentText,
    DialogTitle,
    Divider,
    FormControlLabel,
    Grid,
    IconButton,
    Paper,
    Switch,
    Tab,
    Table,
    TableBody,
    TableCell,
    TableRow,
    Tabs,
    TextField,
    Tooltip,
    Typography,
} from '@mui/material';
import { alpha, useTheme } from '@mui/material/styles';
import axios from 'axios';
import * as React from 'react';

function formatScalar(val) {
    if (val === null || val === undefined) return '—';
    if (typeof val === 'boolean') return val ? 'TRUE' : 'FALSE';
    if (typeof val === 'number') {
        return Number.isInteger(val) ? String(val) : val.toFixed(4).replace(/\.?0+$/, '');
    }
    return String(val);
}

function ResultDisplay({ result }) {
    const theme = useTheme();
    if (result === null || result === undefined) {
        return (
            <Typography variant="caption" color="text.secondary">
                Completed (no return value)
            </Typography>
        );
    }
    if (typeof result !== 'object') {
        return (
            <Typography
                variant="body2"
                sx={{ fontFamily: 'monospace', wordBreak: 'break-word', color: 'text.primary' }}
            >
                {formatScalar(result)}
            </Typography>
        );
    }
    if (!Array.isArray(result)) {
        const entries = Object.entries(result);
        const allFlat = entries.every(([, v]) => v === null || typeof v !== 'object');
        if (entries.length > 0 && allFlat) {
            return (
                <Table size="small" sx={{ '& td': { borderColor: theme.palette.divider, py: 0.4, px: 1 } }}>
                    <TableBody>
                        {entries.map(([k, v]) => (
                            <TableRow key={k}>
                                <TableCell sx={{ color: 'text.secondary', fontSize: '0.75rem', fontWeight: 600 }}>
                                    {k}
                                </TableCell>
                                <TableCell sx={{ fontFamily: 'monospace', fontSize: '0.8rem' }}>
                                    {formatScalar(v)}
                                </TableCell>
                            </TableRow>
                        ))}
                    </TableBody>
                </Table>
            );
        }
    }
    return (
        <Box
            component="pre"
            sx={{
                m: 0,
                p: 1,
                borderRadius: 1,
                backgroundColor: alpha(theme.palette.text.primary, 0.04),
                fontSize: '0.75rem',
                fontFamily: 'monospace',
                overflowX: 'auto',
                maxHeight: 220,
            }}
        >
            {JSON.stringify(result, null, 2)}
        </Box>
    );
}

function ActionCard({ controlId, action, disabled, onAfterAction }) {
    const theme = useTheme();
    const [formData, setFormData] = React.useState(() => action.defaults || {});
    const [formErrors, setFormErrors] = React.useState([]);
    const [busy, setBusy] = React.useState(false);
    const [outcome, setOutcome] = React.useState(null);
    const [confirmOpen, setConfirmOpen] = React.useState(false);

    React.useEffect(() => {
        setFormData(action.defaults || {});
        setOutcome(null);
        setFormErrors([]);
    }, [controlId, action.name, action.defaults]);

    const runAction = async () => {
        setBusy(true);
        setOutcome(null);
        try {
            const resp = await axios.post(
                `/api/controls/${encodeURIComponent(controlId)}/actions/${encodeURIComponent(action.name)}`,
                action.has_params ? formData : {},
                { validateStatus: () => true }
            );
            const data = resp.data || {};
            setOutcome({
                success: Boolean(data.success),
                result: data.result,
                error: data.error || (resp.status >= 400 ? `HTTP ${resp.status}` : null),
                errors: data.errors || [],
                duration_ms: data.duration_ms,
            });
            if (data.success && onAfterAction) {
                onAfterAction();
            }
        } catch (err) {
            setOutcome({
                success: false,
                error: err?.message || 'Request failed',
                errors: [],
            });
        } finally {
            setBusy(false);
        }
    };

    const handleInvokeClick = () => {
        if (action.confirm) {
            setConfirmOpen(true);
        } else {
            runAction();
        }
    };

    const hasValidationErrors = action.has_params && formErrors.length > 0;

    return (
        <Card
            variant="outlined"
            sx={{
                height: '100%',
                display: 'flex',
                flexDirection: 'column',
                borderColor: action.danger ? alpha(theme.palette.error.main, 0.4) : theme.palette.divider,
            }}
        >
            <CardContent sx={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 1.5 }}>
                <Box>
                    <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 1 }}>
                        <Typography variant="subtitle1" sx={{ fontWeight: 600 }}>
                            {action.label}
                        </Typography>
                        {action.group && (
                            <Chip label={action.group} size="small" variant="outlined" sx={{ fontSize: '0.7rem' }} />
                        )}
                    </Box>
                    {action.description && (
                        <Typography variant="body2" color="text.secondary" sx={{ mt: 0.25 }}>
                            {action.description}
                        </Typography>
                    )}
                </Box>

                {action.has_params && action.schema && (
                    <Box sx={{ '& .MuiFormControl-root': { mb: 1 } }}>
                        <JsonForms
                            schema={action.schema}
                            data={formData}
                            renderers={materialRenderers}
                            cells={materialCells}
                            readonly={disabled || busy}
                            onChange={({ data, errors }) => {
                                setFormData(data || {});
                                setFormErrors(errors || []);
                            }}
                        />
                    </Box>
                )}

                <Box sx={{ mt: 'auto', display: 'flex', alignItems: 'center', gap: 1 }}>
                    <Button
                        variant="contained"
                        color={action.danger ? 'error' : 'primary'}
                        size="small"
                        disabled={disabled || busy || hasValidationErrors}
                        onClick={handleInvokeClick}
                        startIcon={busy ? <CircularProgress size={14} color="inherit" /> : <PlayArrowIcon />}
                    >
                        {busy ? 'Running…' : action.label}
                    </Button>
                    {outcome?.duration_ms !== undefined && (
                        <Typography variant="caption" color="text.secondary">
                            {outcome.duration_ms} ms
                        </Typography>
                    )}
                </Box>

                {outcome && (
                    <Box sx={{ mt: 0.5 }}>
                        {outcome.success ? (
                            <Box
                                sx={{
                                    p: 1,
                                    borderRadius: 1,
                                    border: `1px solid ${alpha(theme.palette.success.main, 0.35)}`,
                                    backgroundColor: alpha(theme.palette.success.main, 0.06),
                                }}
                            >
                                <ResultDisplay result={outcome.result} />
                            </Box>
                        ) : (
                            <Alert severity="error" sx={{ py: 0.5 }}>
                                <Typography variant="body2">{outcome.error}</Typography>
                                {outcome.errors?.length > 0 && (
                                    <Box component="ul" sx={{ m: 0, pl: 2, fontSize: '0.75rem' }}>
                                        {outcome.errors.map((e, idx) => (
                                            <li key={idx}>
                                                {e.field ? `${e.field}: ` : ''}{e.message}
                                            </li>
                                        ))}
                                    </Box>
                                )}
                            </Alert>
                        )}
                    </Box>
                )}
            </CardContent>

            <Dialog open={confirmOpen} onClose={() => setConfirmOpen(false)} maxWidth="xs" fullWidth>
                <DialogTitle>Confirm {action.label}</DialogTitle>
                <DialogContent>
                    <DialogContentText>{action.confirm}</DialogContentText>
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setConfirmOpen(false)}>Cancel</Button>
                    <Button
                        color={action.danger ? 'error' : 'primary'}
                        variant="contained"
                        onClick={() => {
                            setConfirmOpen(false);
                            runAction();
                        }}
                    >
                        Confirm
                    </Button>
                </DialogActions>
            </Dialog>
        </Card>
    );
}

function RawConsolePanel({ controlId, consoleSpec, disabled }) {
    const theme = useTheme();
    const [command, setCommand] = React.useState('');
    const [busy, setBusy] = React.useState(false);
    const [history, setHistory] = React.useState([]);
    const logRef = React.useRef(null);

    React.useEffect(() => {
        setHistory([]);
        setCommand('');
    }, [controlId]);

    React.useEffect(() => {
        if (logRef.current) {
            logRef.current.scrollTop = logRef.current.scrollHeight;
        }
    }, [history]);

    const sendCommand = async (e) => {
        e?.preventDefault();
        const trimmed = command.trim();
        if (!trimmed || disabled || busy) return;
        setBusy(true);
        try {
            const resp = await axios.post(
                `/api/controls/${encodeURIComponent(controlId)}/console`,
                { command: trimmed },
                { validateStatus: () => true }
            );
            const data = resp.data || {};
            setHistory((prev) => [
                ...prev,
                {
                    id: Date.now() + Math.random(),
                    time: new Date().toLocaleTimeString(),
                    command: trimmed,
                    success: Boolean(data.success),
                    result: data.result,
                    error: data.error || (resp.status >= 400 ? `HTTP ${resp.status}` : null),
                    duration_ms: data.duration_ms,
                },
            ]);
            setCommand('');
        } catch (err) {
            setHistory((prev) => [
                ...prev,
                {
                    id: Date.now() + Math.random(),
                    time: new Date().toLocaleTimeString(),
                    command: trimmed,
                    success: false,
                    error: err?.message || 'Request failed',
                },
            ]);
        } finally {
            setBusy(false);
        }
    };

    return (
        <Paper variant="outlined" sx={{ p: 2, mt: 3 }}>
            <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 1.5 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                    <TerminalIcon fontSize="small" color="primary" />
                    <Typography variant="subtitle1" sx={{ fontWeight: 600 }}>
                        {consoleSpec.label || 'Raw Console'}
                    </Typography>
                    {consoleSpec.description && (
                        <Typography variant="caption" color="text.secondary">
                            — {consoleSpec.description}
                        </Typography>
                    )}
                </Box>
                {history.length > 0 && (
                    <Tooltip title="Clear console history">
                        <IconButton size="small" onClick={() => setHistory([])}>
                            <DeleteOutlineIcon fontSize="small" />
                        </IconButton>
                    </Tooltip>
                )}
            </Box>

            <Box
                ref={logRef}
                sx={{
                    minHeight: 140,
                    maxHeight: 280,
                    overflowY: 'auto',
                    p: 1.5,
                    mb: 1.5,
                    borderRadius: 1,
                    fontFamily: 'monospace',
                    fontSize: '0.8rem',
                    backgroundColor: theme.palette.mode === 'dark' ? '#0d1117' : '#f8fafc',
                    border: `1px solid ${theme.palette.divider}`,
                }}
            >
                {history.length === 0 ? (
                    <Typography variant="caption" color="text.secondary" sx={{ fontFamily: 'monospace' }}>
                        No commands sent yet.
                    </Typography>
                ) : (
                    history.map((entry) => (
                        <Box key={entry.id} sx={{ mb: 1.25 }}>
                            <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 1 }}>
                                <Typography component="span" sx={{ fontFamily: 'monospace', fontSize: '0.7rem', color: 'text.secondary' }}>
                                    [{entry.time}]
                                </Typography>
                                <Typography component="span" sx={{ fontFamily: 'monospace', fontSize: '0.8rem', fontWeight: 700, color: 'primary.main' }}>
                                    &gt; {entry.command}
                                </Typography>
                                {entry.duration_ms !== undefined && (
                                    <Typography component="span" sx={{ fontFamily: 'monospace', fontSize: '0.7rem', color: 'text.secondary' }}>
                                        ({entry.duration_ms} ms)
                                    </Typography>
                                )}
                            </Box>
                            {entry.success ? (
                                <Box sx={{ pl: 2, whiteSpace: 'pre-wrap', wordBreak: 'break-word', color: 'text.primary' }}>
                                    {entry.result === null || entry.result === undefined
                                        ? '(ok)'
                                        : typeof entry.result === 'object'
                                            ? JSON.stringify(entry.result, null, 2)
                                            : String(entry.result)}
                                </Box>
                            ) : (
                                <Box sx={{ pl: 2, whiteSpace: 'pre-wrap', wordBreak: 'break-word', color: 'error.main' }}>
                                    ERROR: {entry.error}
                                </Box>
                            )}
                        </Box>
                    ))
                )}
            </Box>

            <Box component="form" onSubmit={sendCommand} sx={{ display: 'flex', gap: 1 }}>
                <TextField
                    fullWidth
                    size="small"
                    value={command}
                    onChange={(e) => setCommand(e.target.value)}
                    placeholder={consoleSpec.placeholder || 'Enter command...'}
                    disabled={disabled || busy}
                    inputProps={{ style: { fontFamily: 'monospace', fontSize: '0.85rem' } }}
                />
                <Button
                    type="submit"
                    variant="contained"
                    disabled={disabled || busy || !command.trim()}
                    endIcon={busy ? <CircularProgress size={14} color="inherit" /> : <SendIcon />}
                >
                    Send
                </Button>
            </Box>
        </Paper>
    );
}

export default function ManualControlPanel({ descriptor, disabled, disabledReason }) {
    const theme = useTheme();
    const [selectedGroup, setSelectedGroup] = React.useState('__all__');
    const [readingsData, setReadingsData] = React.useState({});
    const [readingsTimestamp, setReadingsTimestamp] = React.useState('');
    const [readingsBusy, setReadingsBusy] = React.useState(false);
    const [readingsError, setReadingsError] = React.useState('');
    const [autoPoll, setAutoPoll] = React.useState(false);

    const hasReadings = (descriptor?.readings?.length || 0) > 0;
    const groups = descriptor?.groups || [];

    React.useEffect(() => {
        setSelectedGroup('__all__');
        setReadingsData({});
        setReadingsTimestamp('');
        setReadingsError('');
        setAutoPoll(false);
    }, [descriptor?.id]);

    const fetchReadings = React.useCallback(async () => {
        if (!descriptor?.id || !hasReadings || disabled) return;
        setReadingsBusy(true);
        setReadingsError('');
        try {
            const resp = await axios.get(
                `/api/controls/${encodeURIComponent(descriptor.id)}/readings`,
                { validateStatus: () => true }
            );
            if (resp.status >= 400) {
                setReadingsError(resp.data?.error || `HTTP ${resp.status}`);
            } else {
                setReadingsData(resp.data?.readings || {});
                setReadingsTimestamp(resp.data?.timestamp || '');
            }
        } catch (err) {
            setReadingsError(err?.message || 'Failed to read telemetry');
        } finally {
            setReadingsBusy(false);
        }
    }, [descriptor?.id, hasReadings, disabled]);

    React.useEffect(() => {
        if (!autoPoll || disabled || !hasReadings) return undefined;
        const intervalMs = Math.max(500, Math.round((descriptor?.poll_interval_s || 2) * 1000));
        fetchReadings();
        const timer = setInterval(() => {
            if (typeof document !== 'undefined' && document.hidden) return;
            fetchReadings();
        }, intervalMs);
        return () => clearInterval(timer);
    }, [autoPoll, disabled, hasReadings, descriptor?.poll_interval_s, fetchReadings]);

    if (!descriptor) return null;

    const visibleReadings = selectedGroup === '__all__'
        ? descriptor.readings
        : descriptor.readings.filter((r) => r.group === selectedGroup);

    const visibleActions = selectedGroup === '__all__'
        ? descriptor.actions
        : descriptor.actions.filter((a) => a.group === selectedGroup);

    return (
        <Box>
            {/* Header */}
            <Box sx={{ mb: 2.5 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
                    <Typography variant="h5" sx={{ fontWeight: 700 }}>
                        {descriptor.name}
                    </Typography>
                    <Chip label={descriptor.id} size="small" variant="outlined" sx={{ fontFamily: 'monospace' }} />
                    {descriptor.admin_only && (
                        <Chip label="Admin" size="small" color="primary" variant="outlined" />
                    )}
                </Box>
                {descriptor.description && (
                    <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
                        {descriptor.description}
                    </Typography>
                )}
            </Box>

            {disabled && disabledReason && (
                <Alert severity="warning" sx={{ mb: 2.5 }}>
                    {disabledReason}
                </Alert>
            )}

            {/* Group filter tabs */}
            {groups.length > 1 && (
                <Box sx={{ borderBottom: `1px solid ${theme.palette.divider}`, mb: 2.5 }}>
                    <Tabs
                        value={selectedGroup}
                        onChange={(_, val) => setSelectedGroup(val)}
                        variant="scrollable"
                        scrollButtons="auto"
                    >
                        <Tab label="All" value="__all__" />
                        {groups.map((g) => (
                            <Tab key={g} label={g} value={g} />
                        ))}
                    </Tabs>
                </Box>
            )}

            {/* Readings */}
            {visibleReadings.length > 0 && (
                <Paper variant="outlined" sx={{ p: 2, mb: 3 }}>
                    <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 1, mb: 1.5 }}>
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
                            <Typography variant="subtitle1" sx={{ fontWeight: 600 }}>
                                Live Readings
                            </Typography>
                            {readingsTimestamp && (
                                <Typography variant="caption" color="text.secondary">
                                    Updated {readingsTimestamp}
                                </Typography>
                            )}
                        </Box>
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
                            <FormControlLabel
                                control={
                                    <Switch
                                        size="small"
                                        checked={autoPoll}
                                        disabled={disabled}
                                        onChange={(e) => setAutoPoll(e.target.checked)}
                                    />
                                }
                                label={
                                    <Typography variant="caption" color="text.secondary">
                                        Auto-refresh ({descriptor.poll_interval_s || 2}s)
                                    </Typography>
                                }
                            />
                            <Button
                                size="small"
                                variant="outlined"
                                disabled={disabled || readingsBusy}
                                onClick={fetchReadings}
                                startIcon={readingsBusy ? <CircularProgress size={14} /> : <RefreshIcon />}
                            >
                                Refresh
                            </Button>
                        </Box>
                    </Box>

                    {readingsError && (
                        <Alert severity="error" sx={{ mb: 1.5 }}>
                            {readingsError}
                        </Alert>
                    )}

                    <Grid container spacing={1.5}>
                        {visibleReadings.map((r) => {
                            const entry = readingsData[r.name];
                            return (
                                <Grid item xs={12} sm={6} md={4} lg={3} key={r.name}>
                                    <Box
                                        sx={{
                                            p: 1.5,
                                            borderRadius: 1.5,
                                            border: `1px solid ${entry && !entry.ok ? theme.palette.error.main : theme.palette.divider}`,
                                            backgroundColor: alpha(theme.palette.primary.main, 0.03),
                                            height: '100%',
                                        }}
                                    >
                                        <Typography variant="caption" color="text.secondary" sx={{ display: 'block', fontWeight: 600 }}>
                                            {r.label}
                                        </Typography>
                                        {!entry ? (
                                            <Typography variant="h6" color="text.disabled" sx={{ fontFamily: 'monospace', mt: 0.5 }}>
                                                —
                                            </Typography>
                                        ) : entry.ok ? (
                                            <Typography variant="h6" sx={{ fontFamily: 'monospace', fontWeight: 700, mt: 0.5, wordBreak: 'break-word' }}>
                                                {formatScalar(entry.value)}
                                                {r.unit ? (
                                                    <Typography component="span" variant="body2" color="text.secondary" sx={{ ml: 0.5 }}>
                                                        {r.unit}
                                                    </Typography>
                                                ) : null}
                                            </Typography>
                                        ) : (
                                            <Typography variant="caption" color="error.main" sx={{ display: 'block', mt: 0.5 }}>
                                                {entry.error || 'Read failed'}
                                            </Typography>
                                        )}
                                    </Box>
                                </Grid>
                            );
                        })}
                    </Grid>
                </Paper>
            )}

            {/* Actions */}
            {visibleActions.length > 0 && (
                <Box>
                    <Typography variant="subtitle1" sx={{ fontWeight: 600, mb: 1.5 }}>
                        Actions
                    </Typography>
                    <Grid container spacing={2}>
                        {visibleActions.map((action) => (
                            <Grid item xs={12} md={6} key={action.name}>
                                <ActionCard
                                    controlId={descriptor.id}
                                    action={action}
                                    disabled={disabled}
                                    onAfterAction={hasReadings ? fetchReadings : undefined}
                                />
                            </Grid>
                        ))}
                    </Grid>
                </Box>
            )}

            {/* Raw Console */}
            {descriptor.console && (
                <>
                    <Divider sx={{ mt: 3, display: 'none' }} />
                    <RawConsolePanel
                        controlId={descriptor.id}
                        consoleSpec={descriptor.console}
                        disabled={disabled}
                    />
                </>
            )}
        </Box>
    );
}

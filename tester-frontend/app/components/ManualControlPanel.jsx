'use client';
import { materialCells, materialRenderers } from '@jsonforms/material-renderers';
import { JsonForms } from '@jsonforms/react';
import ClearIcon from '@mui/icons-material/Clear';
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import RefreshIcon from '@mui/icons-material/Refresh';
import SearchIcon from '@mui/icons-material/Search';
import SendIcon from '@mui/icons-material/Send';
import TerminalIcon from '@mui/icons-material/Terminal';
import {
    Alert,
    Box,
    Button,
    Chip,
    CircularProgress,
    Collapse,
    Dialog,
    DialogActions,
    DialogContent,
    DialogContentText,
    DialogTitle,
    FormControlLabel,
    Grid,
    IconButton,
    InputAdornment,
    Paper,
    Switch,
    Tab,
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

function statusDotColor(entry, theme) {
    if (!entry) return theme.palette.text.disabled;
    if (!entry.ok) return theme.palette.error.main;
    const v = entry.value;
    if (v === true || v === 'connected' || v === 'on' || v === 'OK') return theme.palette.success.main;
    if (v === false || v === 'disconnected' || v === 'off') return theme.palette.warning.main;
    return theme.palette.primary.main;
}

function ResultDisplay({ result }) {
    const theme = useTheme();
    if (result === null || result === undefined) {
        return (
            <Typography variant="caption" color="text.secondary" sx={{ fontFamily: 'monospace' }}>
                OK
            </Typography>
        );
    }
    if (typeof result !== 'object') {
        return (
            <Typography
                variant="caption"
                sx={{
                    fontFamily: 'monospace',
                    fontWeight: 600,
                    fontVariantNumeric: 'tabular-nums',
                    wordBreak: 'break-word',
                    color: 'text.primary',
                }}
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
                <Box
                    sx={{
                        display: 'grid',
                        gridTemplateColumns: entries.length <= 2 ? 'repeat(auto-fit, minmax(90px, 1fr))' : 'repeat(2, minmax(0, 1fr))',
                        gap: 0.5,
                    }}
                >
                    {entries.map(([k, v]) => (
                        <Box
                            key={k}
                            sx={{
                                display: 'flex',
                                alignItems: 'baseline',
                                justifyContent: 'space-between',
                                gap: 0.75,
                                px: 0.75,
                                py: 0.25,
                                borderRadius: 0.75,
                                backgroundColor: alpha(theme.palette.text.primary, 0.035),
                                minWidth: 0,
                            }}
                        >
                            <Typography
                                variant="caption"
                                sx={{
                                    color: 'text.secondary',
                                    fontSize: '0.68rem',
                                    fontWeight: 600,
                                    overflow: 'hidden',
                                    textOverflow: 'ellipsis',
                                    whiteSpace: 'nowrap',
                                }}
                                title={k}
                            >
                                {k}
                            </Typography>
                            <Typography
                                variant="caption"
                                sx={{
                                    fontFamily: 'monospace',
                                    fontSize: '0.73rem',
                                    fontWeight: 600,
                                    fontVariantNumeric: 'tabular-nums',
                                    color: 'text.primary',
                                    whiteSpace: 'nowrap',
                                }}
                            >
                                {formatScalar(v)}
                            </Typography>
                        </Box>
                    ))}
                </Box>
            );
        }
    }
    return (
        <Box
            component="pre"
            sx={{
                m: 0,
                p: 0.75,
                borderRadius: 0.75,
                backgroundColor: alpha(theme.palette.text.primary, 0.04),
                fontSize: '0.7rem',
                fontFamily: 'monospace',
                overflowX: 'auto',
                maxHeight: 160,
            }}
        >
            {JSON.stringify(result, null, 2)}
        </Box>
    );
}

const COMPACT_JSONFORMS_SX = {
    '& .MuiGrid-container': { rowGap: '6px' },
    '& .MuiFormControl-root': { mb: 0.25, mt: 0 },
    '& .MuiInputBase-root': { fontSize: '0.8rem' },
    '& .MuiInputBase-input': { py: '5px', px: '8px' },
    '& .MuiInputLabel-root': { fontSize: '0.78rem' },
    '& .MuiFormHelperText-root': { fontSize: '0.68rem', mt: 0.25, mx: 0 },
    '& .MuiFormControlLabel-root': { ml: 0, mr: 0, my: 0 },
    '& .MuiFormControlLabel-label': { fontSize: '0.8rem' },
    '& .MuiCheckbox-root': { p: 0.5 },
    '& .MuiSelect-select': { py: '5px !important' },
};

function ActionCard({ controlId, action, disabled, showGroup, onAfterAction }) {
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
    const accentColor = outcome
        ? outcome.success
            ? theme.palette.success.main
            : theme.palette.error.main
        : action.danger
            ? theme.palette.error.main
            : theme.palette.divider;

    return (
        <Paper
            variant="outlined"
            sx={{
                height: '100%',
                display: 'flex',
                flexDirection: 'column',
                p: 1.25,
                gap: 0.75,
                borderRadius: 1.25,
                borderColor: action.danger ? alpha(theme.palette.error.main, 0.35) : theme.palette.divider,
                borderLeft: `3px solid ${accentColor}`,
                transition: 'border-color 120ms ease, background-color 120ms ease',
                '&:hover': {
                    borderColor: action.danger
                        ? alpha(theme.palette.error.main, 0.6)
                        : alpha(theme.palette.primary.main, 0.45),
                    borderLeftColor: outcome
                        ? accentColor
                        : action.danger
                            ? theme.palette.error.main
                            : theme.palette.primary.main,
                },
            }}
        >
            {/* Compact header row — parameterless actions put Run button inline */}
            <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 1 }}>
                <Box sx={{ minWidth: 0, flex: 1 }}>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, flexWrap: 'wrap' }}>
                        <Typography
                            variant="body2"
                            sx={{
                                fontWeight: 650,
                                fontSize: '0.84rem',
                                lineHeight: 1.25,
                                color: 'text.primary',
                            }}
                        >
                            {action.label}
                        </Typography>
                        {showGroup && action.group && (
                            <Chip
                                label={action.group}
                                size="small"
                                variant="outlined"
                                sx={{ height: 18, fontSize: '0.65rem', '& .MuiChip-label': { px: 0.75 } }}
                            />
                        )}
                    </Box>
                    {action.description && (
                        <Typography
                            variant="caption"
                            color="text.secondary"
                            sx={{
                                display: 'block',
                                fontSize: '0.7rem',
                                lineHeight: 1.3,
                                mt: 0.15,
                            }}
                        >
                            {action.description}
                        </Typography>
                    )}
                </Box>

                {!action.has_params && (
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, flexShrink: 0 }}>
                        {outcome?.duration_ms !== undefined && (
                            <Typography
                                variant="caption"
                                color="text.secondary"
                                sx={{ fontFamily: 'monospace', fontSize: '0.68rem', fontVariantNumeric: 'tabular-nums' }}
                            >
                                {outcome.duration_ms}ms
                            </Typography>
                        )}
                        <Button
                            variant={action.danger ? 'outlined' : 'contained'}
                            color={action.danger ? 'error' : 'primary'}
                            size="small"
                            disabled={disabled || busy}
                            onClick={handleInvokeClick}
                            startIcon={busy ? <CircularProgress size={12} color="inherit" /> : <PlayArrowIcon sx={{ fontSize: '15px !important' }} />}
                            sx={{
                                minWidth: 0,
                                px: 1.1,
                                py: 0.3,
                                fontSize: '0.74rem',
                                fontWeight: 600,
                                textTransform: 'none',
                                borderRadius: 1,
                                boxShadow: 'none',
                            }}
                        >
                            {busy ? '…' : 'Run'}
                        </Button>
                    </Box>
                )}
            </Box>

            {/* Compact parameter form */}
            {action.has_params && action.schema && (
                <Box sx={COMPACT_JSONFORMS_SX}>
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

            {/* Footer Run bar for parameterized actions */}
            {action.has_params && (
                <Box sx={{ mt: 'auto', pt: 0.25, display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 1 }}>
                    <Button
                        variant={action.danger ? 'outlined' : 'contained'}
                        color={action.danger ? 'error' : 'primary'}
                        size="small"
                        disabled={disabled || busy || hasValidationErrors}
                        onClick={handleInvokeClick}
                        startIcon={busy ? <CircularProgress size={12} color="inherit" /> : <PlayArrowIcon sx={{ fontSize: '15px !important' }} />}
                        sx={{
                            px: 1.25,
                            py: 0.3,
                            fontSize: '0.74rem',
                            fontWeight: 600,
                            textTransform: 'none',
                            borderRadius: 1,
                            boxShadow: 'none',
                        }}
                    >
                        {busy ? 'Running…' : 'Run'}
                    </Button>
                    {outcome?.duration_ms !== undefined && (
                        <Typography
                            variant="caption"
                            color="text.secondary"
                            sx={{ fontFamily: 'monospace', fontSize: '0.68rem', fontVariantNumeric: 'tabular-nums' }}
                        >
                            {outcome.duration_ms} ms
                        </Typography>
                    )}
                </Box>
            )}

            {/* Compact inline outcome */}
            {outcome && (
                <Box sx={{ position: 'relative' }}>
                    {outcome.success ? (
                        <Box
                            sx={{
                                p: 0.75,
                                pr: 3,
                                borderRadius: 1,
                                border: `1px solid ${alpha(theme.palette.success.main, 0.3)}`,
                                backgroundColor: alpha(theme.palette.success.main, 0.05),
                            }}
                        >
                            <ResultDisplay result={outcome.result} />
                            <IconButton
                                size="small"
                                onClick={() => setOutcome(null)}
                                aria-label="Clear result"
                                sx={{ position: 'absolute', top: 2, right: 2, p: 0.25 }}
                            >
                                <ClearIcon sx={{ fontSize: 13 }} />
                            </IconButton>
                        </Box>
                    ) : (
                        <Alert
                            severity="error"
                            onClose={() => setOutcome(null)}
                            sx={{ py: 0.25, px: 1, fontSize: '0.74rem', '& .MuiAlert-message': { py: 0.25 } }}
                        >
                            <Typography variant="caption" sx={{ fontWeight: 600, display: 'block' }}>
                                {outcome.error}
                            </Typography>
                            {outcome.errors?.length > 0 && (
                                <Box component="ul" sx={{ m: 0, pl: 1.5, fontSize: '0.7rem' }}>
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
        </Paper>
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
        <Paper
            variant="outlined"
            sx={{
                p: 1.25,
                mb: 1.5,
                borderRadius: 1.25,
                backgroundColor: theme.palette.mode === 'dark' ? '#0b0f14' : '#0f172a',
                color: '#e2e8f0',
                borderColor: alpha('#94a3b8', 0.25),
            }}
        >
            <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 0.75 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75 }}>
                    <TerminalIcon sx={{ fontSize: 16, color: '#38bdf8' }} />
                    <Typography variant="caption" sx={{ fontWeight: 700, letterSpacing: '0.03em', color: '#f1f5f9' }}>
                        {consoleSpec.label || 'Raw Console'}
                    </Typography>
                    {consoleSpec.description && (
                        <Typography variant="caption" sx={{ color: '#94a3b8' }}>
                            — {consoleSpec.description}
                        </Typography>
                    )}
                </Box>
                {history.length > 0 && (
                    <Tooltip title="Clear console">
                        <IconButton size="small" onClick={() => setHistory([])} sx={{ color: '#94a3b8', p: 0.25 }}>
                            <DeleteOutlineIcon sx={{ fontSize: 15 }} />
                        </IconButton>
                    </Tooltip>
                )}
            </Box>

            <Box
                ref={logRef}
                sx={{
                    minHeight: 72,
                    maxHeight: 180,
                    overflowY: 'auto',
                    px: 1,
                    py: 0.75,
                    mb: 1,
                    borderRadius: 1,
                    fontFamily: 'monospace',
                    fontSize: '0.76rem',
                    backgroundColor: 'rgba(2, 6, 23, 0.55)',
                    border: '1px solid rgba(148, 163, 184, 0.16)',
                }}
            >
                {history.length === 0 ? (
                    <Typography variant="caption" sx={{ fontFamily: 'monospace', color: '#64748b' }}>
                        Ready. Type a command below and press Enter.
                    </Typography>
                ) : (
                    history.map((entry) => (
                        <Box key={entry.id} sx={{ mb: 0.75 }}>
                            <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 0.75 }}>
                                <Typography component="span" sx={{ fontFamily: 'monospace', fontSize: '0.68rem', color: '#64748b' }}>
                                    {entry.time}
                                </Typography>
                                <Typography component="span" sx={{ fontFamily: 'monospace', fontSize: '0.76rem', fontWeight: 700, color: '#38bdf8' }}>
                                    &gt; {entry.command}
                                </Typography>
                                {entry.duration_ms !== undefined && (
                                    <Typography component="span" sx={{ fontFamily: 'monospace', fontSize: '0.68rem', color: '#64748b' }}>
                                        ({entry.duration_ms}ms)
                                    </Typography>
                                )}
                            </Box>
                            {entry.success ? (
                                <Box sx={{ pl: 1.5, whiteSpace: 'pre-wrap', wordBreak: 'break-word', color: '#e2e8f0' }}>
                                    {entry.result === null || entry.result === undefined
                                        ? '(ok)'
                                        : typeof entry.result === 'object'
                                            ? JSON.stringify(entry.result, null, 2)
                                            : String(entry.result)}
                                </Box>
                            ) : (
                                <Box sx={{ pl: 1.5, whiteSpace: 'pre-wrap', wordBreak: 'break-word', color: '#f87171' }}>
                                    ERROR: {entry.error}
                                </Box>
                            )}
                        </Box>
                    ))
                )}
            </Box>

            <Box component="form" onSubmit={sendCommand} sx={{ display: 'flex', gap: 0.75 }}>
                <TextField
                    fullWidth
                    size="small"
                    value={command}
                    onChange={(e) => setCommand(e.target.value)}
                    placeholder={consoleSpec.placeholder || 'Enter command...'}
                    disabled={disabled || busy}
                    sx={{
                        '& .MuiOutlinedInput-root': {
                            backgroundColor: 'rgba(15, 23, 42, 0.85)',
                            color: '#f8fafc',
                            fontFamily: 'monospace',
                            fontSize: '0.8rem',
                            '& fieldset': { borderColor: 'rgba(148, 163, 184, 0.3)' },
                            '&:hover fieldset': { borderColor: '#38bdf8' },
                        },
                        '& .MuiInputBase-input': { py: 0.6 },
                    }}
                />
                <Button
                    type="submit"
                    size="small"
                    variant="contained"
                    disabled={disabled || busy || !command.trim()}
                    endIcon={busy ? <CircularProgress size={12} color="inherit" /> : <SendIcon sx={{ fontSize: '14px !important' }} />}
                    sx={{ px: 1.5, textTransform: 'none', fontWeight: 600, boxShadow: 'none' }}
                >
                    Send
                </Button>
            </Box>
        </Paper>
    );
}

export default function ManualControlPanel({ descriptor, disabled, disabledReason, embedded = false }) {
    const theme = useTheme();
    const groups = React.useMemo(() => descriptor?.groups || [], [descriptor]);
    const actions = React.useMemo(() => descriptor?.actions || [], [descriptor]);
    const readings = React.useMemo(() => descriptor?.readings || [], [descriptor]);
    const hasReadings = readings.length > 0;

    const defaultGroup = groups.length > 1 ? groups[0] : '__all__';
    const [selectedGroup, setSelectedGroup] = React.useState(defaultGroup);
    const [searchQuery, setSearchQuery] = React.useState('');
    const [consoleOpen, setConsoleOpen] = React.useState(() => actions.length <= 10);
    const [readingsData, setReadingsData] = React.useState({});
    const [readingsTimestamp, setReadingsTimestamp] = React.useState('');
    const [readingsBusy, setReadingsBusy] = React.useState(false);
    const [readingsError, setReadingsError] = React.useState('');
    const [autoPoll, setAutoPoll] = React.useState(false);

    React.useEffect(() => {
        setSelectedGroup(groups.length > 1 ? groups[0] : '__all__');
        setSearchQuery('');
        setConsoleOpen(actions.length <= 10);
        setReadingsData({});
        setReadingsTimestamp('');
        setReadingsError('');
        setAutoPoll(false);
    }, [descriptor?.id, groups, actions.length]);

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

    const normalizedSearch = searchQuery.trim().toLowerCase();
    const isSearching = normalizedSearch.length > 0;

    const groupCounts = React.useMemo(() => {
        const counts = {};
        for (const a of actions) {
            if (a.group) counts[a.group] = (counts[a.group] || 0) + 1;
        }
        return counts;
    }, [actions]);

    const visibleActions = React.useMemo(() => {
        if (isSearching) {
            return actions.filter((a) =>
                [a.label, a.name, a.description, a.group]
                    .filter(Boolean)
                    .some((s) => s.toLowerCase().includes(normalizedSearch))
            );
        }
        if (selectedGroup === '__all__') return actions;
        return actions.filter((a) => a.group === selectedGroup);
    }, [actions, isSearching, normalizedSearch, selectedGroup]);

    if (!descriptor) return null;

    return (
        <Box>
            {/* Compact Instrument Header + Live Readings Strip */}
            <Paper
                variant="outlined"
                sx={{
                    px: 1.5,
                    py: 1.1,
                    mb: 1.5,
                    borderRadius: 1.5,
                    backgroundColor: alpha(theme.palette.primary.main, 0.025),
                }}
            >
                <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 1 }}>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', minWidth: 0 }}>
                        <Typography variant={embedded ? 'subtitle1' : 'h6'} sx={{ fontWeight: 700, lineHeight: 1.2 }}>
                            {descriptor.name}
                        </Typography>
                        <Chip
                            label={descriptor.id}
                            size="small"
                            variant="outlined"
                            sx={{ height: 20, fontFamily: 'monospace', fontSize: '0.7rem' }}
                        />
                        {!embedded && descriptor.admin_only && (
                            <Chip label="Admin" size="small" color="primary" variant="outlined" sx={{ height: 20, fontSize: '0.68rem' }} />
                        )}
                        {descriptor.description && (
                            <Typography variant="caption" color="text.secondary" sx={{ display: { xs: 'none', md: 'inline' } }}>
                                {descriptor.description}
                            </Typography>
                        )}
                    </Box>

                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                        {hasReadings && (
                            <>
                                <FormControlLabel
                                    sx={{ m: 0 }}
                                    control={
                                        <Switch
                                            size="small"
                                            checked={autoPoll}
                                            disabled={disabled}
                                            onChange={(e) => setAutoPoll(e.target.checked)}
                                        />
                                    }
                                    label={
                                        <Typography variant="caption" color="text.secondary" sx={{ fontSize: '0.72rem' }}>
                                            Auto ({descriptor.poll_interval_s || 2}s)
                                        </Typography>
                                    }
                                />
                                <Tooltip title={readingsTimestamp ? `Refresh readings (last ${readingsTimestamp})` : 'Refresh readings'}>
                                    <span>
                                        <Button
                                            size="small"
                                            variant="outlined"
                                            disabled={disabled || readingsBusy}
                                            onClick={fetchReadings}
                                            startIcon={readingsBusy ? <CircularProgress size={12} /> : <RefreshIcon sx={{ fontSize: '15px !important' }} />}
                                            sx={{ py: 0.25, px: 1, fontSize: '0.74rem', textTransform: 'none', minWidth: 0 }}
                                        >
                                            Read
                                        </Button>
                                    </span>
                                </Tooltip>
                            </>
                        )}
                        {descriptor.console && (
                            <Button
                                size="small"
                                variant={consoleOpen ? 'contained' : 'outlined'}
                                onClick={() => setConsoleOpen((o) => !o)}
                                startIcon={<TerminalIcon sx={{ fontSize: '15px !important' }} />}
                                sx={{
                                    py: 0.25,
                                    px: 1.1,
                                    fontSize: '0.74rem',
                                    textTransform: 'none',
                                    fontWeight: 600,
                                    boxShadow: 'none',
                                }}
                            >
                                Console
                            </Button>
                        )}
                    </Box>
                </Box>

                {/* Inline compact telemetry strip */}
                {hasReadings && (
                    <Box sx={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 1, mt: 1, pt: 1, borderTop: `1px solid ${theme.palette.divider}` }}>
                        {readings.map((r) => {
                            const entry = readingsData[r.name];
                            const dotColor = statusDotColor(entry, theme);
                            return (
                                <Box
                                    key={r.name}
                                    sx={{
                                        display: 'inline-flex',
                                        alignItems: 'center',
                                        gap: 0.75,
                                        px: 1,
                                        py: 0.35,
                                        borderRadius: 1,
                                        border: `1px solid ${entry && !entry.ok ? theme.palette.error.main : theme.palette.divider}`,
                                        backgroundColor: theme.palette.background.paper,
                                    }}
                                >
                                    <Box sx={{ width: 7, height: 7, borderRadius: '50%', backgroundColor: dotColor, flexShrink: 0 }} />
                                    <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 600, fontSize: '0.72rem' }}>
                                        {r.label}
                                    </Typography>
                                    <Typography
                                        variant="caption"
                                        sx={{
                                            fontFamily: 'monospace',
                                            fontWeight: 700,
                                            fontSize: '0.78rem',
                                            fontVariantNumeric: 'tabular-nums',
                                            color: !entry ? 'text.disabled' : entry.ok ? 'text.primary' : 'error.main',
                                        }}
                                    >
                                        {!entry ? '—' : entry.ok ? `${formatScalar(entry.value)}${r.unit ? ` ${r.unit}` : ''}` : (entry.error || 'ERR')}
                                    </Typography>
                                </Box>
                            );
                        })}
                        {readingsError && (
                            <Typography variant="caption" color="error.main" sx={{ fontWeight: 600 }}>
                                {readingsError}
                            </Typography>
                        )}
                    </Box>
                )}
            </Paper>

            {disabled && disabledReason && (
                <Alert severity="warning" sx={{ mb: 1.5, py: 0.5 }}>
                    {disabledReason}
                </Alert>
            )}

            {/* Collapsible Raw Console right at the top — zero scrolling */}
            {descriptor.console && (
                <Collapse in={consoleOpen} unmountOnExit={false}>
                    <RawConsolePanel
                        controlId={descriptor.id}
                        consoleSpec={descriptor.console}
                        disabled={disabled}
                    />
                </Collapse>
            )}

            {/* Group Tabs + Search Bar */}
            {(groups.length > 1 || actions.length > 6) && (
                <Box
                    sx={{
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        flexWrap: 'wrap',
                        gap: 1,
                        mb: 1.25,
                        borderBottom: `1px solid ${theme.palette.divider}`,
                        pb: 0.5,
                    }}
                >
                    {groups.length > 1 ? (
                        <Tabs
                            value={isSearching ? false : selectedGroup}
                            onChange={(_, val) => {
                                setSearchQuery('');
                                setSelectedGroup(val);
                            }}
                            variant="scrollable"
                            scrollButtons="auto"
                            sx={{
                                minHeight: 32,
                                '& .MuiTab-root': {
                                    minHeight: 32,
                                    py: 0.4,
                                    px: 1.25,
                                    fontSize: '0.78rem',
                                    fontWeight: 600,
                                    textTransform: 'none',
                                },
                            }}
                        >
                            {groups.map((g) => (
                                <Tab key={g} label={`${g} (${groupCounts[g] || 0})`} value={g} />
                            ))}
                            <Tab label={`All (${actions.length})`} value="__all__" />
                        </Tabs>
                    ) : (
                        <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.05em' }}>
                            Actions ({actions.length})
                        </Typography>
                    )}

                    {actions.length > 6 && (
                        <TextField
                            size="small"
                            value={searchQuery}
                            onChange={(e) => setSearchQuery(e.target.value)}
                            placeholder="Filter actions…"
                            sx={{
                                width: { xs: '100%', sm: 210 },
                                '& .MuiInputBase-root': { fontSize: '0.78rem' },
                                '& .MuiInputBase-input': { py: 0.45 },
                            }}
                            InputProps={{
                                startAdornment: (
                                    <InputAdornment position="start">
                                        <SearchIcon sx={{ fontSize: 16, color: 'text.secondary' }} />
                                    </InputAdornment>
                                ),
                                endAdornment: searchQuery ? (
                                    <InputAdornment position="end">
                                        <IconButton size="small" onClick={() => setSearchQuery('')} sx={{ p: 0.25 }}>
                                            <ClearIcon sx={{ fontSize: 14 }} />
                                        </IconButton>
                                    </InputAdornment>
                                ) : null,
                            }}
                        />
                    )}
                </Box>
            )}

            {/* High-density 3-column Action Grid */}
            {visibleActions.length > 0 ? (
                <Grid container spacing={1.25}>
                    {visibleActions.map((action) => (
                        <Grid item xs={12} sm={6} lg={4} key={action.name}>
                            <ActionCard
                                controlId={descriptor.id}
                                action={action}
                                disabled={disabled}
                                showGroup={isSearching || selectedGroup === '__all__'}
                                onAfterAction={hasReadings ? fetchReadings : undefined}
                            />
                        </Grid>
                    ))}
                </Grid>
            ) : actions.length > 0 ? (
                <Typography variant="body2" color="text.secondary" sx={{ py: 2, textAlign: 'center' }}>
                    No actions match &ldquo;{searchQuery}&rdquo;.
                </Typography>
            ) : null}
        </Box>
    );
}


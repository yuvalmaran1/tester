'use client';
import { materialCells, materialRenderers } from '@jsonforms/material-renderers';
import { JsonForms } from '@jsonforms/react';
import ClearIcon from '@mui/icons-material/Clear';
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline';
import FolderOpenIcon from '@mui/icons-material/FolderOpen';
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

const SEVEN_SEG_MAP = {
    '0': [1, 1, 1, 1, 1, 1, 0],
    '1': [0, 1, 1, 0, 0, 0, 0],
    '2': [1, 1, 0, 1, 1, 0, 1],
    '3': [1, 1, 1, 1, 0, 0, 1],
    '4': [0, 1, 1, 0, 0, 1, 1],
    '5': [1, 0, 1, 1, 0, 1, 1],
    '6': [1, 0, 1, 1, 1, 1, 1],
    '7': [1, 1, 1, 0, 0, 0, 0],
    '8': [1, 1, 1, 1, 1, 1, 1],
    '9': [1, 1, 1, 1, 0, 1, 1],
    '-': [0, 0, 0, 0, 0, 0, 1],
    ' ': [0, 0, 0, 0, 0, 0, 0],
};

// Standard 7-segment polygon coordinates in a 32x56 viewBox (slanted slightly right)
const SEG_POLYGONS = [
    '5,3 25,3 22,7 8,7',          // a (top)
    '26,4 29,7 27,25 24,27 22,24 23,8', // b (top-right)
    '24,29 27,31 25,49 22,52 20,48 21,32', // c (bottom-right)
    '21,53 5,53 8,49 19,49',      // d (bottom)
    '4,52 1,49 3,31 6,29 8,32 7,48', // e (bottom-left)
    '6,27 3,25 5,7 8,4 10,8 9,24', // f (top-left)
    '7,28 9,25 21,25 23,28 21,31 9,31', // g (middle)
];

function SevenSegmentDigit({ ch = ' ', dot = false, color = '#ff2424' }) {
    const segs = SEVEN_SEG_MAP[ch] || SEVEN_SEG_MAP[' '];
    const offColor = alpha(color, 0.12);
    return (
        <svg
            width="28"
            height="48"
            viewBox="0 0 36 56"
            style={{ display: 'block', overflow: 'visible' }}
            aria-hidden="true"
        >
            <g transform="skewX(-6) translate(3, 0)">
                {SEG_POLYGONS.map((pts, idx) => (
                    <polygon
                        key={idx}
                        points={pts}
                        fill={segs[idx] ? color : offColor}
                        style={segs[idx] ? { filter: `drop-shadow(0 0 3px ${alpha(color, 0.75)})` } : undefined}
                    />
                ))}
            </g>
            <circle
                cx="31"
                cy="51"
                r="2.6"
                fill={dot ? color : offColor}
                style={dot ? { filter: `drop-shadow(0 0 3px ${alpha(color, 0.75)})` } : undefined}
            />
        </svg>
    );
}

function formatSevenSegment(value, decimals = 2, numDigits = 4) {
    if (value === null || value === undefined || Number.isNaN(Number(value))) {
        return Array.from({ length: numDigits }, () => ({ ch: '-', dot: false }));
    }
    const str = Number(value).toFixed(decimals);
    const cells = [];
    for (let i = 0; i < str.length; i += 1) {
        const c = str[i];
        if (c === '.') {
            if (cells.length > 0) cells[cells.length - 1].dot = true;
        } else {
            cells.push({ ch: c, dot: false });
        }
    }
    while (cells.length < numDigits) {
        cells.unshift({ ch: ' ', dot: false });
    }
    return cells.slice(-numDigits);
}

function SevenSegmentDisplayPanel({
    controlId,
    display,
    readingsData,
    embeddedAction,
    disabled,
    onAfterAction,
}) {
    const theme = useTheme();
    const channels = Array.isArray(display?.channels) ? display.channels : [];
    const indicators = Array.isArray(display?.indicators) ? display.indicators : [];
    const [formData, setFormData] = React.useState(() => embeddedAction?.defaults || {});
    const [busy, setBusy] = React.useState(false);
    const [outcome, setOutcome] = React.useState(null);
    const [localState, setLocalState] = React.useState(undefined);
    const focusedFieldRef = React.useRef(null);
    const lastSyncedRef = React.useRef({});

    React.useEffect(() => {
        setFormData(embeddedAction?.defaults || {});
        setOutcome(null);
        setLocalState(undefined);
        lastSyncedRef.current = {};
    }, [controlId, embeddedAction?.name, embeddedAction?.defaults]);

    // Sync embedded input fields from hardware readings (e.g. VSET1? / ISET1?)
    // without overwriting a field the user is currently editing.
    React.useEffect(() => {
        const syncFields = display?.sync_fields;
        if (!syncFields || !readingsData) return;
        const updates = {};
        for (const [fieldName, readingName] of Object.entries(syncFields)) {
            if (focusedFieldRef.current === fieldName) continue;
            const entry = readingsData[readingName];
            if (entry && entry.ok && entry.value !== undefined && entry.value !== null) {
                if (lastSyncedRef.current[fieldName] !== entry.value) {
                    lastSyncedRef.current[fieldName] = entry.value;
                    updates[fieldName] = entry.value;
                }
            }
        }
        if (Object.keys(updates).length > 0) {
            setFormData((prev) => ({ ...(prev || {}), ...updates }));
        }
    }, [display?.sync_fields, readingsData]);

    const ui = embeddedAction?.ui || null;
    const liveStateEntry = ui?.state_reading && readingsData ? readingsData[ui.state_reading] : null;
    const liveState = liveStateEntry && liveStateEntry.ok ? liveStateEntry.value : localState;

    const inputFields = React.useMemo(() => {
        if (!embeddedAction?.schema?.properties) return [];
        const hidden = new Set();
        if (ui?.mode === 'dual_buttons' && Array.isArray(ui.buttons)) {
            for (const b of ui.buttons) {
                if (b?.params) Object.keys(b.params).forEach((k) => hidden.add(k));
            }
        }
        return Object.entries(embeddedAction.schema.properties).filter(([k]) => !hidden.has(k));
    }, [embeddedAction, ui]);

    const invokeEmbedded = async (paramOverrides, nextState) => {
        if (!embeddedAction) return;
        setBusy(true);
        setOutcome(null);
        try {
            const payload = { ...(formData || {}), ...(paramOverrides || {}) };
            const resp = await axios.post(
                `/api/controls/${encodeURIComponent(controlId)}/actions/${encodeURIComponent(embeddedAction.name)}`,
                payload,
                { validateStatus: () => true }
            );
            const data = resp.data || {};
            setOutcome({
                success: Boolean(data.success),
                error: data.error || (resp.status >= 400 ? `HTTP ${resp.status}` : null),
            });
            if (data.success) {
                if (nextState !== undefined) setLocalState(nextState);
                if (onAfterAction) onAfterAction();
            }
        } catch (err) {
            setOutcome({ success: false, error: err?.message || 'Request failed' });
        } finally {
            setBusy(false);
        }
    };

    const chassisBg =
        theme.palette.mode === 'dark'
            ? 'linear-gradient(180deg, #1e293b 0%, #172033 100%)'
            : 'linear-gradient(180deg, #eef2f6 0%, #dde3ec 100%)';

    return (
        <Paper
            variant="outlined"
            sx={{
                mb: 1.5,
                p: 1.75,
                borderRadius: 2,
                background: chassisBg,
                borderColor: theme.palette.mode === 'dark' ? '#334155' : '#cbd5e1',
                boxShadow: theme.palette.mode === 'dark'
                    ? '0 4px 16px rgba(0,0,0,0.35)'
                    : '0 4px 14px rgba(15,23,42,0.08)',
            }}
        >
            {/* Dark glass instrument bezel */}
            <Box
                sx={{
                    backgroundColor: '#090b10',
                    borderRadius: 1.5,
                    p: 1.75,
                    border: '2px solid #262b36',
                    boxShadow: 'inset 0 2px 12px rgba(0,0,0,0.85)',
                }}
            >
                {(display?.brand || display?.model) && (
                    <Box
                        sx={{
                            display: 'flex',
                            alignItems: 'baseline',
                            justifyContent: 'space-between',
                            flexWrap: 'wrap',
                            gap: 1,
                            mb: 1.25,
                            pb: 0.75,
                            borderBottom: '1px solid rgba(255,255,255,0.1)',
                        }}
                    >
                        {display.brand && (
                            <Typography
                                sx={{
                                    color: '#f8fafc',
                                    fontWeight: 800,
                                    fontSize: '0.92rem',
                                    letterSpacing: '0.18em',
                                    fontFamily: 'monospace',
                                }}
                            >
                                {display.brand}
                            </Typography>
                        )}
                        {display.model && (
                            <Typography
                                sx={{
                                    color: '#cbd5e1',
                                    fontWeight: 600,
                                    fontSize: '0.7rem',
                                    letterSpacing: '0.08em',
                                    fontFamily: 'monospace',
                                }}
                            >
                                {display.model}
                            </Typography>
                        )}
                    </Box>
                )}

                <Box
                    sx={{
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        flexWrap: 'wrap',
                        gap: 2.5,
                    }}
                >
                    {/* 7-segment LED channels */}
                    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.25 }}>
                        {channels.map((ch, idx) => {
                            const entry = readingsData?.[ch.reading];
                            const rawVal = entry && entry.ok ? entry.value : null;
                            const numDigits = ch.width || 4;
                            const digits = formatSevenSegment(rawVal, ch.decimals ?? 2, numDigits);
                            const color = ch.color || '#ff2424';
                            return (
                                <Box key={ch.reading || idx} sx={{ display: 'flex', alignItems: 'center', gap: 1.75 }}>
                                    <Typography
                                        sx={{
                                            width: 20,
                                            textAlign: 'center',
                                            color: '#e2e8f0',
                                            fontWeight: 700,
                                            fontSize: '1.05rem',
                                            fontFamily: 'monospace',
                                        }}
                                    >
                                        {ch.label || ''}
                                    </Typography>
                                    <Box
                                        sx={{ display: 'flex', alignItems: 'center', gap: 0.4 }}
                                        aria-label={`${ch.label || ch.reading}: ${rawVal !== null ? Number(rawVal).toFixed(ch.decimals ?? 2) : 'N/A'}`}
                                    >
                                        {digits.map((d, dIdx) => (
                                            <SevenSegmentDigit key={dIdx} ch={d.ch} dot={d.dot} color={color} />
                                        ))}
                                    </Box>
                                </Box>
                            );
                        })}
                    </Box>

                    {/* LED status indicators */}
                    {indicators.length > 0 && (
                        <Box
                            sx={{
                                display: 'flex',
                                flexDirection: 'column',
                                gap: 1.1,
                                pr: 1,
                                pl: { sm: 2 },
                                borderLeft: { sm: '1px solid rgba(255,255,255,0.08)' },
                            }}
                        >
                            {indicators.map((ind, idx) => {
                                const entry = readingsData?.[ind.reading];
                                const on = Boolean(entry && entry.ok && entry.value);
                                const ledColor = ind.color || '#ff2424';
                                return (
                                    <Box key={ind.reading || idx} sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                                        <Box
                                            sx={{
                                                width: 11,
                                                height: 11,
                                                borderRadius: '50%',
                                                backgroundColor: on ? ledColor : '#2a181a',
                                                border: '1px solid rgba(255,255,255,0.18)',
                                                boxShadow: on ? `0 0 8px ${ledColor}` : 'none',
                                                transition: 'all 150ms ease',
                                            }}
                                        />
                                        <Typography
                                            sx={{
                                                color: on ? '#f8fafc' : '#94a3b8',
                                                fontFamily: 'monospace',
                                                fontWeight: 700,
                                                fontSize: '0.78rem',
                                                letterSpacing: '0.08em',
                                            }}
                                        >
                                            {ind.label}
                                        </Typography>
                                    </Box>
                                );
                            })}
                        </Box>
                    )}
                </Box>
            </Box>

            {/* Simple, readable embedded front-panel controls (e.g. Setpoints + ON / OFF) */}
            {embeddedAction && (
                <Box
                    sx={{
                        mt: 1.5,
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        flexWrap: 'wrap',
                        gap: 1.5,
                    }}
                >
                    <Box sx={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 1.25 }}>
                        {inputFields.map(([fieldName, prop]) => (
                            <TextField
                                key={fieldName}
                                size="small"
                                type="number"
                                label={prop.title || fieldName}
                                value={formData?.[fieldName] ?? ''}
                                disabled={disabled || busy}
                                onFocus={() => { focusedFieldRef.current = fieldName; }}
                                onBlur={() => {
                                    if (focusedFieldRef.current === fieldName) focusedFieldRef.current = null;
                                }}
                                inputProps={{
                                    min: prop.minimum,
                                    max: prop.maximum,
                                    step: 'any',
                                }}
                                onChange={(e) => {
                                    const val = e.target.value === '' ? '' : Number(e.target.value);
                                    setFormData((prev) => ({ ...(prev || {}), [fieldName]: val }));
                                }}
                                sx={{
                                    width: 145,
                                    backgroundColor: theme.palette.background.paper,
                                    borderRadius: 1,
                                }}
                            />
                        ))}
                    </Box>

                    {ui?.mode === 'dual_buttons' && Array.isArray(ui.buttons) && (
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                            {ui.buttons.map((btn, idx) => {
                                const isActive =
                                    btn.active_value !== undefined && liveState === btn.active_value;
                                return (
                                    <Button
                                        key={btn.label || idx}
                                        variant="contained"
                                        color={btn.color || 'primary'}
                                        disabled={disabled || busy || isActive}
                                        onClick={() => invokeEmbedded(btn.params || {}, btn.active_value)}
                                        sx={{
                                            minWidth: 92,
                                            py: 0.75,
                                            px: 2.25,
                                            fontSize: '0.88rem',
                                            fontWeight: 800,
                                            letterSpacing: '0.06em',
                                            textTransform: 'none',
                                            borderRadius: 1.25,
                                            boxShadow: 'none',
                                            '&.Mui-disabled': {
                                                backgroundColor: theme.palette.action.disabledBackground,
                                                color: theme.palette.action.disabled,
                                            },
                                        }}
                                    >
                                        {busy ? '…' : btn.label}
                                    </Button>
                                );
                            })}
                        </Box>
                    )}
                </Box>
            )}

            {outcome && !outcome.success && (
                <Alert
                    severity="error"
                    onClose={() => setOutcome(null)}
                    sx={{ mt: 1, py: 0.25, px: 1, fontSize: '0.75rem' }}
                >
                    {outcome.error}
                </Alert>
            )}
        </Paper>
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

function ActionCard({ controlId, action, disabled, showGroup, readingsData, onAfterAction }) {
    const theme = useTheme();
    const ui = action.ui || null;
    const uiMode = ui?.mode || null;
    const [formData, setFormData] = React.useState(() => action.defaults || {});
    const [formErrors, setFormErrors] = React.useState([]);
    const [busy, setBusy] = React.useState(false);
    const [outcome, setOutcome] = React.useState(null);
    const [confirmOpen, setConfirmOpen] = React.useState(false);
    const [pendingOverrides, setPendingOverrides] = React.useState(null);
    const [localState, setLocalState] = React.useState(undefined);
    const [uploadingField, setUploadingField] = React.useState(null);
    const lastSyncedValuesRef = React.useRef({});

    const fileFields = ui?.file_fields || null;

    const handleFileSelect = async (fieldName, file) => {
        if (!file) return;
        setUploadingField(fieldName);
        setOutcome(null);
        try {
            const fd = new FormData();
            fd.append('file', file);
            const resp = await axios.post(
                `/api/controls/${encodeURIComponent(controlId)}/upload`,
                fd,
                { validateStatus: () => true }
            );
            const data = resp.data || {};
            if (resp.status < 400 && data.success && data.path) {
                setFormData((prev) => ({ ...(prev || {}), [fieldName]: data.path }));
            } else {
                setOutcome({
                    success: false,
                    error: data.error || `Upload failed (HTTP ${resp.status})`,
                    errors: [],
                });
            }
        } catch (err) {
            setOutcome({
                success: false,
                error: err?.message || 'File upload failed',
                errors: [],
            });
        } finally {
            setUploadingField(null);
        }
    };

    React.useEffect(() => {
        setFormData(action.defaults || {});
        setOutcome(null);
        setFormErrors([]);
        setLocalState(undefined);
        lastSyncedValuesRef.current = {};
    }, [controlId, action.name, action.defaults]);

    // Sync any dynamic option fields whose external value reading changed
    React.useEffect(() => {
        const dynOpts = ui?.dynamic_options;
        if (!dynOpts || !readingsData) return;
        const updates = {};
        for (const [field, spec] of Object.entries(dynOpts)) {
            if (!spec?.value_reading) continue;
            const entry = readingsData[spec.value_reading];
            if (entry && entry.ok && entry.value !== undefined && entry.value !== null) {
                if (lastSyncedValuesRef.current[field] !== entry.value) {
                    lastSyncedValuesRef.current[field] = entry.value;
                    updates[field] = entry.value;
                }
            }
        }
        if (Object.keys(updates).length > 0) {
            setFormData((prev) => ({ ...(prev || {}), ...updates }));
        }
    }, [ui, readingsData]);

    const liveReadingEntry = ui?.state_reading && readingsData ? readingsData[ui.state_reading] : null;
    const liveState = liveReadingEntry && liveReadingEntry.ok ? liveReadingEntry.value : localState;

    const effectiveSchema = React.useMemo(() => {
        if (!action.schema) return null;
        const clone = JSON.parse(JSON.stringify(action.schema));
        const props = clone.properties || {};

        // Inject live enum options from readings when dynamic_options is specified
        const dynOpts = ui?.dynamic_options;
        if (dynOpts && readingsData) {
            for (const [field, spec] of Object.entries(dynOpts)) {
                if (!props[field] || !spec?.reading) continue;
                const entry = readingsData[spec.reading];
                if (entry && entry.ok && Array.isArray(entry.value) && entry.value.length > 0) {
                    const opts = [...entry.value];
                    const cur = formData?.[field];
                    if (cur && !opts.includes(cur)) {
                        opts.unshift(cur);
                    }
                    props[field].enum = opts;
                }
            }
        }

        // Hide parameters that are controlled directly by dedicated UI buttons/switches/file pickers
        const hiddenParams = new Set();
        if (uiMode === 'dual_buttons' && Array.isArray(ui?.buttons)) {
            for (const btn of ui.buttons) {
                if (btn?.params && typeof btn.params === 'object') {
                    for (const k of Object.keys(btn.params)) hiddenParams.add(k);
                }
            }
        } else if (uiMode === 'toggle' && ui?.param) {
            hiddenParams.add(ui.param);
        }
        if (fileFields && typeof fileFields === 'object') {
            for (const k of Object.keys(fileFields)) hiddenParams.add(k);
        }

        for (const k of hiddenParams) {
            delete props[k];
        }
        if (Array.isArray(clone.required)) {
            clone.required = clone.required.filter((k) => !hiddenParams.has(k));
        }

        return Object.keys(props).length > 0 ? clone : null;
    }, [action.schema, ui, uiMode, readingsData, formData]);

    const runAction = async (paramOverrides = null, nextStateValue = undefined) => {
        setBusy(true);
        setOutcome(null);
        try {
            const payload = action.has_params
                ? { ...(formData || {}), ...(paramOverrides || {}) }
                : (paramOverrides || {});
            const resp = await axios.post(
                `/api/controls/${encodeURIComponent(controlId)}/actions/${encodeURIComponent(action.name)}`,
                payload,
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
            if (data.success) {
                if (nextStateValue !== undefined) {
                    setLocalState(nextStateValue);
                }
                if (onAfterAction) {
                    onAfterAction();
                }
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

    const handleInvokeClick = (paramOverrides = null, nextStateValue = undefined) => {
        if (action.confirm) {
            setPendingOverrides({ paramOverrides, nextStateValue });
            setConfirmOpen(true);
        } else {
            runAction(paramOverrides, nextStateValue);
        }
    };

    const hasValidationErrors = Boolean(effectiveSchema) && formErrors.length > 0;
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

                {!action.has_params && !uiMode && (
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
                            onClick={() => handleInvokeClick()}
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

            {/* File selector fields (editable path + Browse button) */}
            {fileFields && Object.entries(fileFields).map(([fieldName, spec]) => {
                const isUploading = uploadingField === fieldName;
                const label = spec?.label || action.schema?.properties?.[fieldName]?.title || fieldName;
                return (
                    <Box key={fieldName} sx={{ display: 'flex', alignItems: 'center', gap: 0.75 }}>
                        <TextField
                            fullWidth
                            size="small"
                            label={label}
                            value={formData?.[fieldName] ?? ''}
                            disabled={disabled || busy || isUploading}
                            onChange={(e) => {
                                const val = e.target.value;
                                setFormData((prev) => ({ ...(prev || {}), [fieldName]: val }));
                            }}
                            sx={{
                                '& .MuiInputBase-root': { fontSize: '0.78rem', fontFamily: 'monospace' },
                                '& .MuiInputBase-input': { py: '5px', px: '8px' },
                                '& .MuiInputLabel-root': { fontSize: '0.76rem' },
                            }}
                        />
                        <Button
                            component="label"
                            variant="outlined"
                            size="small"
                            disabled={disabled || busy || isUploading}
                            startIcon={isUploading ? <CircularProgress size={12} /> : <FolderOpenIcon sx={{ fontSize: '15px !important' }} />}
                            sx={{
                                flexShrink: 0,
                                px: 1.1,
                                py: 0.45,
                                fontSize: '0.74rem',
                                fontWeight: 600,
                                textTransform: 'none',
                                borderRadius: 1,
                            }}
                        >
                            {isUploading ? '…' : 'Browse'}
                            <input
                                type="file"
                                hidden
                                accept={spec?.accept || undefined}
                                onChange={(e) => {
                                    const f = e.target.files?.[0];
                                    e.target.value = '';
                                    if (f) handleFileSelect(fieldName, f);
                                }}
                            />
                        </Button>
                    </Box>
                );
            })}

            {/* Compact parameter form */}
            {effectiveSchema && (
                <Box sx={COMPACT_JSONFORMS_SX}>
                    <JsonForms
                        schema={effectiveSchema}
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

            {/* Dual side-by-side state buttons (e.g. ON / OFF) */}
            {uiMode === 'dual_buttons' && Array.isArray(ui?.buttons) && (
                <Box sx={{ mt: 'auto', pt: 0.25, display: 'flex', alignItems: 'center', gap: 1 }}>
                    {ui.buttons.map((btn, idx) => {
                        const isActive =
                            btn.active_value !== undefined && liveState === btn.active_value;
                        return (
                            <Button
                                key={btn.label || idx}
                                variant="contained"
                                color={btn.color || 'primary'}
                                size="small"
                                disabled={disabled || busy || hasValidationErrors || isActive}
                                onClick={() => handleInvokeClick(btn.params || {}, btn.active_value)}
                                sx={{
                                    flex: 1,
                                    py: 0.45,
                                    fontSize: '0.78rem',
                                    fontWeight: 700,
                                    textTransform: 'none',
                                    borderRadius: 1,
                                    boxShadow: 'none',
                                    '&.Mui-disabled': {
                                        backgroundColor: theme.palette.action.disabledBackground,
                                        color: theme.palette.action.disabled,
                                    },
                                }}
                            >
                                {busy ? '…' : btn.label}
                            </Button>
                        );
                    })}
                </Box>
            )}

            {/* Live state toggle switch (e.g. Connect / Disconnect) */}
            {uiMode === 'toggle' && ui?.param && (
                <Box sx={{ mt: 'auto', pt: 0.25, display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 1 }}>
                    <FormControlLabel
                        sx={{ m: 0 }}
                        control={
                            <Switch
                                size="small"
                                color="success"
                                checked={Boolean(liveState)}
                                disabled={disabled || busy || hasValidationErrors}
                                onChange={(e) => {
                                    const next = e.target.checked;
                                    handleInvokeClick({ [ui.param]: next }, next);
                                }}
                            />
                        }
                        label={
                            <Typography variant="caption" sx={{ fontWeight: 600, fontSize: '0.76rem' }}>
                                {busy
                                    ? 'Updating…'
                                    : liveState
                                        ? (ui.on_label || 'On')
                                        : (ui.off_label || 'Off')}
                            </Typography>
                        }
                    />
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

            {/* Footer Run bar for standard parameterized actions */}
            {action.has_params && !uiMode && (
                <Box sx={{ mt: 'auto', pt: 0.25, display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 1 }}>
                    <Button
                        variant={action.danger ? 'outlined' : 'contained'}
                        color={action.danger ? 'error' : 'primary'}
                        size="small"
                        disabled={disabled || busy || hasValidationErrors}
                        onClick={() => handleInvokeClick()}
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
                            const pending = pendingOverrides;
                            setPendingOverrides(null);
                            runAction(pending?.paramOverrides ?? null, pending?.nextStateValue);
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
    const displaySpec = descriptor?.display || null;
    const embeddedActionName = displaySpec?.embed_action || null;
    const allActions = React.useMemo(() => descriptor?.actions || [], [descriptor]);
    const embeddedAction = React.useMemo(
        () => (embeddedActionName ? allActions.find((a) => a.name === embeddedActionName) || null : null),
        [allActions, embeddedActionName]
    );
    const actions = React.useMemo(
        () => (embeddedAction ? allActions.filter((a) => a.name !== embeddedAction.name) : allActions),
        [allActions, embeddedAction]
    );
    const readings = React.useMemo(() => descriptor?.readings || [], [descriptor]);
    const visibleReadings = React.useMemo(() => readings.filter((r) => !r.hidden), [readings]);
    const hasReadings = readings.length > 0;

    const defaultGroup = groups.length > 1 ? groups[0] : '__all__';
    const [selectedGroup, setSelectedGroup] = React.useState(defaultGroup);
    const [searchQuery, setSearchQuery] = React.useState('');
    const [consoleOpen, setConsoleOpen] = React.useState(() => actions.length <= 10);
    const [readingsData, setReadingsData] = React.useState({});
    const [readingsTimestamp, setReadingsTimestamp] = React.useState('');
    const [readingsBusy, setReadingsBusy] = React.useState(false);
    const [readingsError, setReadingsError] = React.useState('');
    const [autoPoll, setAutoPoll] = React.useState(() => Boolean(descriptor?.auto_poll));
    const readingsInFlightRef = React.useRef(false);

    React.useEffect(() => {
        setSelectedGroup(groups.length > 1 ? groups[0] : '__all__');
        setSearchQuery('');
        setConsoleOpen(actions.length <= 10);
        setReadingsData({});
        setReadingsTimestamp('');
        setReadingsError('');
        setAutoPoll(Boolean(descriptor?.auto_poll));
    }, [descriptor?.id, descriptor?.auto_poll, groups, actions.length]);

    const fetchReadings = React.useCallback(async () => {
        if (!descriptor?.id || !hasReadings || disabled || readingsInFlightRef.current) return;
        readingsInFlightRef.current = true;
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
            readingsInFlightRef.current = false;
            setReadingsBusy(false);
        }
    }, [descriptor?.id, hasReadings, disabled]);

    React.useEffect(() => {
        if (!disabled && hasReadings) {
            fetchReadings();
        }
    }, [descriptor?.id, disabled, hasReadings, fetchReadings]);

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
                {visibleReadings.length > 0 && (
                    <Box sx={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 1, mt: 1, pt: 1, borderTop: `1px solid ${theme.palette.divider}` }}>
                        {visibleReadings.map((r) => {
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

            {/* Optional Bench Instrument Display (e.g. 7-segment LED front panel) */}
            {displaySpec?.type === 'seven_segment' && (
                <SevenSegmentDisplayPanel
                    controlId={descriptor.id}
                    display={displaySpec}
                    readingsData={readingsData}
                    embeddedAction={embeddedAction}
                    disabled={disabled}
                    onAfterAction={hasReadings ? fetchReadings : undefined}
                />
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
                                readingsData={readingsData}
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


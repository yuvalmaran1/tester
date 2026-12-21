'use client';
import { materialCells, materialRenderers } from '@jsonforms/material-renderers';
import { JsonForms } from '@jsonforms/react';
import CachedIcon from '@mui/icons-material/Cached';
import CloseIcon from '@mui/icons-material/Close';
import FormatListBulletedIcon from '@mui/icons-material/FormatListBulleted';
import KeyboardArrowDownIcon from '@mui/icons-material/KeyboardArrowDown';
import KeyboardArrowRightIcon from '@mui/icons-material/KeyboardArrowRight';
import {
    Backdrop,
    Checkbox,
    CircularProgress,
    Dialog,
    DialogContent,
    DialogTitle,
    FormControl,
    IconButton,
    LinearProgress,
    MenuItem,
    Paper,
    Select,
    Table,
    TableBody,
    TableCell,
    TableContainer,
    TableHead,
    TableRow,
    Tooltip,
} from '@mui/material';
import _ from 'lodash';
import Image from 'next/image';
import * as React from 'react';
import LogModal from './components/LogModal';
import TestDialog from './components/TestDialog';
import CalibrationPanel from './components/CalibrationPanel';
import FaultBanner from './components/FaultBanner';
import DowntimePrompt from './components/DowntimePrompt';
import RunKindBadge from './components/RunKindBadge';
import TestResultRow from './components/TestResultRow';
import { useConnection } from './contexts/ConnectionContext';
import { runKindOf } from './runKinds';
import { SocketContext, socket } from './socket';

const SUITE_RESULT_META = {
    PASS: { color: '#10b981', bg: 'rgba(16,185,129,0.12)', border: 'rgba(16,185,129,0.4)', label: 'PASS' },
    FAIL: { color: '#ef4444', bg: 'rgba(239,68,68,0.12)', border: 'rgba(239,68,68,0.4)', label: 'FAIL' },
    ERROR: { color: '#f59e0b', bg: 'rgba(245,158,11,0.12)', border: 'rgba(245,158,11,0.4)', label: 'ERROR' },
    INFOONLY: { color: '#60a5fa', bg: 'rgba(96,165,250,0.12)', border: 'rgba(96,165,250,0.4)', label: 'INFO' },
    SKIPPED: { color: 'var(--text-muted)', bg: 'rgba(100,116,139,0.1)', border: 'rgba(100,116,139,0.3)', label: 'SKIP' },
    ABORTED: { color: '#a78bfa', bg: 'rgba(167,139,250,0.12)', border: 'rgba(167,139,250,0.4)', label: 'ABORT' },
};

function deduceSuiteResult(rows) {
    const seen = new Set(rows.map((r) => (r?.Result || '').trim().toUpperCase()).filter(Boolean));
    if (seen.size === 0) return '';
    if (seen.has('ABORTED')) return 'ABORTED';
    if (seen.has('FAIL')) return 'FAIL';
    if (seen.has('ERROR')) return 'ERROR';
    if (seen.has('PASS')) return 'PASS';
    if (seen.size === 1 && seen.has('SKIPPED')) return 'SKIPPED';
    if (seen.has('INFOONLY')) return 'INFOONLY';
    return '';
}

const STAT = ({ label, value, color }) => (
    <div className="flex flex-col items-center justify-center px-4 py-2 rounded-lg"
        style={{ background: 'var(--surface-hover)', border: `1px solid color-mix(in srgb, ${color} 25%, transparent)`, minWidth: 72 }}>
        <span className="text-xl font-bold font-mono leading-none" style={{ color }}>{value}</span>
        <span className="text-xs mt-1 font-medium" style={{ color: 'var(--text-muted)' }}>{label}</span>
    </div>
);

export default function Home() {
    const { connected, connecting, isOnline } = useConnection();
    const [progress, setProgress] = React.useState(0);
    const [tester, setTester] = React.useState({});
    const [duts, setDuts] = React.useState([]);
    const [programs, setPrograms] = React.useState([]);
    const [programKinds, setProgramKinds] = React.useState({});
    const [activeDut, setActiveDut] = React.useState({});
    const [activeProgram, setActiveProgram] = React.useState({});
    const [run, setRun] = React.useState([]);
    const [canReport, setCanReport] = React.useState(false);
    const [testCases, setTestCases] = React.useState([]);
    const [showLog, setShowLog] = React.useState(false);
    const [showDutImage, setShowDutImage] = React.useState(false);
    const [log, setLog] = React.useState([]);
    const [showAttr, setShowAttr] = React.useState(true);
    const [serialNumber, setSerialNumber] = React.useState('');
    const [collapsedSuites, setCollapsedSuites] = React.useState({});

    const toggleSuiteCollapsed = React.useCallback((suiteName) => {
        setCollapsedSuites((prev) => ({ ...prev, [suiteName]: !prev[suiteName] }));
    }, []);

    const logRef = React.useRef([]);
    const showLogRef = React.useRef(false);
    showLogRef.current = showLog;

    React.useEffect(() => {
        if (showLog) {
            setLog([...logRef.current]);
        }
    }, [showLog]);

    React.useEffect(() => calcProgress(tester), [tester]);
    React.useEffect(() => { socket.emit('get_state'); }, []);

    React.useEffect(() => {
        // Coalesce idempotent snapshots (state / tester / run) to at most one
        // React render per animation frame so slow clients never fall behind.
        const pending = {
            hasState: false,
            state: null,
            hasTester: false,
            tester: null,
            hasRun: false,
            run: null,
            runItems: [],
            logDirty: false,
        };
        let rafId = null;

        const flush = () => {
            rafId = null;
            if (pending.hasState) {
                const data = pending.state;
                pending.hasState = false;
                pending.state = null;
                pending.hasTester = false;
                pending.tester = null;
                pending.hasRun = false;
                pending.run = null;
                pending.runItems.length = 0;

                const t = _.get(data, 'tester', {});
                setTester(t);
                setSerialNumber(_.get(data, 'tester.serial_number', ''));
                setDuts(_.get(data, 'duts', []));
                setPrograms(_.get(data, 'programs', []));
                setProgramKinds(_.get(data, 'program_kinds', {}) || {});
                setActiveDut(_.get(data, 'dut', {}));
                setActiveProgram(_.get(data, 'program', {}));
                setShowAttr(Object.keys(_.get(data, 'program.attr_schema.properties', {})).length > 0);
                setTestCases(_.get(data, 'program.test_cases', []));
                logRef.current = _.get(data, 'log', []);
                if (showLogRef.current) setLog([...logRef.current]);
                setRun(_.get(data, 'run', []));
                pending.logDirty = false;
                return;
            }

            if (pending.hasTester) {
                const t = pending.tester;
                pending.hasTester = false;
                pending.tester = null;
                setTester(t);
                setSerialNumber(t?.serial_number ?? '');
            }

            if (pending.hasRun) {
                const nextRun = pending.run;
                pending.hasRun = false;
                pending.run = null;
                pending.runItems.length = 0;
                setRun(nextRun);
            } else if (pending.runItems.length > 0) {
                const items = pending.runItems.splice(0, pending.runItems.length);
                setRun(prev => {
                    const n = [...prev];
                    for (const { idx, item } of items) n[idx] = item;
                    return n;
                });
            }

            if (pending.logDirty) {
                pending.logDirty = false;
                if (showLogRef.current) {
                    setLog([...logRef.current]);
                }
            }
        };

        const scheduleFlush = () => {
            if (rafId !== null) return;
            if (typeof window !== 'undefined' && typeof window.requestAnimationFrame === 'function') {
                rafId = window.requestAnimationFrame(flush);
            } else {
                flush();
            }
        };

        const handleTester = (data) => {
            pending.hasTester = true;
            pending.tester = data;
            scheduleFlush();
        };
        const handleActiveDut = (data) => setActiveDut(data);
        const handleActiveProgram = (data) => {
            setActiveProgram(data);
            setTestCases(_.get(data, 'test_cases', []));
            setShowAttr(Object.keys(_.get(data, 'attr_schema.properties', {})).length > 0);
        };
        const handleTestExecuteState = (data) => {
            setTestCases(prev => prev.map(tc =>
                tc.id === data.test_id ? { ...tc, execute: data.execute } : tc
            ));
        };
        const handleLog = (data) => {
            if (Array.isArray(data)) {
                logRef.current.push(...data);
            } else if (data) {
                logRef.current.push(data);
            }
            if (showLogRef.current) {
                pending.logDirty = true;
                scheduleFlush();
            }
        };
        const handleRun = (data) => {
            pending.hasRun = true;
            pending.run = data;
            pending.runItems.length = 0;
            scheduleFlush();
        };
        const handleRunItem = (data) => {
            pending.runItems.push(data);
            scheduleFlush();
        };
        const handleLogClear = () => {
            logRef.current = [];
            setLog([]);
        };
        const handleState = (data) => {
            pending.hasState = true;
            pending.state = data;
            scheduleFlush();
        };

        socket.on('state', handleState);
        socket.on('tester', handleTester);
        socket.on('log', handleLog);
        socket.on('active_dut', handleActiveDut);
        socket.on('active_program', handleActiveProgram);
        socket.on('run', handleRun);
        socket.on('run_item', handleRunItem);
        socket.on('log_clear', handleLogClear);
        socket.on('test_execute_state', handleTestExecuteState);

        return () => {
            if (rafId !== null && typeof window !== 'undefined' && typeof window.cancelAnimationFrame === 'function') {
                window.cancelAnimationFrame(rafId);
            }
            socket.off('state', handleState);
            socket.off('tester', handleTester);
            socket.off('log', handleLog);
            socket.off('active_dut', handleActiveDut);
            socket.off('active_program', handleActiveProgram);
            socket.off('run', handleRun);
            socket.off('run_item', handleRunItem);
            socket.off('log_clear', handleLogClear);
            socket.off('test_execute_state', handleTestExecuteState);
        };
    }, []);

    const handleSerialChange = (val) => {
        setSerialNumber(val);
        socket.emit('set_serial', { serial_number: val });
    };

    const handleDutChange = (dut) => {
        socket.emit('set_dut', { dut });
        setTestCases([]);
    };
    const handleProgramChange = (program) => {
        socket.emit('set_program', { program });
        setTestCases([]);
    };
    const handleTestExecuteChange = React.useCallback(
        (data) => socket.emit('test_execute_state', data),
        []
    );

    const runProgram = () => {
        socket.emit(_.get(tester, 'running', false) ? 'stop_run' : 'start_run');
    };

    const calcProgress = (t) => {
        const total = _.get(t, 'total', 0);
        const done = _.get(t, 'done', 0);
        setProgress(total === 0 ? 0 : (100 * done) / total);
        setCanReport(done === total && total !== 0);
    };

    const reload = () => socket.emit('reload');
    const setAttributes = (attr) => socket.emit('attr', attr);
    const handleDialogClose = (response, responseData) =>
        socket.emit('dialog_response', response, responseData);

    const running = _.get(tester, 'running', false);
    const stopping = _.get(tester, 'stopping', false);
    // Serial input is hidden when a generator supplies it, and for maintenance
    // programs (calibration, self-test, verification) unless they ask for one.
    const needsSerial = _.get(activeProgram, 'needs_serial_number',
        !_.get(activeProgram, 'has_sn_generator', false));
    const activeKind = runKindOf(_.get(activeProgram, 'kind'));
    const snMissing = !running && needsSerial && !serialNumber;
    // Verification programs on a DUT with reference units only run on one of them
    const referenceUnits = _.get(activeProgram, 'reference_units', []) || [];
    const snNotReference = !running && referenceUnits.length > 0 && !!serialNumber
        && !referenceUnits.some((u) => u.serial_number === serialNumber);
    const calibration = _.get(tester, 'calibration', null);
    const calBlocked = !running && (calibration?.blocking?.length > 0) && !calibration?.override;
    const faults = _.get(tester, 'faults', []) || [];
    const outOfService = !running && faults.some((f) => f.scope === 'station');
    const userIsAdmin = _.get(tester, 'operator.role') === 'admin';

    const hasAttr = Object.keys(
        _.get(activeProgram, 'attr_schema.properties', {})
    ).length > 0;

    return (
        <SocketContext.Provider value={socket}>
            <LogModal open={showLog} handleClose={() => setShowLog(false)} log={log} />
            <TestDialog onClose={handleDialogClose} data={_.get(tester, 'dialog', {})} />

            {/* Log FAB */}
            <button
                onClick={() => setShowLog(true)}
                className="fixed bottom-6 right-6 z-50 w-12 h-12 rounded-full flex items-center justify-center transition-all duration-200 hover:scale-105"
                style={{ background: 'linear-gradient(135deg,#6366f1,#4338ca)', boxShadow: '0 4px 20px rgba(99,102,241,0.4)' }}
            >
                <FormatListBulletedIcon sx={{ fontSize: 20, color: '#fff' }} />
            </button>

            <div className="flex flex-col h-full">
                {/* ── Control bar ── */}
                <div className="shrink-0 px-6 pt-5 pb-4 space-y-4"
                    style={{ borderBottom: '1px solid var(--border)', backgroundColor: 'var(--bg-base)' }}>

                    {/* Row 1: tester info + run button */}
                    <div className="flex items-center justify-between gap-4">
                        <div className="min-w-0">
                            <h1 className="text-lg font-bold leading-tight truncate" style={{ color: 'var(--text-primary)' }}>
                                {_.get(tester, 'name', 'Test Framework')}
                            </h1>
                            <p className="text-xs truncate" style={{ color: 'var(--text-muted)' }}>
                                v{_.get(tester, 'version', '—')} · fw {_.get(tester, 'fw_version', '—')}
                            </p>
                        </div>

                        <div className="flex items-center gap-2 shrink-0">
                            <IconButton
                                onClick={reload}
                                disabled={running || stopping}
                                size="small"
                                sx={{ color: 'var(--text-muted)', '&:hover': { color: '#6366f1', backgroundColor: 'rgba(99,102,241,0.1)' } }}
                            >
                                <CachedIcon fontSize="small" />
                            </IconButton>

                            {/* Run / Stop */}
                            <div className="relative group">
                                <button
                                    onClick={runProgram}
                                    disabled={stopping || snMissing || snNotReference || calBlocked || outOfService}
                                    className="flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-semibold transition-all duration-200 disabled:opacity-40"
                                    style={running
                                        ? { backgroundColor: 'rgba(239,68,68,0.12)', color: '#f87171', border: '1px solid rgba(239,68,68,0.35)' }
                                        : { background: 'linear-gradient(135deg,#6366f1,#4338ca)', color: '#fff', border: '1px solid transparent' }
                                    }
                                >
                                    {running
                                        ? <><span className="w-2 h-2 rounded-sm" style={{ backgroundColor: '#f87171' }} /> Stop</>
                                        : <><span>▶</span> Run</>
                                    }
                                </button>
                                {(snMissing || snNotReference || calBlocked || outOfService) && (
                                    <div className="absolute bottom-full right-0 mb-1.5 px-2 py-1 rounded text-xs whitespace-nowrap pointer-events-none opacity-0 group-hover:opacity-100 transition-opacity"
                                        style={{ backgroundColor: 'var(--bg-elevated)', color: 'var(--fail)', border: '1px solid rgba(239,68,68,0.3)' }}>
                                        {outOfService ? 'Station out of service (open fault)' : snMissing ? 'Serial number required' : snNotReference ? 'Not a registered reference unit' : 'Run blocked (see below)'}
                                    </div>
                                )}
                            </div>

                            {canReport && (
                                <>
                                    <a
                                        href="/get_report"
                                        className="flex items-center gap-1 px-3 py-2 rounded-lg text-sm font-semibold transition-all duration-200"
                                        style={{ backgroundColor: 'rgba(16,185,129,0.12)', color: 'var(--pass)', border: '1px solid rgba(16,185,129,0.3)' }}
                                    >
                                        ↓ HTML
                                    </a>
                                    <a
                                        href="/get_report_pdf"
                                        className="flex items-center gap-1 px-3 py-2 rounded-lg text-sm font-semibold transition-all duration-200"
                                        style={{ backgroundColor: 'rgba(239,68,68,0.12)', color: 'var(--fail)', border: '1px solid rgba(239,68,68,0.3)' }}
                                    >
                                        ↓ PDF
                                    </a>
                                </>
                            )}
                        </div>
                    </div>

                    {/* Row 2: DUT + Program selects */}
                    <div className="flex items-end gap-3">
                        {_.get(activeDut, 'name') && (
                            <div className="shrink-0">
                                <label className="block text-xs font-medium mb-1" style={{ color: 'var(--text-muted)' }}>
                                    DUT
                                </label>
                                <button
                                    type="button"
                                    onClick={() => setShowDutImage(true)}
                                    title="Click to enlarge DUT image"
                                    aria-label="Enlarge DUT image"
                                    style={{
                                        display: 'block',
                                        padding: 0,
                                        width: 72,
                                        height: 40,
                                        border: '1px solid var(--border)',
                                        borderRadius: 6,
                                        backgroundColor: 'var(--bg-card)',
                                        overflow: 'hidden',
                                        cursor: 'pointer',
                                    }}
                                >
                                    <Image
                                        src={`/dut_image?dut=${encodeURIComponent(_.get(activeDut, 'name', ''))}`}
                                        alt={_.get(activeDut, 'name', 'Device under test')}
                                        width={72}
                                        height={40}
                                        unoptimized
                                        style={{ width: '100%', height: '100%', objectFit: 'contain' }}
                                    />
                                </button>
                            </div>
                        )}
                        <div className="grid grid-cols-2 gap-3 flex-1 min-w-0">
                            <div>
                                <label className="block text-xs font-medium mb-1" style={{ color: 'var(--text-muted)' }}>
                                    Device Under Test
                                </label>
                                <FormControl fullWidth size="small">
                                    <Select
                                        disabled={running}
                                        value={_.get(activeDut, 'name', '')}
                                        onChange={(e) => handleDutChange(e.target.value)}
                                        displayEmpty
                                    >
                                        <MenuItem value="" disabled>
                                            <span style={{ color: 'var(--text-muted)' }}>Select device…</span>
                                        </MenuItem>
                                        {duts.map((d, i) => (
                                            <MenuItem key={i} value={d}>{d}</MenuItem>
                                        ))}
                                    </Select>
                                </FormControl>
                            </div>
                            <div>
                                <label className="block text-xs font-medium mb-1" style={{ color: 'var(--text-muted)' }}>
                                    Test Program
                                </label>
                                <FormControl fullWidth size="small">
                                    <Select
                                        disabled={running}
                                        value={_.get(activeProgram, 'name', '')}
                                        onChange={(e) => handleProgramChange(e.target.value)}
                                        displayEmpty
                                    >
                                        <MenuItem value="" disabled>
                                            <span style={{ color: 'var(--text-muted)' }}>Select program…</span>
                                        </MenuItem>
                                        {programs.map((p, i) => (
                                            <MenuItem key={i} value={p}>
                                                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                                                    {p}
                                                    {runKindOf(programKinds[p]) !== 'production' && <RunKindBadge kind={programKinds[p]} />}
                                                </span>
                                            </MenuItem>
                                        ))}
                                    </Select>
                                </FormControl>
                            </div>
                        </div>
                    </div>

                    {/* Row 2.5: Serial number (hidden when a generator supplies it or for maintenance programs) */}
                    {activeKind !== 'production' && !needsSerial && (
                        <div className="text-xs" style={{ color: 'var(--text-muted)', display: 'flex', alignItems: 'center', gap: 8 }}>
                            <RunKindBadge kind={activeKind} />
                            Station maintenance program — no serial number to enter.
                        </div>
                    )}
                    {needsSerial && (
                        <div>
                            <label className="block text-xs font-medium mb-1" style={{ color: snMissing ? 'var(--fail)' : 'var(--text-muted)' }}>
                                {referenceUnits.length > 0 ? 'Reference Unit' : 'Unit Serial Number'} {snMissing && <span style={{ fontWeight: 400 }}>— required</span>}
                            </label>
                            {referenceUnits.length > 0 ? (
                                <>
                                    <select
                                        value={referenceUnits.some((u) => u.serial_number === serialNumber) ? serialNumber : ''}
                                        onChange={e => handleSerialChange(e.target.value)}
                                        disabled={running}
                                        aria-label="Reference unit"
                                        style={{
                                            width: '100%', padding: '0.45rem 0.75rem',
                                            background: 'var(--bg-base)',
                                            border: `1px solid ${snMissing || snNotReference ? 'rgba(239,68,68,0.5)' : 'var(--border)'}`,
                                            borderRadius: 6, color: 'var(--text-primary)', fontSize: '0.875rem',
                                            outline: 'none', opacity: running ? 0.5 : 1,
                                        }}
                                    >
                                        <option value="">Select the reference unit…</option>
                                        {referenceUnits.map((u) => (
                                            <option key={u.serial_number} value={u.serial_number}>
                                                {u.name ? `${u.name} — ${u.serial_number}` : u.serial_number}
                                            </option>
                                        ))}
                                    </select>
                                    <div className="text-xs mt-1" style={{ color: snNotReference ? 'var(--fail)' : 'var(--text-muted)' }}>
                                        {snNotReference
                                            ? `'${serialNumber}' is not a registered reference unit.`
                                            : 'Results are also compared with this unit\'s reference values.'}
                                    </div>
                                </>
                            ) : (
                                                        <input
                                    type="text"
                                    value={serialNumber}
                                    onChange={e => handleSerialChange(e.target.value)}
                                    disabled={running}
                                    placeholder="Scan or enter serial number…"
                                    style={{
                                        width: '100%', padding: '0.45rem 0.75rem',
                                        background: 'var(--bg-base)',
                                        border: `1px solid ${snMissing ? 'rgba(239,68,68,0.5)' : 'var(--border)'}`,
                                        borderRadius: 6, color: 'var(--text-primary)', fontSize: '0.875rem',
                                        outline: 'none', opacity: running ? 0.5 : 1,
                                    }}
                                />
                            )}
                        </div>
                    )}

                    <DowntimePrompt prompt={_.get(tester, 'downtime_prompt', null)} />
                    <FaultBanner faults={faults} />
                    <CalibrationPanel calibration={calibration} isAdmin={userIsAdmin} running={running} />

                    {/* Row 3: Stats */}
                    <div className="flex items-center gap-3 flex-wrap">
                        <STAT label="Done" value={`${_.get(tester, 'done', 0)}/${_.get(tester, 'total', 0)}`} color="var(--accent)" />
                        <STAT label="Pass" value={_.get(tester, 'pass', 0)} color="var(--pass)" />
                        <STAT label="Fail" value={_.get(tester, 'fail', 0)} color="var(--fail)" />
                        <STAT label="Error" value={_.get(tester, 'error', 0)} color="var(--error)" />
                        <STAT label="Skipped" value={_.get(tester, 'skip', 0)} color="var(--text-muted)" />
                        {_.get(tester, 'aborted', 0) > 0 &&
                            <STAT label="Aborted" value={_.get(tester, 'aborted', 0)} color="var(--abort)" />
                        }
                        <div className="flex-1 min-w-32">
                            <LinearProgress variant="determinate" value={progress} sx={{ height: 4, borderRadius: 2 }} />
                            <div className="flex justify-between mt-1">
                                <span className="text-xs" style={{ color: 'var(--text-muted)' }}>
                                    {_.get(tester, 'text', 'Idle')}
                                </span>
                                <span className="text-xs font-mono" style={{ color: 'var(--text-muted)' }}>
                                    {_.get(tester, 'elapsed', '00:00:00')}
                                </span>
                            </div>
                        </div>
                    </div>

                    {/* Program attributes (collapsible) */}
                    {hasAttr && (
                        <div>
                            <button
                                onClick={() => setShowAttr(v => !v)}
                                className="flex items-center gap-2 text-xs font-medium transition-colors"
                                style={{ color: '#6366f1' }}
                            >
                                <span style={{ transform: showAttr ? 'rotate(90deg)' : 'rotate(0)', display: 'inline-block', transition: 'transform 0.2s' }}>▶</span>
                                Program Attributes
                            </button>
                            {showAttr && (
                                <div className="mt-3 p-4 rounded-lg" style={{ backgroundColor: 'var(--bg-card)', border: '1px solid var(--border)' }}>
                                    <JsonForms
                                        readonly={running}
                                        schema={_.get(activeProgram, 'attr_schema', { type: 'object', properties: {} })}
                                        data={_.get(activeProgram, 'attr', {})}
                                        renderers={materialRenderers}
                                        cells={materialCells}
                                        onChange={({ data }) => setAttributes(data)}
                                    />
                                </div>
                            )}
                        </div>
                    )}
                </div>

                {/* ── Results table ── */}
                <div className="flex-1 overflow-auto">
                    <TableContainer component={Paper} sx={{ borderRadius: 0, height: '100%' }}>
                        <Table stickyHeader size="small" aria-label="test results">
                            <TableHead>
                                <TableRow>
                                    <TableCell align="center" sx={{ width: 64 }}>Run</TableCell>
                                    <TableCell sx={{ width: 72 }}>Time</TableCell>
                                    <TableCell>Test Name</TableCell>
                                    <TableCell align="center" sx={{ width: 80 }}>Min</TableCell>
                                    <TableCell align="center" sx={{ width: 80 }}>Value</TableCell>
                                    <TableCell align="center" sx={{ width: 80 }}>Max</TableCell>
                                    <TableCell align="center" sx={{ width: 80 }}>Unit</TableCell>
                                    <TableCell align="center" sx={{ width: 96 }}>Result</TableCell>
                                    <TableCell>Comment</TableCell>
                                </TableRow>
                            </TableHead>
                            <TableBody>
                                {(() => {
                                    const isAdmin = _.get(tester, 'operator.role') === 'admin';
                                    const activeIdx = _.get(tester, 'active_test', -1);
                                    const suiteCasesMap = {};
                                    for (const tc of testCases) {
                                        if (!tc?.suite) continue;
                                        if (!suiteCasesMap[tc.suite]) suiteCasesMap[tc.suite] = [];
                                        suiteCasesMap[tc.suite].push(tc);
                                    }
                                    const suiteRowsMap = {};
                                    for (const r of run) {
                                        const s = (_.get(r, 'Suite', '') || '').trim();
                                        if (!s) continue;
                                        if (!suiteRowsMap[s]) suiteRowsMap[s] = [];
                                        suiteRowsMap[s].push(r);
                                    }
                                    return run.map((row, i) => {
                                        const suiteName = (_.get(row, 'Suite', '') || '').trim();
                                        const prevSuiteName = i > 0 ? (_.get(run[i - 1], 'Suite', '') || '').trim() : '';
                                        const showSuiteHeader = Boolean(suiteName) && suiteName !== prevSuiteName;
                                        const isCollapsed = Boolean(suiteName && collapsedSuites[suiteName]);
                                        const suiteCases = suiteCasesMap[suiteName] || [];
                                        const enabledCount = suiteCases.filter((tc) => tc.execute).length;
                                        const allEnabled = suiteCases.length > 0 && enabledCount === suiteCases.length;
                                        const someEnabled = enabledCount > 0 && enabledCount < suiteCases.length;
                                        const suiteRows = suiteRowsMap[suiteName] || [];
                                        const suiteResult = deduceSuiteResult(suiteRows);
                                        const suiteMeta = suiteResult ? SUITE_RESULT_META[suiteResult] : null;
                                        const failCount = suiteRows.filter((r) => r.Result === 'FAIL' || r.Result === 'ERROR').length;
                                        const passCount = suiteRows.filter((r) => r.Result === 'PASS').length;
                                        return (
                                            <React.Fragment key={i}>
                                                {showSuiteHeader && (
                                                    <TableRow
                                                        sx={{
                                                            backgroundColor: 'rgba(99,102,241,0.08)',
                                                            borderLeft: '3px solid #6366f1',
                                                            '& td': {
                                                                py: 0.45,
                                                                borderTop: '1px solid var(--border)',
                                                                borderBottom: '1px solid var(--border)',
                                                            },
                                                        }}
                                                    >
                                                        <TableCell align="center" sx={{ width: 64, opacity: (running || !isAdmin) ? 0.4 : 1 }}>
                                                            {suiteCases.length > 0 ? (
                                                                <Tooltip title={
                                                                    running ? 'Cannot change while running' :
                                                                        !isAdmin ? 'Admin access required' :
                                                                            allEnabled ? 'Skip entire suite' : 'Enable entire suite'
                                                                }>
                                                                    <span>
                                                                        <Checkbox
                                                                            size="small"
                                                                            checked={allEnabled}
                                                                            indeterminate={someEnabled}
                                                                            disabled={running || !isAdmin}
                                                                            onChange={(e) => handleTestExecuteChange({
                                                                                test_id: `${suiteName}_suite`,
                                                                                type: 'suite',
                                                                                suite: suiteName,
                                                                                execute: e.target.checked,
                                                                            })}
                                                                        />
                                                                    </span>
                                                                </Tooltip>
                                                            ) : null}
                                                        </TableCell>
                                                        <TableCell
                                                            colSpan={6}
                                                            onClick={() => toggleSuiteCollapsed(suiteName)}
                                                            sx={{
                                                                cursor: 'pointer',
                                                                userSelect: 'none',
                                                                fontWeight: 700,
                                                                fontSize: '0.8rem',
                                                                letterSpacing: '0.03em',
                                                                color: '#818cf8',
                                                            }}
                                                        >
                                                            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                                                                {isCollapsed
                                                                    ? <KeyboardArrowRightIcon fontSize="small" />
                                                                    : <KeyboardArrowDownIcon fontSize="small" />}
                                                                <span>{suiteName}</span>
                                                                <span style={{ fontWeight: 500, fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                                                                    ({suiteRows.length})
                                                                    {passCount > 0 ? ` · ${passCount} passed` : ''}
                                                                    {failCount > 0 ? ` · ${failCount} failed` : ''}
                                                                    {suiteCases.length > 0 && enabledCount === 0 ? ' · skipped' : ''}
                                                                </span>
                                                            </span>
                                                        </TableCell>
                                                        <TableCell align="center" sx={{ width: 96 }}>
                                                            {suiteMeta && (
                                                                <span className="badge" style={{
                                                                    backgroundColor: suiteMeta.bg,
                                                                    color: suiteMeta.color,
                                                                    border: `1px solid ${suiteMeta.border}`,
                                                                }}>
                                                                    {suiteMeta.label}
                                                                </span>
                                                            )}
                                                        </TableCell>
                                                        <TableCell
                                                            onClick={() => toggleSuiteCollapsed(suiteName)}
                                                            sx={{ cursor: 'pointer' }}
                                                        />
                                                    </TableRow>
                                                )}
                                                {!isCollapsed && (
                                                    <TestResultRow
                                                        row={row}
                                                        active={i === activeIdx}
                                                        testCases={testCases}
                                                        onExecuteChange={handleTestExecuteChange}
                                                        disabled={running || !isAdmin}
                                                        disabledReason={running ? 'Cannot change while running' : 'Admin access required'}
                                                    />
                                                )}
                                            </React.Fragment>
                                        );
                                    });
                                })()}
                            </TableBody>
                        </Table>
                    </TableContainer>
                </div>

                {/* Enlarged DUT image overlay */}
                <Dialog
                    open={showDutImage}
                    onClose={() => setShowDutImage(false)}
                    maxWidth="lg"
                >
                    <DialogTitle sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 2, py: 1.5 }}>
                        <span>{_.get(activeDut, 'name', 'Device Under Test')}</span>
                        <IconButton size="small" onClick={() => setShowDutImage(false)} aria-label="Close">
                            <CloseIcon fontSize="small" />
                        </IconButton>
                    </DialogTitle>
                    <DialogContent dividers sx={{ p: 2, display: 'flex', justifyContent: 'center', alignItems: 'center' }}>
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        <img
                            src={`/dut_image?dut=${encodeURIComponent(_.get(activeDut, 'name', ''))}`}
                            alt={_.get(activeDut, 'name', 'Device under test')}
                            style={{ maxWidth: '85vw', maxHeight: '78vh', objectFit: 'contain', display: 'block' }}
                        />
                    </DialogContent>
                </Dialog>
            </div>
        </SocketContext.Provider>
    );
}

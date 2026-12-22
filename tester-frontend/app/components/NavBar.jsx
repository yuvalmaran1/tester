'use client';
import DarkModeOutlinedIcon from '@mui/icons-material/DarkModeOutlined';
import InfoOutlinedIcon from '@mui/icons-material/InfoOutlined';
import LightModeOutlinedIcon from '@mui/icons-material/LightModeOutlined';
import PowerSettingsNewIcon from '@mui/icons-material/PowerSettingsNew';
import { Button, Dialog, DialogActions, DialogContent, DialogContentText, DialogTitle, IconButton, Tooltip } from '@mui/material';
import { alpha, useTheme } from '@mui/material/styles';
import axios from 'axios';
import Image from 'next/image';
import Link from 'next/link';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import { Suspense, useEffect, useState } from 'react';
import { useConnection } from '../contexts/ConnectionContext';
import { socket } from '../socket';
import LoginDialog from './LoginDialog';
import { useColorMode } from './Providers';
import SetupScreen from './SetupScreen';

const NAV = [
    {
        href: '/',
        label: 'Dashboard',
        icon: (
            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                    d="M3 12l2-2m0 0l7-7 7 7M5 10v10a1 1 0 001 1h3m10-11l2 2m-2-2v10a1 1 0 01-1 1h-3m-6 0a1 1 0 001-1v-4a1 1 0 011-1h2a1 1 0 011 1v4a1 1 0 001 1m-6 0h6" />
            </svg>
        ),
    },
    {
        href: '/results',
        label: 'Runs',
        icon: (
            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                    d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2" />
            </svg>
        ),
    },
    {
        href: '/test-query',
        label: 'Analysis',
        icon: (
            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                    d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z" />
            </svg>
        ),
    },
    {
        href: '/maintenance',
        label: 'Maintenance',
        icon: (
            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                    d="M11.42 15.17L17.25 21A2.652 2.652 0 0021 17.25l-5.877-5.877M11.42 15.17l2.496-3.03c.317-.384.74-.626 1.208-.766M11.42 15.17l-4.655 5.653a2.548 2.548 0 11-3.586-3.586l6.837-5.63m5.108-.233c.55-.164 1.163-.188 1.743-.14a4.5 4.5 0 004.486-6.336l-3.276 3.277a3.004 3.004 0 01-2.25-2.25l3.276-3.276a4.5 4.5 0 00-6.336 4.486c.091 1.076-.071 2.264-.904 2.95l-.102.085" />
            </svg>
        ),
    },
];

const ADMIN_NAV = [
    {
        href: '/dut-editor',
        label: 'DUT Editor',
        icon: (
            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 5h6M4 5v14M4 12h6M4 19h6" />
                <rect x="12" y="3" width="8" height="4" rx="1" strokeWidth={2} />
                <rect x="12" y="10" width="8" height="4" rx="1" strokeWidth={2} />
                <rect x="12" y="17" width="8" height="4" rx="1" strokeWidth={2} />
            </svg>
        ),
    },
    {
        href: '/station-settings',
        label: 'Station Settings',
        icon: (
            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                    d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z" />
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
            </svg>
        ),
    },
];

function ManualControlsNav({ controls, pathname, theme }) {
    const searchParams = useSearchParams();
    const isControlsPage = pathname === '/controls';
    const activeDevice = isControlsPage ? (searchParams.get('device') || controls[0]?.id) : null;
    const [open, setOpen] = useState(true);

    useEffect(() => {
        if (isControlsPage) setOpen(true);
    }, [isControlsPage]);

    if (!controls || controls.length === 0) return null;

    return (
        <div className="pt-1">
            <button
                type="button"
                onClick={() => setOpen((prev) => !prev)}
                className="flex items-center justify-between w-full px-3 py-2 rounded-lg text-sm font-medium transition-all duration-150"
                style={{
                    color: isControlsPage ? theme.palette.text.primary : theme.palette.text.secondary,
                    backgroundColor: isControlsPage && !open ? alpha(theme.palette.primary.main, 0.12) : 'transparent',
                    borderLeft: isControlsPage && !open ? `2px solid ${theme.palette.primary.main}` : '2px solid transparent',
                    borderTop: 'none',
                    borderRight: 'none',
                    borderBottom: 'none',
                    cursor: 'pointer',
                    textAlign: 'left',
                }}
            >
                <span className="flex items-center gap-3">
                    <span style={{ color: isControlsPage ? theme.palette.primary.main : theme.palette.text.secondary }}>
                        <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                                d="M12 6V4m0 2a2 2 0 100 4m0-4a2 2 0 110 4m-6 8a2 2 0 100-4m0 4a2 2 0 110-4m0 4v2m0-6V4m6 6v10m6-2a2 2 0 100-4m0 4a2 2 0 110-4m0 4v2m0-6V4" />
                        </svg>
                    </span>
                    Manual Control
                </span>
                <svg
                    className="w-3.5 h-3.5 transition-transform duration-150"
                    style={{
                        transform: open ? 'rotate(90deg)' : 'rotate(0deg)',
                        color: theme.palette.text.secondary,
                    }}
                    fill="none"
                    stroke="currentColor"
                    viewBox="0 0 24 24"
                >
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
                </svg>
            </button>
            {open && (
                <div className="mt-1 ml-4 pl-2 space-y-0.5" style={{ borderLeft: `1px solid ${theme.palette.divider}` }}>
                    {controls.map((ctrl) => {
                        const active = isControlsPage && activeDevice === ctrl.id;
                        return (
                            <Link
                                key={ctrl.id}
                                href={`/controls?device=${encodeURIComponent(ctrl.id)}`}
                                className="flex items-center gap-2 px-2.5 py-1.5 rounded-md text-xs font-medium transition-all duration-150"
                                style={{
                                    color: active ? theme.palette.text.primary : theme.palette.text.secondary,
                                    backgroundColor: active ? alpha(theme.palette.primary.main, 0.14) : 'transparent',
                                    overflow: 'hidden',
                                    textOverflow: 'ellipsis',
                                    whiteSpace: 'nowrap',
                                }}
                                title={ctrl.description || ctrl.name}
                            >
                                <span
                                    className="w-1.5 h-1.5 rounded-full shrink-0"
                                    style={{
                                        backgroundColor: active ? theme.palette.primary.main : theme.palette.text.disabled,
                                    }}
                                />
                                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                                    {ctrl.name}
                                </span>
                            </Link>
                        );
                    })}
                </div>
            )}
        </div>
    );
}

export default function Sidebar() {
    const theme = useTheme();
    const { mode, toggleColorMode } = useColorMode();
    const pathname = usePathname();
    const router = useRouter();
    const { connected, connecting } = useConnection();
    const [testerName, setTesterName] = useState('');
    const [operator, setOperator] = useState(undefined); // undefined = not yet received
    const [companyName, setCompanyName] = useState('');
    const [hasCompanyLogo, setHasCompanyLogo] = useState(false);
    const [running, setRunning] = useState(false);
    const [shutdownOpen, setShutdownOpen] = useState(false);
    const [shuttingDown, setShuttingDown] = useState(false);
    const [shutdownError, setShutdownError] = useState('');
    const [hasManual, setHasManual] = useState(false);
    const [manualControls, setManualControls] = useState([]);
    const [setup, setSetup] = useState(null);
    const [systemInfo, setSystemInfo] = useState(null);
    const [stationLock, setStationLock] = useState(null);
    const [software, setSoftware] = useState(null);
    const [infoOpen, setInfoOpen] = useState(false);

    useEffect(() => {
        const applyBranding = (tester) => {
            if (!tester) return;
            if ('company_name' in tester) setCompanyName(tester.company_name || '');
            if ('company_logo' in tester) setHasCompanyLogo(Boolean(tester.company_logo));
            if ('has_manual' in tester) setHasManual(Boolean(tester.has_manual));
            if ('running' in tester) setRunning(Boolean(tester.running));
            if ('manual_controls' in tester) setManualControls(Array.isArray(tester.manual_controls) ? tester.manual_controls : []);
            if ('system_info' in tester) setSystemInfo(tester.system_info || null);
            if ('station_lock' in tester) setStationLock(tester.station_lock || null);
            if ('software' in tester) setSoftware(tester.software || null);
            if ('setup_required' in tester) {
                setSetup(tester.setup_required ? {
                    reason: tester.setup_reason,
                    error: tester.setup_error,
                    errors: tester.setup_errors || [],
                    detail: tester.setup_detail,
                } : null);
            }
        };
        const onTester = (data) => {
            if (data?.name) setTesterName(data.name);
            setOperator(data?.operator ?? null);
            applyBranding(data);
        };
        const onState = (data) => {
            if (data?.tester?.name) setTesterName(data.tester.name);
            setOperator(data?.tester?.operator ?? null);
            applyBranding(data?.tester);
        };
        socket.on('tester', onTester);
        socket.on('state', onState);
        return () => {
            socket.off('tester', onTester);
            socket.off('state', onState);
        };
    }, []);

    const handleLogout = () => {
        socket.emit('logout');
        if (pathname?.startsWith('/admin') || pathname?.startsWith('/dut-editor') || pathname?.startsWith('/controls')) router.push('/');
    };

    return (
        <aside
            className="flex flex-col shrink-0 h-screen"
            style={{
                width: '220px',
                backgroundColor: theme.palette.background.paper,
                borderRight: `1px solid ${theme.palette.divider}`,
            }}
        >
            <LoginDialog show={operator === null} />
            <SetupScreen setup={setup} operator={operator} testerName={testerName} onLogout={handleLogout} />

            {/* Brand */}
            <div style={{
                borderBottom: `1px solid ${theme.palette.divider}`,
                padding: hasCompanyLogo ? '1.25rem 1.25rem 1.1rem' : '1rem 1.25rem',
            }}>
                {hasCompanyLogo ? (
                    <div className="flex flex-col items-center text-center" style={{ gap: '0.65rem' }}>
                        <div style={{
                            width: '100%',
                            padding: theme.palette.mode === 'dark' ? '0.45rem 0.65rem' : 0,
                            borderRadius: theme.palette.mode === 'dark' ? '8px' : 0,
                            backgroundColor: theme.palette.mode === 'dark' ? 'rgba(255, 255, 255, 0.95)' : 'transparent',
                            border: theme.palette.mode === 'dark' ? '1px solid rgba(255, 255, 255, 0.16)' : 'none',
                            transition: 'background-color 150ms ease, padding 150ms ease',
                        }}>
                            {/* eslint-disable-next-line @next/next/no-img-element */}
                            <img
                                src="/company_logo"
                                alt={companyName || 'Company logo'}
                                style={{
                                    width: '100%',
                                    maxHeight: '56px',
                                    height: 'auto',
                                    objectFit: 'contain',
                                    display: 'block',
                                }}
                            />
                        </div>
                        <div style={{ width: '100%', minWidth: 0 }}>
                            <div style={{
                                color: theme.palette.text.primary, fontWeight: 700, fontSize: '0.875rem',
                                lineHeight: 1.25, overflow: 'hidden',
                                textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                            }}>
                                {companyName || testerName || 'HiL Framework'}
                            </div>
                            <div style={{
                                color: theme.palette.primary.main, fontSize: '0.6875rem', fontWeight: 600,
                                textTransform: 'uppercase', letterSpacing: '0.07em',
                                marginTop: '3px', overflow: 'hidden',
                                textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                            }}>
                                {companyName ? (testerName || 'Test Framework') : 'Test Framework'}
                            </div>
                        </div>
                    </div>
                ) : (
                    <div className="flex items-center gap-3">
                        <Image src="/icon.svg" alt="logo" width={34} height={34} style={{ flexShrink: 0 }} />
                        <div style={{ minWidth: 0 }}>
                            <div style={{
                                color: theme.palette.text.primary, fontWeight: 700, fontSize: '0.875rem',
                                lineHeight: 1.25, overflow: 'hidden',
                                textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                            }}>
                                {companyName || testerName || 'HiL Framework'}
                            </div>
                            <div style={{
                                color: theme.palette.primary.main, fontSize: '0.6875rem', fontWeight: 600,
                                textTransform: 'uppercase', letterSpacing: '0.07em',
                                marginTop: '2px', overflow: 'hidden',
                                textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                            }}>
                                {companyName ? (testerName || 'Test Framework') : 'Test Framework'}
                            </div>
                        </div>
                    </div>
                )}
            </div>

                {/* Nav links */}
            <nav className="flex-1 px-3 py-4 space-y-1 overflow-y-auto">
                {[...NAV, ...(operator?.role === 'admin' ? ADMIN_NAV : [])].map(({ href, label, icon }) => {
                    const active = pathname === href;
                    return (
                        <Link
                            key={href}
                            href={href}
                            className="flex items-center gap-3 px-3 py-2 rounded-lg text-sm font-medium transition-all duration-150"
                            style={{
                                color: active ? theme.palette.text.primary : theme.palette.text.secondary,
                                backgroundColor: active ? alpha(theme.palette.primary.main, 0.12) : 'transparent',
                                borderLeft: active ? `2px solid ${theme.palette.primary.main}` : '2px solid transparent',
                            }}
                        >
                            <span style={{ color: active ? theme.palette.primary.main : theme.palette.text.secondary }}>{icon}</span>
                            {label}
                        </Link>
                    );
                })}
                <Suspense fallback={null}>
                    <ManualControlsNav controls={manualControls} pathname={pathname} theme={theme} />
                </Suspense>
                {hasManual && (
                    <a
                        href="/manual"
                        target="_blank"
                        rel="noopener noreferrer"
                        className="flex items-center gap-3 px-3 py-2 rounded-lg text-sm font-medium transition-all duration-150"
                        style={{ color: theme.palette.text.secondary, borderLeft: '2px solid transparent' }}
                    >
                        <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                                d="M12 6.253v13m0-13C10.832 5.477 9.246 5 7.5 5S4.168 5.477 3 6.253v13C4.168 18.477 5.754 18 7.5 18s3.332.477 4.5 1.253m0-13C13.168 5.477 14.754 5 16.5 5c1.747 0 3.332.477 4.5 1.253v13C19.832 18.477 18.247 18 16.5 18c-1.746 0-3.332.477-4.5 1.253" />
                        </svg>
                        User manual
                    </a>
                )}
            </nav>

            <div className="px-4 py-2 flex items-center justify-between">
                <Tooltip title="Tester & System Details">
                    <IconButton
                        onClick={() => setInfoOpen(true)}
                        aria-label="Tester and System Details"
                        size="small"
                        sx={{ color: 'text.secondary' }}
                    >
                        <InfoOutlinedIcon fontSize="small" />
                    </IconButton>
                </Tooltip>
                <Tooltip title={`Switch to ${mode === 'light' ? 'dark' : 'light'} mode`}>
                    <IconButton
                        onClick={toggleColorMode}
                        aria-label={`Switch to ${mode === 'light' ? 'dark' : 'light'} mode`}
                        size="small"
                        sx={{ color: 'text.secondary' }}
                    >
                        {mode === 'light' ? <DarkModeOutlinedIcon /> : <LightModeOutlinedIcon />}
                    </IconButton>
                </Tooltip>
            </div>

            <Dialog open={infoOpen} onClose={() => setInfoOpen(false)} maxWidth="sm" fullWidth>
                <DialogTitle sx={{ fontWeight: 700, fontSize: '1.05rem' }}>
                    Tester &amp; System Details
                </DialogTitle>
                <DialogContent dividers>
                    {systemInfo ? (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem', fontSize: '0.82rem' }}>
                            {[
                                {
                                    title: 'Tester / Station',
                                    rows: [
                                        ['Name', systemInfo.tester_name],
                                        ['Part Number', systemInfo.tester_part_number],
                                        ['Revision', systemInfo.tester_revision],
                                        ['Station ID', systemInfo.station_id],
                                        ['Station S/N', systemInfo.station_serial_number],
                                        ['Hostname', systemInfo.hostname],
                                        ['Mode', systemInfo.demo_mode ? 'DEMO (Simulated)' : 'Production'],
                                        ['Started At', systemInfo.started_at],
                                    ],
                                },
                                {
                                    title: 'Software & Environment',
                                    rows: [
                                        ['Software Name', systemInfo.sw_name],
                                        ['Software P/N', systemInfo.sw_part_number],
                                        ['Software Revision', systemInfo.sw_revision],
                                        ['Framework Version', systemInfo.framework_version],
                                        ['Software Release', software?.state === 'development'
                                            ? 'Development build (not a release)'
                                            : software?.state ? `${software.version || '—'} (${software.state === 'modified' ? 'MODIFIED' : 'verified'})` : null],
                                        ['Release Hash', software?.release_hash],
                                        ['Form Version', systemInfo.report_form_version],
                                        ['Python', systemInfo.python_version],
                                        ['OS', systemInfo.os],
                                    ],
                                },
                                {
                                    title: 'Configuration & Integrity',
                                    rows: [
                                        ['Config Name', systemInfo.config_name],
                                        ['Config P/N', systemInfo.config_part_number],
                                        ['Config Revision', systemInfo.config_revision],
                                        ['DUTs Config Hash', systemInfo.config_hash],
                                        ['DUTs Modified', systemInfo.duts_updated_at],
                                        ['Station Config Hash', systemInfo.station_config_hash],
                                        ['Station Modified', systemInfo.station_config_updated_at],
                                        ['Lock Status', stationLock?.status || '—'],
                                        ['Locked By', stationLock?.locked_by],
                                        ['Locked At', stationLock?.locked_at],
                                        ['Lock Manifest Hash', stationLock?.manifest_hash],
                                    ],
                                },
                                {
                                    title: 'Classifications',
                                    rows: [
                                        ['Security Classification', systemInfo.security_classification],
                                        ['Corporate Classification', systemInfo.corporate_classification],
                                    ],
                                },
                                ...(systemInfo.drivers && Object.keys(systemInfo.drivers).length > 0 ? [{
                                    title: 'Drivers & Packages',
                                    rows: Object.entries(systemInfo.drivers),
                                }] : []),
                            ].map((section) => {
                                const visibleRows = section.rows.filter(([, v]) => v !== undefined && v !== null && String(v).trim() !== '');
                                if (!visibleRows.length) return null;
                                return (
                                    <div key={section.title}>
                                        <div style={{
                                            fontSize: '0.7rem', fontWeight: 700, textTransform: 'uppercase',
                                            letterSpacing: '0.07em', color: theme.palette.primary.main,
                                            marginBottom: '0.35rem',
                                        }}>
                                            {section.title}
                                        </div>
                                        <div style={{
                                            border: `1px solid ${theme.palette.divider}`,
                                            borderRadius: '8px',
                                            overflow: 'hidden',
                                        }}>
                                            {visibleRows.map(([label, value], idx) => (
                                                <div
                                                    key={label}
                                                    style={{
                                                        display: 'flex',
                                                        justifyContent: 'space-between',
                                                        gap: '1rem',
                                                        padding: '0.4rem 0.7rem',
                                                        borderTop: idx > 0 ? `1px solid ${theme.palette.divider}` : 'none',
                                                    }}
                                                >
                                                    <span style={{ color: theme.palette.text.secondary, flexShrink: 0 }}>{label}</span>
                                                    <span style={{
                                                        color: theme.palette.text.primary,
                                                        fontFamily: /hash|p\/n|s\/n|version|revision/i.test(label) ? 'monospace' : 'inherit',
                                                        textAlign: 'right',
                                                        wordBreak: 'break-all',
                                                    }}>
                                                        {String(value)}
                                                    </span>
                                                </div>
                                            ))}
                                        </div>
                                    </div>
                                );
                            })}
                        </div>
                    ) : (
                        <DialogContentText>System details are loading…</DialogContentText>
                    )}
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setInfoOpen(false)}>Close</Button>
                </DialogActions>
            </Dialog>

            {/* Operator info */}
            {operator && (
                <div className="px-4 py-3" style={{ borderTop: `1px solid ${theme.palette.divider}` }}>
                    <div style={{ color: theme.palette.text.secondary, fontSize: '0.65rem', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 4 }}>
                        Operator
                    </div>
                    <div style={{ minWidth: 0 }}>
                        <div style={{ color: theme.palette.text.primary, fontSize: '0.8rem', fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                            {operator.display_name || operator.username}
                        </div>
                        {operator.role === 'admin' && (
                            <Link href="/admin" style={{ color: theme.palette.primary.main, fontSize: '0.65rem', fontWeight: 600 }}>
                                Admin Panel
                            </Link>
                        )}
                    </div>
                    <button
                        onClick={handleLogout}
                        title="Log out"
                        aria-label="Log out"
                        className="flex items-center justify-center gap-2 w-full mt-2 px-3 py-1.5 rounded-md text-xs font-semibold transition-colors"
                        style={{
                            background: 'transparent', cursor: 'pointer',
                            color: theme.palette.text.secondary,
                            border: `1px solid ${theme.palette.divider}`,
                        }}
                    >
                        <svg width="14" height="14" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                                d="M17 16l4-4m0 0l-4-4m4 4H7m6 4v1a3 3 0 01-3 3H6a3 3 0 01-3-3V7a3 3 0 013-3h4a3 3 0 013 3v1" />
                        </svg>
                        Log out
                    </button>
                </div>
            )}

            {/* Connection status + Exit App */}
            <div className="px-4 py-3" style={{ borderTop: `1px solid ${theme.palette.divider}` }}>
                <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2.5 min-w-0">
                        <span
                            className="w-2 h-2 rounded-full shrink-0"
                            style={{
                                backgroundColor: connecting
                                    ? '#f59e0b'
                                    : connected
                                        ? '#10b981'
                                        : '#ef4444',
                                boxShadow: connecting
                                    ? '0 0 6px #f59e0b'
                                    : connected
                                        ? '0 0 6px #10b981'
                                        : '0 0 6px #ef4444',
                            }}
                        />
                        <span className="text-xs font-medium truncate" style={{ color: theme.palette.text.secondary }}>
                            {connecting ? 'Connecting…' : connected ? 'System Online' : 'Disconnected'}
                        </span>
                    </div>
                    <Tooltip title="Exit application (stop backend)">
                        <span>
                            <IconButton
                                size="small"
                                disabled={!connected || shuttingDown}
                                aria-label="Exit application"
                                onClick={() => { setShutdownError(''); setShutdownOpen(true); }}
                                sx={{
                                    color: 'text.secondary',
                                    '&:hover': { color: 'error.main', backgroundColor: alpha(theme.palette.error.main, 0.1) },
                                }}
                            >
                                <PowerSettingsNewIcon fontSize="small" />
                            </IconButton>
                        </span>
                    </Tooltip>
                </div>
            </div>

            <Dialog open={shutdownOpen} onClose={() => !shuttingDown && setShutdownOpen(false)} maxWidth="xs" fullWidth>
                <DialogTitle>Exit Application</DialogTitle>
                <DialogContent>
                    <DialogContentText>
                        {running
                            ? 'A test run is currently in progress and will be aborted. Stop the tester backend and exit?'
                            : 'This will stop the tester backend process. You can close the browser tab afterwards.'}
                    </DialogContentText>
                    {shutdownError && (
                        <DialogContentText color="error" sx={{ mt: 1 }}>
                            {shutdownError}
                        </DialogContentText>
                    )}
                </DialogContent>
                <DialogActions>
                    <Button disabled={shuttingDown} onClick={() => setShutdownOpen(false)}>Cancel</Button>
                    <Button
                        color="error"
                        variant="contained"
                        disabled={shuttingDown}
                        onClick={async () => {
                            setShuttingDown(true);
                            setShutdownError('');
                            try {
                                const resp = await axios.post('/api/app/shutdown', { force: running }, { validateStatus: () => true });
                                if (resp.status >= 400) {
                                    setShutdownError(resp.data?.error || `Shutdown failed (HTTP ${resp.status})`);
                                    setShuttingDown(false);
                                } else {
                                    setShutdownOpen(false);
                                }
                            } catch (err) {
                                setShutdownError(err?.message || 'Shutdown request failed');
                                setShuttingDown(false);
                            }
                        }}
                    >
                        {shuttingDown ? 'Stopping…' : 'Exit Application'}
                    </Button>
                </DialogActions>
            </Dialog>
        </aside>
    );
}

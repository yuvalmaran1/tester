'use client';
import DarkModeOutlinedIcon from '@mui/icons-material/DarkModeOutlined';
import LightModeOutlinedIcon from '@mui/icons-material/LightModeOutlined';
import { IconButton, Tooltip } from '@mui/material';
import { alpha, useTheme } from '@mui/material/styles';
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
        label: 'Tests',
        icon: (
            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                    d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z" />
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
    const [hasManual, setHasManual] = useState(false);
    const [manualControls, setManualControls] = useState([]);
    const [setup, setSetup] = useState(null);

    useEffect(() => {
        const applyBranding = (tester) => {
            if (!tester) return;
            if ('company_name' in tester) setCompanyName(tester.company_name || '');
            if ('company_logo' in tester) setHasCompanyLogo(Boolean(tester.company_logo));
            if ('has_manual' in tester) setHasManual(Boolean(tester.has_manual));
            if ('manual_controls' in tester) setManualControls(Array.isArray(tester.manual_controls) ? tester.manual_controls : []);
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
            <div style={{ borderBottom: `1px solid ${theme.palette.divider}`, padding: '1rem 1.25rem' }}>
                <div className="flex items-center gap-3">
                    {hasCompanyLogo ? (
                        // eslint-disable-next-line @next/next/no-img-element
                        <img src="/company_logo" alt={companyName || 'Company logo'}
                            style={{ width: 34, height: 34, objectFit: 'contain', flexShrink: 0 }} />
                    ) : (
                        <Image src="/icon.svg" alt="logo" width={34} height={34} style={{ flexShrink: 0 }} />
                    )}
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

            <div className="px-4 py-2 flex justify-end">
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

            {/* Connection status */}
            <div className="px-4 py-4" style={{ borderTop: `1px solid ${theme.palette.divider}` }}>
                <div className="flex items-center gap-2.5">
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
                    <span className="text-xs font-medium" style={{ color: theme.palette.text.secondary }}>
                        {connecting ? 'Connecting…' : connected ? 'System Online' : 'Disconnected'}
                    </span>
                </div>
            </div>
        </aside>
    );
}

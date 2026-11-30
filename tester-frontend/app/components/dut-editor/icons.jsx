'use client';

const P = ({ children, fill }) => (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2}
        strokeLinecap="round" strokeLinejoin="round" width="100%" height="100%" aria-hidden="true">
        {children}
        {fill}
    </svg>
);

const PATHS = {
    dut: <><rect x="5" y="5" width="14" height="14" rx="2" /><rect x="9" y="9" width="6" height="6" /><path d="M9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3" /></>,
    folder: <path d="M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2z" />,
    suite: <><path d="M12 3l9 5-9 5-9-5 9-5z" /><path d="M3 13l9 5 9-5" /></>,
    program: <><path d="M8 6h12M8 12h12M8 18h12" /><path d="M3 5l2 1-2 1zM3 11l2 1-2 1zM3 17l2 1-2 1z" fill="currentColor" /></>,
    ref: <><path d="M10 14a4 4 0 005.66 0l3-3a4 4 0 00-5.66-5.66l-1 1" /><path d="M14 10a4 4 0 00-5.66 0l-3 3a4 4 0 005.66 5.66l1-1" /></>,
    setup: <><path d="M5 12h14M13 6l6 6-6 6" /><path d="M5 5v14" /></>,
    cleanup: <><path d="M19 12H5M11 6l-6 6 6 6" /><path d="M19 5v14" /></>,
    sn: <path d="M4 6v12M7 6v12M10 6v12M14 6v12M16 6v12M20 6v12" />,
    numeric: <path d="M5 9h14M5 15h14M10 4L8 20M16 4l-2 16" />,
    string: <><path d="M4 18l4-12 4 12M5.5 14h5" /><path d="M15 12.5a2.5 2.5 0 115 0V18M20 15h-2.5a2.5 2.5 0 100 3H20" /></>,
    bool: <><rect x="2" y="7" width="20" height="10" rx="5" /><circle cx="16" cy="12" r="3" fill="currentColor" /></>,
    passfail: <><circle cx="12" cy="12" r="9" /><path d="M8 12l3 3 5-6" /></>,
    numeric2d: <><path d="M3 3v18h18" /><path d="M7 15l4-5 3 3 5-7" /></>,
    custom: <><rect x="4" y="4" width="16" height="16" rx="3" /><path d="M9 9h6v6H9z" /></>,
    unknown: <><circle cx="12" cy="12" r="9" /><path d="M9.5 9a2.5 2.5 0 114 2c-1 .6-1.5 1.2-1.5 2.5M12 17h.01" /></>,
    plus: <path d="M12 5v14M5 12h14" />,
    trash: <path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" />,
    dup: <><rect x="8" y="8" width="12" height="12" rx="2" /><path d="M16 8V6a2 2 0 00-2-2H6a2 2 0 00-2 2v8a2 2 0 002 2h2" /></>,
    up: <path d="M12 19V5M5 12l7-7 7 7" />,
    down: <path d="M12 5v14M19 12l-7 7-7-7" />,
    undo: <><path d="M9 14L4 9l5-5" /><path d="M4 9h11a5 5 0 010 10h-4" /></>,
    redo: <><path d="M15 14l5-5-5-5" /><path d="M20 9H9a5 5 0 000 10h4" /></>,
    expand: <path d="M7 15l5 5 5-5M7 9l5-5 5 5" />,
    collapse: <path d="M7 20l5-5 5 5M7 4l5 5 5-5" />,
    caret: <path d="M6 9l6 6 6-6" />,
    chevron: <path d="M9 5l7 7-7 7" />,
    file: <><path d="M14 3H6a2 2 0 00-2 2v14a2 2 0 002 2h12a2 2 0 002-2V9z" /><path d="M14 3v6h6" /></>,
    editor: <><path d="M4 5h6M4 5v14M4 12h6M4 19h6" /><rect x="12" y="3" width="8" height="4" rx="1" /><rect x="12" y="10" width="8" height="4" rx="1" /><rect x="12" y="17" width="8" height="4" rx="1" /></>,
};

export function Icon({ name, size = 16, color, style }) {
    return (
        <span style={{ width: size, height: size, display: 'inline-flex', flexShrink: 0, color, ...style }}>
            <P>{PATHS[name] || PATHS.unknown}</P>
        </span>
    );
}

// Mid-tone colours that read well on both the light and the dark theme
export const TYPE_META = {
    dut: { color: '#0ea5e9', label: 'DUT' },
    folder: { color: '#64748b', label: 'Folder' },
    testcase: { color: '#3b82f6', label: 'Test case' },
    suite: { color: '#8b5cf6', label: 'Test suite' },
    program: { color: '#10b981', label: 'Program' },
    ref: { color: '#14b8a6', label: 'Suite reference' },
    setup: { color: '#94a3b8', label: 'Setup' },
    cleanup: { color: '#94a3b8', label: 'Cleanup' },
    sn: { color: '#d946ef', label: 'SN generator' },
    numeric: { color: '#3b82f6', label: 'Numeric' },
    string: { color: '#ec4899', label: 'String' },
    bool: { color: '#f59e0b', label: 'Bool' },
    passfail: { color: '#22c55e', label: 'Pass/Fail' },
    numeric2d: { color: '#f97316', label: 'Numeric 2D' },
    custom: { color: '#a855f7', label: 'Custom' },
    unknown: { color: '#ef4444', label: 'Unknown class' },
};

export const LEGEND = ['dut', 'suite', 'program', 'ref', 'setup', 'cleanup', 'sn', 'numeric', 'string', 'bool', 'passfail', 'numeric2d'];

export const typeMeta = (t) => TYPE_META[t] || TYPE_META.custom;

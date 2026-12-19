// Program / run kinds (duts.json `kind`, runs.run_kind). Keep in sync with
// tester/TestProgram.py RUN_KINDS / RUN_KIND_LABELS.
export const RUN_KINDS = ['production', 'calibration', 'self_test', 'verification'];

export const RUN_KIND_LABELS = {
    production: 'Production',
    calibration: 'Calibration',
    self_test: 'Self-test',
    verification: 'Verification',
};

export const RUN_KIND_COLORS = {
    production: { bg: 'rgba(148,163,184,0.14)', color: '#94a3b8' },
    calibration: { bg: 'rgba(245,158,11,0.16)', color: '#d97706' },
    self_test: { bg: 'rgba(56,189,248,0.16)', color: '#0ea5e9' },
    verification: { bg: 'rgba(139,92,246,0.16)', color: '#8b5cf6' },
};

export const runKindOf = (kind) => (kind && RUN_KIND_LABELS[kind] ? kind : 'production');
export const runKindLabel = (kind) => RUN_KIND_LABELS[runKindOf(kind)];

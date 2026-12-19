'use client';
import { RUN_KIND_COLORS, runKindLabel, runKindOf } from '../runKinds';

/** Small pill showing a program/run kind; production is shown muted. */
export default function RunKindBadge({ kind, size = 'small' }) {
    const k = runKindOf(kind);
    const c = RUN_KIND_COLORS[k];
    return (
        <span
            title={`Run kind: ${runKindLabel(k)}`}
            style={{
                display: 'inline-block', background: c.bg, color: c.color, borderRadius: 4,
                fontSize: size === 'small' ? '0.68rem' : '0.75rem', fontWeight: 600,
                padding: '1px 6px', whiteSpace: 'nowrap',
            }}
        >
            {runKindLabel(k)}
        </span>
    );
}

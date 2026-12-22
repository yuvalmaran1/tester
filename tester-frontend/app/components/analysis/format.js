// Number formats of the Analysis page. Values arrive in full precision; `decimals` is the test's
// display setting and `stat_decimals` adds the digits needed to see its spread.
export const fmt = (v, decimals) => {
    if (v == null) return '–';
    return decimals != null ? v.toFixed(decimals) : String(Number(v.toPrecision(5)));
};

export const sig = (v, digits = 3) => (v == null ? '–' : String(Number(v.toPrecision(digits))));

/** A share as a percentage that never rounds a real difference away to 0 % or 100 %. */
export const pct = (x) => {
    if (x == null) return '–';
    const v = x * 100;
    if (v === 0 || v === 100) return `${v} %`;
    if (v < 0.1) return '< 0.1 %';
    if (v > 99.9) return '> 99.9 %';
    return `${v.toFixed(1)} %`;
};

export const duration = (s) => {
    if (s == null) return '–';
    if (s < 100) return `${s < 10 ? s.toFixed(1) : Math.round(s)} s`;
    return s < 6000 ? `${Math.floor(s / 60)} min ${Math.round(s % 60)} s` : `${(s / 3600).toFixed(1)} h`;
};

/** Axis range that shows the data and the limits close enough to keep it readable. */
export const valueRange = (lo, hi, limits) => {
    const span = hi - lo || Math.abs(hi) * 0.02 || 1;
    let [a, b] = [lo, hi];
    const shown = limits.filter((l) => l.value != null && l.value >= lo - 6 * span && l.value <= hi + 6 * span);
    shown.forEach((l) => { a = Math.min(a, l.value); b = Math.max(b, l.value); });
    const pad = (b - a || span) * 0.06;
    return { domain: [a - pad, b + pad], shown };
};

/** Round tick values inside a range. */
export const ticks = ([lo, hi], count = 5) => {
    if (!(hi > lo)) return [lo];
    const raw = (hi - lo) / count;
    const mag = 10 ** Math.floor(Math.log10(raw));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw * 0.999);
    const out = [];
    for (let i = Math.ceil(lo / step - 1e-9); i * step <= hi + step * 1e-9; i += 1) out.push(Number((i * step).toPrecision(12)));
    return out;
};

export const parseTime = (t) => new Date(String(t || '').slice(0, 23).replace(' ', 'T'));
export const shortDate = (ms) => new Date(ms).toLocaleDateString(undefined, { day: 'numeric', month: 'short' });

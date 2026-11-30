'use client';
import { useEffect, useRef } from 'react';
import { Icon, typeMeta } from './icons';

/**
 * Small context/dropdown menu.
 * items: {header} | {divider: true} | {icon, iconColor, label, kbd, disabled, onClick}
 */
export default function PopupMenu({ items, x, y, onClose, label = 'Menu' }) {
    const ref = useRef(null);

    useEffect(() => {
        const onDown = (e) => { if (ref.current && !ref.current.contains(e.target)) onClose(); };
        const onKey = (e) => { if (e.key === 'Escape') onClose(); };
        document.addEventListener('mousedown', onDown);
        document.addEventListener('keydown', onKey);
        return () => {
            document.removeEventListener('mousedown', onDown);
            document.removeEventListener('keydown', onKey);
        };
    }, [onClose]);

    useEffect(() => {
        // Keep the menu inside the viewport
        const el = ref.current;
        if (!el) return;
        const r = el.getBoundingClientRect();
        if (r.right > window.innerWidth - 8) el.style.left = `${Math.max(8, window.innerWidth - r.width - 8)}px`;
        if (r.bottom > window.innerHeight - 8) el.style.top = `${Math.max(8, window.innerHeight - r.height - 8)}px`;
    }, [x, y]);

    return (
        <div ref={ref} className="dte-menu" role="menu" aria-label={label} style={{ left: x, top: y }}>
            {items.map((it, i) => {
                if (it.header) {
                    return (
                        <div key={i} style={{
                            fontSize: '0.62rem', textTransform: 'uppercase', letterSpacing: '0.07em',
                            color: 'var(--text-muted)', padding: '6px 10px 2px',
                        }}>{it.header}</div>
                    );
                }
                if (it.divider) return <hr key={i} style={{ border: 'none', borderTop: '1px solid var(--border)', margin: '4px 0' }} />;
                return (
                    <button key={i} type="button" role="menuitem" className="dte-mi" disabled={it.disabled}
                        onClick={() => { onClose(); it.onClick(); }}>
                        {it.icon && <Icon name={it.icon} size={15} color={it.iconColor ?? typeMeta(it.icon).color} />}
                        <span style={{ flex: 1 }}>{it.label}</span>
                        {it.kbd && <kbd style={{ color: 'var(--text-muted)', fontSize: '0.65rem', fontFamily: 'inherit' }}>{it.kbd}</kbd>}
                    </button>
                );
            })}
        </div>
    );
}

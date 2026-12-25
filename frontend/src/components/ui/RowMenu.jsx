import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Ellipsis } from 'lucide-react';
import IconButton from './IconButton';

const GAP = 6;
const MARGIN = 8;

/**
 * Everything a row can do that is not worth a permanent button.
 *
 * Thirteen missions used to carry 156 buttons. Nothing was removed by moving
 * the rare ones in here, only the cost of looking past them.
 *
 * Portalled, like Picker, so a scrolling panel cannot cut it off.
 */
export default function RowMenu({ label, items }) {
  const [open, setOpen] = useState(false);
  const [box, setBox] = useState(null);
  const trigger = useRef(null);
  const menu = useRef(null);

  // `refocus` only when the keyboard closed it: a click elsewhere has already
  // said where the person is going.
  const close = (refocus) => {
    setOpen(false);
    if (refocus) trigger.current?.querySelector('button')?.focus();
  };

  useLayoutEffect(() => {
    if (!open) return undefined;
    const r = trigger.current.getBoundingClientRect();
    const height = menu.current?.offsetHeight || 0;
    const up = r.bottom + GAP + height > window.innerHeight && r.top > height + GAP;
    setBox({
      right: Math.max(MARGIN, window.innerWidth - r.right),
      ...(up ? { bottom: window.innerHeight - r.top + GAP } : { top: r.bottom + GAP }),
    });
    menu.current?.querySelector('[role="menuitem"]')?.focus({ preventScroll: true });

    const onDown = (e) => {
      if (!menu.current?.contains(e.target) && !trigger.current?.contains(e.target)) close(false);
    };
    // The row moves and a fixed menu does not, so it goes rather than
    // floating beside a different mission.
    const onMove = () => close(false);
    document.addEventListener('mousedown', onDown);
    window.addEventListener('scroll', onMove, true);
    window.addEventListener('resize', onMove);
    return () => {
      document.removeEventListener('mousedown', onDown);
      window.removeEventListener('scroll', onMove, true);
      window.removeEventListener('resize', onMove);
    };
  }, [open]);

  const onKeyDown = (e) => {
    if (e.key === 'Escape' || e.key === 'Tab') {
      e.preventDefault();
      e.stopPropagation();
      close(true);
      return;
    }
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (!step) return;
    e.preventDefault();
    const all = [...menu.current.querySelectorAll('[role="menuitem"]')];
    all[(all.indexOf(document.activeElement) + step + all.length) % all.length]?.focus();
  };

  return (
    <span ref={trigger} className="inline-flex">
      <IconButton label={label} icon={Ellipsis} size={15} aria-haspopup="menu" aria-expanded={open}
        onClick={() => setOpen((v) => !v)} />
      {open && createPortal(
        <div
          ref={menu}
          role="menu"
          aria-label={label}
          onKeyDown={onKeyDown}
          // A portal still bubbles through the React tree, and the row
          // underneath may be a button itself.
          onClick={(e) => e.stopPropagation()}
          style={{ position: 'fixed', ...(box || { top: 0, right: 0, visibility: 'hidden' }) }}
          className="z-[90] min-w-[190px] py-1 rounded-tile bg-bat-surface ring-1 ring-bat-line-strong shadow-lift"
        >
          {items.filter(Boolean).map(({ text, label: name, icon: Icon, tone, onSelect }) => (
            <button
              key={text}
              type="button"
              role="menuitem"
              aria-label={name}
              onClick={() => { close(true); onSelect(); }}
              className={`w-full flex items-center gap-3 px-3.5 min-h-[44px] sm:min-h-[34px] text-left text-sm
                hover:bg-bat-raised focus:bg-bat-raised focus:outline-none
                ${tone === 'danger' ? 'text-signal-late' : 'text-ink-muted hover:text-ink focus:text-ink'}`}
            >
              <Icon size={14} aria-hidden="true" className="shrink-0" /> {text}
            </button>
          ))}
        </div>,
        document.body,
      )}
    </span>
  );
}

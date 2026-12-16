import React from 'react';

/**
 * Every button in this app was hand-rolled Tailwind, so no two agreed on
 * height, radius, press behaviour or disabled state — which is most of why
 * the screens read as assembled rather than designed.
 *
 * `tone` follows the same colour roles as everything else: self for the one
 * action a screen wants, steady for habits and the ordinary middle, ghost for everything
 * secondary, danger for destruction.
 */
const TONES = {
  self: 'bg-signal-self text-bat-bg hover:brightness-110 shadow-tile',
  steady: 'bg-signal-steady text-bat-bg hover:brightness-110 shadow-tile',
  // Full-strength ink and a visible edge. At 10px, uppercase and tracked
  // wide, muted grey on a raised panel inside a dark surface was legible in
  // theory and invisible in practice — the Categories and Import buttons
  // could not be found by somebody who knew they were there.
  ghost: 'bg-bat-raised text-ink ring-1 ring-bat-line-strong hover:bg-white/[0.06] hover:ring-ink-faint',
  danger: 'bg-transparent text-signal-late ring-1 ring-signal-late/40 hover:bg-signal-late/10 hover:ring-signal-late/70',
};

// A 33px button is a comfortable mouse target and a poor thumb one. The
// height grows on a touchscreen only, so the desktop keeps its density.
const SIZES = {
  sm: 'px-2.5 py-1 min-h-[40px] sm:min-h-0 text-[10px]',
  md: 'px-4 py-2 min-h-[44px] sm:min-h-0 text-[11px]',
};

export default function Button({
  tone = 'ghost', size = 'md', type = 'button', className = '', children, ...rest
}) {
  return (
    <button
      type={type}
      className={`inline-flex items-center justify-center gap-1.5 rounded-chip font-mono font-bold
        uppercase tracking-widest transition-all duration-200 ease-soft
        active:scale-[0.97] disabled:opacity-40 disabled:pointer-events-none
        focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-self/60
        ${TONES[tone] || TONES.ghost} ${SIZES[size] || SIZES.md} ${className}`}
      {...rest}
    >
      {children}
    </button>
  );
}

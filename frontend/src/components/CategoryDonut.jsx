import React, { useMemo } from 'react';
import { formatMinor } from '../utils/money';

/**
 * A month's spending as a ring.
 *
 * The ranked list below this answers "how much on what" precisely. The ring
 * answers the question you actually have when you open the screen — is one
 * thing eating the month? — and it answers it before you have read a single
 * number. That is the whole reason it is here, and it is why it sits above
 * the list rather than replacing it.
 *
 * Seven slices at most. A ring with fourteen wedges is a colour-matching
 * puzzle, not a chart: the eye cannot rank slices smaller than a few percent
 * and the hues stop being tellable apart. Everything past the sixth is folded
 * into one honest grey "Other" that is named and counted, never dropped.
 */

// Fixed order, never cycled: the same category keeps its colour as the
// filter changes, so a month-to-month comparison is not re-learning the key.
// Validated as a categorical palette against this app's panel surface —
// every pair clears the colour-vision separation floor, and each slice is
// named in the list beneath, so identity never rests on hue alone.
export const SLICE_COLOURS = [
  '#338ced', '#e76624', '#00a888', '#d28e05', '#e24d8b', '#0aac23',
];
export const OTHER_COLOUR = '#7a7a8a';

const MAX_SLICES = SLICE_COLOURS.length;

/** The slices to draw, and the colour each row in the list should wear. */
export function sliceUp(categories) {
  const rows = [...categories].sort((a, b) => b.amount_minor - a.amount_minor);
  const head = rows.slice(0, MAX_SLICES).map((c, i) => ({
    key: c.category_id ?? 'none',
    name: c.name,
    icon: c.icon,
    amount_minor: c.amount_minor,
    colour: SLICE_COLOURS[i],
  }));
  const tail = rows.slice(MAX_SLICES);
  if (!tail.length) return head;
  return [...head, {
    key: '__other',
    name: `Other (${tail.length})`,
    amount_minor: tail.reduce((t, c) => t + c.amount_minor, 0),
    colour: OTHER_COLOUR,
  }];
}

const SIZE = 180;
const RADIUS = 66;
const THICKNESS = 20;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;
// A gap in the surface colour between wedges. Two touching fills read as one
// shape, and the boundary is exactly where the eye is trying to judge size.
const GAP = 3;

export default function CategoryDonut({ categories = [], total, currency, label }) {
  const slices = useMemo(() => sliceUp(categories), [categories]);
  const sum = slices.reduce((t, s) => t + s.amount_minor, 0);

  if (!slices.length || sum <= 0) return null;

  let cursor = 0;
  const arcs = slices.map((s) => {
    const share = s.amount_minor / sum;
    const length = Math.max(0, share * CIRCUMFERENCE - GAP);
    const arc = { ...s, share, length, offset: cursor };
    cursor += share * CIRCUMFERENCE;
    return arc;
  });

  return (
    <div className="flex justify-center" data-testid="finance-donut">
      <svg
        width={SIZE} height={SIZE} viewBox={`0 0 ${SIZE} ${SIZE}`}
        role="img"
        aria-label={`${label}: ${arcs.map((a) => `${a.name} ${Math.round(a.share * 100)}%`).join(', ')}`}
      >
        <g transform={`rotate(-90 ${SIZE / 2} ${SIZE / 2})`}>
          {arcs.map((a) => (
            <circle
              key={a.key}
              data-testid={`finance-donut-slice-${a.key}`}
              cx={SIZE / 2} cy={SIZE / 2} r={RADIUS}
              fill="none"
              stroke={a.colour}
              strokeWidth={THICKNESS}
              strokeDasharray={`${a.length} ${CIRCUMFERENCE - a.length}`}
              strokeDashoffset={-a.offset}
            >
              <title>{`${a.name} — ${formatMinor(a.amount_minor, currency)} (${Math.round(a.share * 100)}%)`}</title>
            </circle>
          ))}
        </g>
        {/* The figure goes in the hole. A ring with an empty middle wastes
            the one place on the chart the eye lands first. */}
        <text x={SIZE / 2} y={SIZE / 2 - 4} textAnchor="middle"
              className="fill-ink font-mono text-[15px] tabular-nums">
          {formatMinor(total, currency)}
        </text>
        <text x={SIZE / 2} y={SIZE / 2 + 13} textAnchor="middle"
              className="fill-ink-faint font-mono text-[9px] uppercase tracking-[0.14em]">
          {label}
        </text>
      </svg>
    </div>
  );
}

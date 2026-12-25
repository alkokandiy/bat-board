import React from 'react';

export const NO_CATEGORY = '🏷️';

/** What to draw for a category. The server decides; this only has a last resort. */
export const iconOf = (cat) => cat?.shown_icon || cat?.icon || NO_CATEGORY;

const SIZES = {
  md: 'h-10 w-10 text-[22px]',
  sm: 'h-8 w-8 text-lg',
};

/**
 * The picture at the front of a money row, big enough to be found by eye.
 *
 * `colour` rings it in the colour of its slice of the chart, so the row and
 * the slice are matched without a separate key.
 */
export default function IconTile({ icon, size = 'md', colour }) {
  return (
    <span
      aria-hidden="true"
      className={`shrink-0 inline-flex items-center justify-center rounded-tile bg-bat-raised
        leading-none ${SIZES[size]}`}
      style={colour ? { boxShadow: `inset 0 0 0 2px ${colour}` } : undefined}
    >
      {icon || NO_CATEGORY}
    </span>
  );
}

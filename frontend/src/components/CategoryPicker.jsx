import React, { useEffect, useMemo, useRef, useState } from 'react';
import { ChevronLeft } from 'lucide-react';

/**
 * Picking a category by tapping it, not by hunting through a dropdown.
 *
 * A dropdown is a list of names in whatever order the database returned them,
 * read one line at a time through a slot the height of one line. With sixty
 * categories that is the single slowest step in recording anything, and this
 * is a screen somebody uses several times a day.
 *
 * A grid is faster for the same reason a keyboard is faster than an alphabet
 * on a wheel: every option has a fixed position, so finding one becomes
 * recognition rather than reading. The emoji carries most of that recognition
 * once the position is learned, which is why the starter set gives every line
 * one.
 *
 * Tapping a parent opens its subcategories in place. The parent stays
 * choosable at the top of that second screen — "Food" is a complete answer
 * when you have not decided whether it was lunch or a snack, and forcing a
 * subcategory would mean inventing one or lying.
 */
export default function CategoryPicker({ categories, value, onChange, label = 'Category' }) {
  // Which parent is open. Null is the top grid.
  const [openId, setOpenId] = useState(null);
  const gridRef = useRef(null);

  const parents = useMemo(
    () => categories.filter((c) => !c.parent_id),
    [categories],
  );
  const childrenOf = useMemo(() => {
    const map = new Map();
    for (const c of categories) {
      if (!c.parent_id) continue;
      if (!map.has(c.parent_id)) map.set(c.parent_id, []);
      map.get(c.parent_id).push(c);
    }
    return map;
  }, [categories]);

  const selected = categories.find((c) => String(c.id) === String(value)) || null;

  // Opening on the chosen row's own parent: coming back to a form that says
  // "Lunch" and showing the top grid makes you find it again to change it.
  useEffect(() => {
    if (selected?.parent_id) setOpenId(selected.parent_id);
  }, [selected?.parent_id]);

  const open = openId ? categories.find((c) => String(c.id) === String(openId)) : null;
  const kids = open ? (childrenOf.get(open.id) || []) : [];
  const showing = open ? kids : parents;

  const choose = (cat) => {
    const already = String(cat.id) === String(value);
    // Tapping the chosen one again clears it, so a category put on by mistake
    // does not need a separate control to take off.
    onChange(already ? '' : String(cat.id));
  };

  const openParent = (cat) => {
    setOpenId(cat.id);
    onChange(String(cat.id));   // the parent is a complete answer on its own
  };

  return (
    <div data-testid="category-picker">
      <div className="flex items-center gap-2 mb-1.5">
        {open ? (
          <button type="button" aria-label="Back to all categories"
                  onClick={() => setOpenId(null)}
                  className="flex items-center gap-1 text-[10px] font-mono uppercase
                    tracking-[0.14em] text-ink-muted hover:text-ink transition-colors">
            <ChevronLeft size={12} /> {open.icon} {open.name}
          </button>
        ) : (
          <span className="text-[10px] font-mono uppercase tracking-[0.14em] text-ink-faint">
            {label}
          </span>
        )}
        {selected && (
          <span className="ml-auto text-[10px] font-mono text-ink-muted"
                data-testid="category-picker-chosen">
            {selected.icon} {selected.name}
          </span>
        )}
      </div>

      {showing.length === 0 ? (
        <p className="py-3 text-center text-[11px] text-ink-faint">
          No categories yet.
        </p>
      ) : (
        <div
          ref={gridRef}
          role="group"
          aria-label={label}
          className="grid grid-cols-4 sm:grid-cols-6 gap-1.5"
        >
          {open && (
            <Tile
              cat={open}
              chosen={String(open.id) === String(value)}
              onClick={() => choose(open)}
              hint="itself"
            />
          )}
          {showing.map((c) => {
            const hasKids = (childrenOf.get(c.id) || []).length > 0;
            return (
              <Tile
                key={c.id}
                cat={c}
                chosen={String(c.id) === String(value)}
                hasKids={hasKids}
                onClick={() => (hasKids && !open ? openParent(c) : choose(c))}
              />
            );
          })}
        </div>
      )}
    </div>
  );
}

function Tile({ cat, chosen, hasKids, onClick, hint }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={chosen}
      data-testid={`category-tile-${cat.id}`}
      data-haskids={hasKids || undefined}
      title={cat.name}
      className={`relative flex flex-col items-center justify-center gap-0.5 rounded-tile
        px-1 py-2 min-h-[3.75rem] ring-1 transition-colors
        ${chosen
          ? 'bg-bat-raised ring-signal-late text-ink'
          : 'bg-bat-surface ring-bat-line text-ink-muted hover:text-ink hover:ring-bat-line-strong'}`}
    >
      <span className="text-base leading-none" aria-hidden>{cat.icon || '•'}</span>
      <span className="w-full truncate text-center text-[9px] leading-tight">
        {hint ? `${cat.name}` : cat.name}
      </span>
      {hasKids && (
        // A dot, not a chevron: at this size a chevron is a smudge, and the
        // only thing it has to say is "there is more behind this one".
        <span aria-hidden
              className="absolute top-1 right-1 h-1 w-1 rounded-full bg-ink-faint" />
      )}
    </button>
  );
}

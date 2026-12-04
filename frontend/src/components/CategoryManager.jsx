import React, { useMemo, useState } from 'react';
import { ChevronRight, Plus, Sparkles, Trash2, X } from 'lucide-react';
import { api } from '../utils/api';
import { Button, fieldClass } from './ui';

/**
 * Shaping the category tree: adding, renaming, re-emojiing, putting away.
 *
 * Two things here are load-bearing rather than cosmetic.
 *
 * **Deleting never deletes.** It archives, so every record filed under a
 * category keeps reading its name for ever. The button says "Remove" and the
 * line underneath says what that actually does, because a person who believes
 * they destroyed a year of history will not use the button again.
 *
 * **Renaming is not propagated, it is simply true.** A record points at the
 * category by id, so changing the name here changes what every past record
 * says it was for, with nothing to sweep and nothing to go wrong.
 */

// A small, opinionated set. Enough to label most things in two taps, and short
// enough to scan — a full emoji keyboard here would be a worse dropdown.
const EMOJI = [
  '🍜', '🍛', '🍲', '🥐', '☕', '🍫', '🛒', '🍽️', '🛵',
  '🚕', '🚖', '⛽', '🚌', '🚗', '🅿️', '🔧',
  '🏠', '🔑', '💡', '🚿', '🔥', '🌐', '📱', '🛠️', '🛋️',
  '🛍️', '👕', '👟', '💻', '🧻', '🎁', '💈',
  '💊', '💉', '🩺', '🦷', '🏋️', '🛡️',
  '🎓', '📚', '📖', '🏫', '🧰',
  '🎬', '🍿', '🎮', '🎸', '✈️', '🎟️', '📺',
  '👨‍👩‍👧', '❤️', '🧸', '🐾', '🤲',
  '🏦', '🧾', '📉', '🏛️', '💼', '🎯', '🏪', '📈', '↩️',
  '💎', '⭐', '❓',
];

export default function CategoryManager({ categories, kind: initialKind = 'expense',
                                          onChanged, onClose }) {
  const [kind, setKind] = useState(initialKind);
  const [openId, setOpenId] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const mine = useMemo(() => categories.filter((c) => c.kind === kind), [categories, kind]);
  const parents = useMemo(() => mine.filter((c) => !c.parent_id), [mine]);
  const kidsOf = (id) => mine.filter((c) => String(c.parent_id) === String(id));

  const run = async (fn) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
      await onChanged?.();
    } catch (err) {
      setError(err.message || 'That did not save.');
    } finally {
      setBusy(false);
    }
  };

  const open = openId ? mine.find((c) => String(c.id) === String(openId)) : null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-md"
         onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Categories"
        data-testid="category-manager"
        className="w-full max-w-xl max-h-[90vh] overflow-y-auto rounded-card
          bg-gradient-to-b from-bat-surface to-bat-bg ring-1 ring-bat-line-strong
          shadow-lift animate-rise-in"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-3 px-5 py-3.5 border-b border-white/[0.04]">
          <h2 className="text-[11px] font-mono uppercase tracking-[0.14em] text-ink-muted">
            {open ? `${open.icon || ''} ${open.name}` : 'Categories'}
          </h2>
          <button type="button" onClick={onClose} aria-label="Close categories"
                  className="text-ink-faint hover:text-ink transition-colors">
            <X size={14} />
          </button>
        </div>

        <div className="p-4 space-y-4">
          {!open && (
            <div className="flex gap-1">
              {[['expense', 'Spending'], ['income', 'Earning']].map(([id, label]) => (
                <button key={id} type="button" onClick={() => setKind(id)}
                        aria-pressed={kind === id}
                        data-testid={`category-kind-${id}`}
                        className={`rounded-chip px-3 py-1.5 text-[10px] font-mono uppercase
                          tracking-widest transition-colors ${kind === id
                            ? 'bg-bat-raised text-ink ring-1 ring-bat-line-strong'
                            : 'text-ink-faint hover:text-ink-muted'}`}>
                  {label}
                </button>
              ))}
            </div>
          )}

          {error && (
            <div role="alert" className="rounded-chip bg-signal-late/10 ring-1 ring-signal-late/30
              px-3 py-2 text-[11px] text-signal-late">{error}</div>
          )}

          {open ? (
            <>
              <button type="button" onClick={() => setOpenId(null)}
                      className="text-[10px] font-mono uppercase tracking-[0.14em]
                        text-ink-muted hover:text-ink transition-colors">
                ← All categories
              </button>
              <Row cat={open} busy={busy} run={run} />
              <div data-testid="category-children" className="space-y-1">
                {kidsOf(open.id).map((c) => (
                  <Row key={c.id} cat={c} busy={busy} run={run} nested />
                ))}
              </div>
              <AddRow kind={kind} parentId={open.id} busy={busy} run={run}
                      label={`Add under ${open.name}`} />
            </>
          ) : (
            <>
              <div data-testid="category-list" className="space-y-1">
                {parents.map((c) => (
                  <Row key={c.id} cat={c} busy={busy} run={run}
                       childCount={kidsOf(c.id).length}
                       onOpen={() => setOpenId(c.id)} />
                ))}
              </div>
              <AddRow kind={kind} parentId={null} busy={busy} run={run}
                      label="Add a category" />

              {parents.length === 0 && (
                <Button tone="primary" size="md" disabled={busy}
                        data-testid="plant-defaults"
                        onClick={() => run(() => api.plantDefaultCategories())}>
                  <Sparkles size={14} /> Start me off with the usual ones
                </Button>
              )}
            </>
          )}

          <p className="pt-2 text-[10px] text-ink-faint border-t border-white/[0.04]">
            Removing a category only takes it out of the picker. Everything you
            already recorded keeps its name, for ever.
          </p>
        </div>
      </div>
    </div>
  );
}

function Row({ cat, busy, run, nested, childCount = 0, onOpen }) {
  const [name, setName] = useState(cat.name);
  const [picking, setPicking] = useState(false);
  const dirty = name.trim() && name !== cat.name;

  return (
    <div data-testid={`category-row-${cat.id}`}
         className={`rounded-tile bg-bat-surface ring-1 ring-bat-line px-2 py-1.5
           ${nested ? 'ml-5' : ''}`}>
      <div className="flex items-center gap-2">
        <button type="button" aria-label={`Emoji for ${cat.name}`}
                onClick={() => setPicking((v) => !v)}
                className="h-7 w-7 shrink-0 rounded-chip bg-bat-raised text-base leading-none
                  hover:ring-1 hover:ring-bat-line-strong transition-all">
          {cat.icon || '•'}
        </button>

        <input
          value={name}
          aria-label={`Name of ${cat.name}`}
          onChange={(e) => setName(e.target.value)}
          onBlur={() => dirty && run(() => api.updateFinanceCategory(cat.id, { name: name.trim() }))}
          onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur(); }}
          className={`${fieldClass} h-8 py-1 text-sm`}
        />

        {childCount > 0 && (
          <span className="shrink-0 text-[10px] font-mono text-ink-faint">{childCount}</span>
        )}
        {onOpen && (
          <button type="button" onClick={onOpen}
                  aria-label={`Open ${cat.name}`}
                  className="shrink-0 text-ink-faint hover:text-ink transition-colors">
            <ChevronRight size={14} />
          </button>
        )}
        <button type="button" disabled={busy}
                aria-label={`Remove ${cat.name}`}
                onClick={() => run(() => api.deleteFinanceCategory(cat.id))}
                className="shrink-0 text-ink-faint hover:text-signal-late transition-colors">
          <Trash2 size={13} />
        </button>
      </div>

      {picking && (
        <div data-testid={`emoji-picker-${cat.id}`}
             className="mt-1.5 grid grid-cols-9 gap-1">
          {EMOJI.map((e) => (
            <button key={e} type="button" aria-label={`Use ${e}`}
                    onClick={() => { setPicking(false);
                                     run(() => api.updateFinanceCategory(cat.id, { icon: e })); }}
                    className="rounded-chip py-1 text-base leading-none hover:bg-bat-raised
                      transition-colors">
              {e}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function AddRow({ kind, parentId, busy, run, label }) {
  const [name, setName] = useState('');
  const add = () => {
    if (!name.trim()) return;
    const body = { name: name.trim(), kind };
    if (parentId) body.parent_id = parentId;
    run(() => api.createFinanceCategory(body));
    setName('');
  };

  return (
    <div className="flex gap-2">
      <input
        value={name}
        aria-label={label}
        placeholder={label}
        onChange={(e) => setName(e.target.value)}
        onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); add(); } }}
        className={`${fieldClass} h-8 py-1 text-sm`}
      />
      <Button tone="ghost" size="sm" onClick={add} disabled={busy || !name.trim()}>
        <Plus size={14} /> Add
      </Button>
    </div>
  );
}

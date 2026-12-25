import React, { useMemo, useState } from 'react';
import { ChevronRight, Merge, Plus, Sparkles, Trash2, X } from 'lucide-react';
import { api } from '../utils/api';
import { Button, fieldClass } from './ui';
import { iconOf } from './IconTile';

/**
 * Shaping the category tree: adding, renaming, re-emojiing, putting away.
 *
 * Two things here are load-bearing rather than cosmetic.
 *
 * **Removing means one of two things, and it says which.** A category with
 * records is put away so every record keeps reading its name for ever; one
 * nothing was ever filed under is genuinely deleted, because a typo should
 * not clutter the list until the end of time. One word that quietly means
 * two things is how somebody ends up believing a year of history is gone.
 *
 * **Merging is how a used category is actually got rid of.** The import
 * arrived with `Other` in both trees and an `Unknown` besides; archiving
 * only hides that, and the records still read three words for the same
 * nothing. Merge moves the records' pointer, which — because the name is
 * never copied onto a row — relabels every one of them at once.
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
  const [merging, setMerging] = useState(null);
  const [said, setSaid] = useState(null);

  const mine = useMemo(() => categories.filter((c) => c.kind === kind), [categories, kind]);
  const parents = useMemo(() => mine.filter((c) => !c.parent_id), [mine]);
  const kidsOf = (id) => mine.filter((c) => String(c.parent_id) === String(id));

  const run = async (fn) => {
    setBusy(true);
    setError(null);
    try {
      const outcome = await fn();
      // Removing says which of the two things it did, in the words of the
      // thing it actually did.
      if (outcome?.outcome === 'archived') {
        setSaid(`"${outcome.name}" is on ${outcome.transactions} record`
          + `${outcome.transactions === 1 ? '' : 's'}, so it was put away rather than `
          + 'deleted — those records keep reading its name. Merge it into another '
          + 'category to be rid of it for good.');
      } else if (outcome?.outcome === 'deleted') {
        setSaid(`"${outcome.name}" was deleted. Nothing was filed under it.`);
      }
      await onChanged?.();
    } catch (err) {
      setError(err.message || 'That did not save.');
    } finally {
      setBusy(false);
    }
  };

  const open = openId ? mine.find((c) => String(c.id) === String(openId)) : null;

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center p-0 sm:p-4 bg-black/70 backdrop-blur-md"
         onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Categories"
        data-testid="category-manager"
        className="w-full max-w-xl max-h-[88dvh] overflow-y-auto pb-safe rounded-t-2xl sm:rounded-card
          bg-gradient-to-b from-bat-surface to-bat-bg ring-1 ring-bat-line-strong
          shadow-lift animate-rise-in"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-3 px-5 py-3.5 border-b border-white/[0.04]">
          <h2 className="text-[11px] font-mono uppercase tracking-[0.14em] text-ink-muted">
            {open ? `${iconOf(open)} ${open.name}` : 'Categories'}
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

          {said && (
            <div data-testid="category-outcome"
                 className="rounded-chip bg-bat-raised ring-1 ring-bat-line px-3 py-2
                   text-[11px] text-ink-muted">
              {said}
              <button type="button" onClick={() => setSaid(null)}
                      aria-label="Dismiss" className="ml-2 text-ink-faint hover:text-ink">×</button>
            </div>
          )}

          {merging && (
            <MergePicker
              source={merging}
              choices={mine.filter((c) => c.id !== merging.id
                && !(kidsOf(merging.id).length && c.parent_id))}
              busy={busy}
              onCancel={() => setMerging(null)}
              onPick={(target) => {
                setMerging(null);
                setOpenId(null);
                run(async () => {
                  await api.mergeCategory(merging.id, target.id);
                  setSaid(`Everything under "${merging.name}" is now under `
                    + `"${target.name}", and "${merging.name}" is gone.`);
                });
              }}
            />
          )}

          {open ? (
            <>
              <button type="button" onClick={() => setOpenId(null)}
                      className="text-[10px] font-mono uppercase tracking-[0.14em]
                        text-ink-muted hover:text-ink transition-colors">
                ← All categories
              </button>
              <Row cat={open} busy={busy} run={run} onMerge={setMerging} />
              <div data-testid="category-children" className="space-y-1">
                {kidsOf(open.id).map((c) => (
                  <Row key={c.id} cat={c} busy={busy} run={run} nested
                       onMerge={setMerging} />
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
                       onMerge={setMerging}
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
            Removing one you have used takes it out of the picker and no
            further — everything you already recorded keeps its name, for ever.
            One you never used is deleted outright. To be rid of a used one,
            merge it into another.
          </p>
        </div>
      </div>
    </div>
  );
}

/** Which category this one's records should be folded into. */
function MergePicker({ source, choices, busy, onPick, onCancel }) {
  return (
    <div data-testid="category-merge-picker"
         className="rounded-tile bg-bat-raised ring-1 ring-bat-line-strong p-3 space-y-2">
      <p className="text-[11px] text-ink">
        Move everything under <b>{source.name}</b> into — and then {source.name} is gone.
      </p>
      {choices.length === 0 ? (
        <p className="text-[10px] text-ink-faint">
          There is nothing to merge it into yet.
        </p>
      ) : (
        <div className="flex flex-wrap gap-1.5">
          {choices.map((c) => (
            <button key={c.id} type="button" disabled={busy}
                    data-testid={`merge-into-${c.id}`}
                    onClick={() => onPick(c)}
                    className="rounded-chip bg-bat-surface ring-1 ring-bat-line px-2.5 py-1
                      text-[11px] text-ink hover:ring-bat-line-strong transition-all">
              {iconOf(c)} {c.name}
            </button>
          ))}
        </div>
      )}
      <Button tone="ghost" size="sm" onClick={onCancel}>Cancel</Button>
    </div>
  );
}

function Row({ cat, busy, run, nested, childCount = 0, onOpen, onMerge }) {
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
                className="h-10 w-10 shrink-0 rounded-tile bg-bat-raised text-[22px] leading-none
                  hover:ring-1 hover:ring-bat-line-strong transition-all">
          {iconOf(cat)}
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
        {onMerge && (
          <button type="button" disabled={busy} onClick={() => onMerge(cat)}
                  aria-label={`Merge ${cat.name} into another category`}
                  data-testid={`category-merge-${cat.id}`}
                  className="shrink-0 text-ink-faint hover:text-ink transition-colors">
            <Merge size={13} />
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
             className="mt-1.5 grid grid-cols-7 sm:grid-cols-9 gap-1">
          {EMOJI.map((e) => (
            <button key={e} type="button" aria-label={`Use ${e}`}
                    onClick={() => { setPicking(false);
                                     run(() => api.updateFinanceCategory(cat.id, { icon: e })); }}
                    className="rounded-chip py-2 text-xl leading-none hover:bg-bat-raised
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

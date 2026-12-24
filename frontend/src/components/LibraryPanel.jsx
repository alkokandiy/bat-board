import React, { useEffect, useState } from 'react';
import { Link, Pencil, Plus, Trash2, Unlink } from 'lucide-react';
import { api } from '../utils/api';
import HabitFields, { useHabitForm } from './HabitFields';
import { Button, EmptyState, Field, IconButton, PageHeader, Picker, fieldClass } from './ui';

/**
 * Finite things you are working through: books, courses, training, a set of
 * challenges. The figure on the card is always the server's — this screen
 * never adds up an amount or clamps what it was told.
 *
 * The one rule that shapes the whole panel: progress moves ONLY through the
 * linked habit. There is no input here for "pages read" or "videos watched",
 * because a material with a second way to move is one whose two numbers can
 * disagree. You log four pages against the habit and this card follows.
 */

// The title picks the tint by hash, so the same book is the same colour on
// every device and every visit without storing a choice. All five are values
// already in the palette — no new colour vocabulary for a generated cover.
const COVER_TINTS = ['#FFD700', '#38bdf8', '#4ade80', '#f87171', '#9a9aa8'];

function coverTint(title) {
  let hash = 0;
  for (let i = 0; i < title.length; i += 1) {
    hash = ((hash * 31) + title.charCodeAt(i)) >>> 0;
  }
  return COVER_TINTS[hash % COVER_TINTS.length];
}

function unitKey(unit) {
  return String(unit || '').trim().toLowerCase().replace(/\s+/g, ' ');
}

function isQuantified(habit) {
  return Number(habit?.goal) > 0;
}

function countText(material) {
  const done = String(material.done);
  if (material.total == null) return `${done} ${material.unit}`;
  return `${done} of ${material.total} ${material.unit}`;
}

/**
 * The generated cover is the default, not a placeholder: a book added today
 * should look finished before anybody uploads a picture. A real cover is
 * fetched with the session token because the bucket is private — an <img>
 * src cannot carry a bearer token.
 */
function useCoverUrl(coverUrl) {
  const [url, setUrl] = useState(null);
  const match = typeof coverUrl === 'string'
    ? coverUrl.match(/\/attachments\/(\d+)\/(?:file|download)/)
    : null;
  const id = match ? Number(match[1]) : null;

  useEffect(() => {
    if (!id || typeof api.fetchAttachmentBlob !== 'function') {
      setUrl(null);
      return undefined;
    }
    let live = true;
    let made = null;
    api.fetchAttachmentBlob(id)
      .then((objectUrl) => {
        if (!live) { URL.revokeObjectURL?.(objectUrl); return; }
        made = objectUrl;
        setUrl(objectUrl);
      })
      .catch(() => { if (live) setUrl(null); });
    return () => {
      live = false;
      if (made) URL.revokeObjectURL?.(made);
    };
  }, [id]);

  return url;
}

function MaterialCover({ material }) {
  const coverUrl = useCoverUrl(material.cover_url);
  const tint = coverTint(material.title);

  return (
    // Wider than tall on a phone, where 4:3 made one card fill the whole
    // screen and turned a shelf into a slideshow.
    <div className="relative aspect-[16/7] sm:aspect-[16/9] overflow-hidden
                    bg-bat-surface border-b border-white/[0.04]"
         data-testid={`material-cover-${material.id}`}>
      {coverUrl ? (
        <img src={coverUrl} alt={`Cover of ${material.title}`}
             className="h-full w-full object-cover" />
      ) : (
        <div className="flex h-full w-full items-end p-3"
             style={{ background: `linear-gradient(145deg, ${tint}2b, #1a1a22 68%)` }}>
          <span className="font-display text-xl sm:text-2xl leading-[0.95] tracking-wide
                           text-ink/90 line-clamp-2 sm:line-clamp-3">
            {material.title}
          </span>
        </div>
      )}
    </div>
  );
}

function HabitRow({ material, onChanged }) {
  const habit = material.habit;
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);

  const unlink = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.unlinkMaterialHabit(material.id);
      setConfirming(false);
      await onChanged();
    } catch (err) {
      // The server's sentence, untouched: it knows why the refusal happened.
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mt-3 space-y-2">
      <div className="flex items-center gap-2 min-w-0">
        <Link size={11} className="shrink-0 text-signal-steady" />
        <span className="truncate text-[11px] text-ink">{habit.name}</span>
        <span className="ml-auto shrink-0 font-mono text-[10px] text-ink-muted tabular-nums">
          {habit.streak > 0 ? `${habit.streak} day streak` : 'no streak yet'}
        </span>
      </div>

      {confirming ? (
        <div className="rounded-chip bg-bat-surface ring-1 ring-bat-line px-3 py-2 space-y-2"
             data-testid={`material-unlink-confirm-${material.id}`}>
          <p className="text-[10px] leading-relaxed text-ink-muted">
            Unlink &ldquo;{habit.name}&rdquo;? The progress already counted is kept
            &mdash; only what the habit logs from now on stops moving
            &ldquo;{material.title}&rdquo;.
          </p>
          <div className="flex gap-2">
            <Button size="sm" tone="danger" disabled={busy}
                    onClick={unlink}
                    data-testid={`material-unlink-yes-${material.id}`}>
              {busy ? 'Unlinking...' : 'Unlink'}
            </Button>
            <Button size="sm" tone="ghost" disabled={busy}
                    onClick={() => setConfirming(false)}>
              Keep it
            </Button>
          </div>
        </div>
      ) : (
        <Button size="sm" tone="ghost" onClick={() => setConfirming(true)}
                data-testid={`material-unlink-${material.id}`}>
          <Unlink size={12} /> Unlink
        </Button>
      )}

      {error && (
        <div role="alert" data-testid={`material-habit-error-${material.id}`}
             className="text-[11px] text-signal-late">{error}</div>
      )}
    </div>
  );
}

// What you DO with the thing, by what it is counted in. "Read Malware
// analysis" is what naming the verb after the commonest case produces, and
// it is wrong on a course. An unrecognised unit gets no verb at all rather
// than a guessed one: the title alone is never wrong.
const VERBS = {
  pages: 'Read', page: 'Read', chapters: 'Read', chapter: 'Read',
  videos: 'Watch', video: 'Watch', lessons: 'Watch', lesson: 'Watch',
  episodes: 'Watch', episode: 'Watch',
  labs: 'Do', lab: 'Do', exercises: 'Do', exercise: 'Do',
  challenges: 'Solve', challenge: 'Solve', problems: 'Solve',
  problem: 'Solve', puzzles: 'Solve', puzzle: 'Solve',
};

function suggestedName(material) {
  const verb = VERBS[unitKey(material.unit)];
  return (verb ? `${verb} ${material.title}` : material.title).slice(0, 120);
}

function HabitControl({ material, habits, onChanged }) {
  // 'make' first, because it is what somebody standing in front of a new
  // book actually wants. Linking an existing habit is the rarer case, and
  // offering only that left a dead end: "add a goal in pages to one first",
  // on the screen where you cannot.
  const [mode, setMode] = useState(null);
  const [picked, setPicked] = useState(null);
  // The same form the habits screen uses, with the unit already decided.
  // A shorter one here was the bug: it never asked how a tap adds up, so
  // a habit made from a book logged its whole goal in one press and there
  // was no way to enter the pages actually read.
  const form = useHabitForm({ lockedUnit: material.unit });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  // Non-quantified habits have no amount to move, and a unit that does not
  // match would count pages against videos. The server enforces both; not
  // showing the impossible choices is the UI doing its half of the same rule.
  const eligible = (habits || []).filter(
    (habit) => isQuantified(habit) && unitKey(habit.unit) === unitKey(material.unit),
  );

  const close = () => { setMode(null); setPicked(null); setError(null); };

  const run = async (fn) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
      close();
      await onChanged();
    } catch (err) {
      // Even an option that slipped past the filter gets the server's own
      // explanation rather than silently doing nothing.
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const link = () => picked && run(() => api.linkMaterialHabit(material.id, picked));

  const make = () => run(() => {
    // The unit is dropped on the way out rather than left out of the form:
    // the server takes the material's, and a second copy could only ever
    // come to disagree with it.
    const { unit, ...body } = form.payload();
    return api.createMaterialHabit(material.id, body);
  });

  // `counts` is never ticked here, because a material is always counted —
  // so the goal is checked on its own rather than through form.valid.
  const canMake = form.values.name.trim() && Number(form.values.goal) > 0;

  return (
    <div className="mt-3 space-y-2">
      {mode === null && (
        <div className="flex flex-wrap gap-2">
          <Button size="sm" tone="self"
                  onClick={() => { setMode('make'); form.reset(); form.set('name', suggestedName(material)); }}
                  data-testid={`material-make-habit-${material.id}`}>
            <Plus size={12} /> Make a habit
          </Button>
          {eligible.length > 0 && (
            <Button size="sm" tone="ghost" onClick={() => setMode('link')}
                    data-testid={`material-link-${material.id}`}>
              <Link size={12} /> Link an existing one
            </Button>
          )}
        </div>
      )}

      {mode === 'make' && (
        <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center p-0 sm:p-4
             bg-black/70 backdrop-blur-md" onClick={close}>
          <div role="dialog" aria-modal="true"
               aria-label={`Make a habit for ${material.title}`}
               data-testid={`material-make-form-${material.id}`}
               className="w-full max-w-md max-h-[88dvh] overflow-y-auto pb-safe
                 rounded-t-2xl sm:rounded-card
                 bg-gradient-to-b from-bat-surface to-bat-bg ring-1 ring-bat-line-strong
                 shadow-lift animate-rise-in"
               onClick={(e) => e.stopPropagation()}>
            <div className="p-4 space-y-3.5 text-xs">
              <div className="mx-auto mb-1 h-1 w-10 rounded-full bg-bat-line sm:hidden" />
              <h3 className="text-[11px] font-mono uppercase tracking-[0.14em] text-ink-muted">
                A habit for {material.title}
              </h3>

              {error && (
                <div role="alert" data-testid={`material-make-error-${material.id}`}
                     className="rounded-chip bg-signal-late/10 ring-1 ring-signal-late/30
                       px-3 py-2 text-[11px] text-signal-late">{error}</div>
              )}

              <HabitFields form={form} idPrefix="material-habit" />

              <p className="text-[10px] leading-relaxed text-ink-faint">
                It counts {material.unit}, like this does, and appears under Habits
                with everything else.
              </p>
              <div className="flex gap-2">
                <Button size="sm" tone="self" onClick={make} disabled={busy || !canMake}
                        data-testid={`material-make-save-${material.id}`}>
                  {busy ? 'Making...' : 'Make it'}
                </Button>
                <Button size="sm" tone="ghost" disabled={busy} onClick={close}>Cancel</Button>
              </div>
            </div>
          </div>
        </div>
      )}

      {mode === 'link' && (
        <>
          <Picker
            label={`Choose a habit for ${material.title}`}
            value={picked}
            onChange={setPicked}
            placeholder={eligible.length ? 'Choose a habit…' : `No ${material.unit} habit yet`}
            groups={[{ label: `Counts ${material.unit}`, options: eligible.map((h) => ({
              value: h.id,
              label: h.name,
            })) }]}
          />
          <div className="flex gap-2">
            <Button size="sm" tone="self" onClick={link}
                    disabled={busy || !picked}
                    data-testid={`material-link-save-${material.id}`}>
              {busy ? 'Linking...' : 'Link'}
            </Button>
            <Button size="sm" tone="ghost" disabled={busy} onClick={close}>Cancel</Button>
          </div>
        </>
      )}

      {error && mode !== 'make' && (
        <div role="alert" data-testid={`material-link-error-${material.id}`}
             className="text-[11px] text-signal-late">{error}</div>
      )}
    </div>
  );
}

function MaterialCard({ material, habits, onEdit, onChanged }) {
  const percent = material.percent;
  return (
    <article data-testid={`material-${material.id}`}
             className="flex flex-col rounded-card bg-gradient-to-b from-bat-surface to-bat-bg
               ring-1 ring-bat-line shadow-tile overflow-hidden">
      <MaterialCover material={material} />

      <div className="flex flex-1 flex-col p-3">
        <div className="flex items-start gap-2">
          <div className="min-w-0 flex-1">
            {/* The generated cover IS the title, set large. Repeating it here
                was the same fact twice in one card, two lines apart. With a
                real picture there is nothing naming it, so it comes back. */}
            {material.cover_url
              ? <h3 className="truncate text-sm text-ink">{material.title}</h3>
              : <h3 className="sr-only">{material.title}</h3>}
            {material.author && (
              <p className="truncate text-[11px] text-ink-muted">{material.author}</p>
            )}
          </div>
          <span className="shrink-0 rounded px-1.5 py-0.5 font-mono text-[9px] uppercase
                           tracking-widest text-ink-muted ring-1 ring-bat-line">
            {material.kind}
          </span>
          <IconButton className="shrink-0 min-h-[44px] sm:min-h-0"
                      onClick={() => onEdit(material)}
                      label={`Edit ${material.title}`} icon={Pencil}
                      data-testid={`material-edit-${material.id}`} />
        </div>

        <div className="mt-2 flex items-baseline gap-2 font-mono text-xs tabular-nums">
          <span className="text-ink">{countText(material)}</span>
          {percent != null && (
            <span className="ml-auto text-ink-muted">{percent}%</span>
          )}
        </div>

        {percent != null && (
          <div className="mt-2 h-1.5 rounded-full bg-bat-raised overflow-hidden"
               role="progressbar" aria-valuenow={percent} aria-valuemin={0}
               aria-valuemax={100} aria-label={`${material.title} progress`}>
            <div className={`h-full rounded-full transition-all ${
                    material.finished ? 'bg-signal-good' : 'bg-signal-self'}`}
                 style={{ width: `${Math.max(0, Math.min(100, percent))}%` }} />
          </div>
        )}

        {material.finished && (
          <div className="mt-2">
            <span data-testid={`material-finished-${material.id}`}
                  className="inline-flex items-center rounded px-1.5 py-0.5 font-mono
                    text-[9px] uppercase tracking-widest text-signal-good
                    border border-signal-good/40">
              Finished
            </span>
          </div>
        )}

        {material.habit ? (
          <HabitRow material={material} onChanged={onChanged} />
        ) : !material.finished ? (
          <HabitControl material={material} habits={habits} onChanged={onChanged} />
        ) : null}
      </div>
    </article>
  );
}

const BLANK = {
  title: '', kind: 'book', author: '', unit: '', total: '', opening: '',
};

function numberOrNull(text) {
  const raw = String(text ?? '').trim();
  if (!raw) return null;
  const n = Number(raw);
  return Number.isFinite(n) ? n : null;
}

function MaterialDialog({ material, onSaved, onClose }) {
  const editing = !!material;
  const [draft, setDraft] = useState(() => (editing ? {
    title: material.title || '',
    kind: material.kind || 'book',
    author: material.author || '',
    unit: material.unit || '',
    total: material.total == null ? '' : String(material.total),
    opening: material.opening == null ? '' : String(material.opening),
  } : BLANK));
  const [busy, setBusy] = useState(false);
  const [coverBusy, setCoverBusy] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [error, setError] = useState(null);

  const set = (field) => (e) => setDraft({ ...draft, [field]: e.target.value });

  const submit = async (e) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const body = {
        title: draft.title.trim(),
        kind: draft.kind.trim() || 'book',
        author: draft.author.trim() || null,
        unit: draft.unit.trim(),
        total: numberOrNull(draft.total),
        opening: numberOrNull(draft.opening),
      };
      if (editing) await api.updateMaterial(material.id, body);
      else await api.createMaterial(body);
      await onSaved();
      onClose();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.deleteMaterial(material.id);
      await onSaved();
      onClose();
    } catch (err) {
      // A 400 here usually means a habit is still pointed at it. Show the
      // server's own sentence and stop — do not retry behind the person.
      setError(err.message);
      setConfirmDelete(false);
    } finally {
      setBusy(false);
    }
  };

  const uploadCover = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setCoverBusy(true);
    setError(null);
    try {
      await api.uploadMaterialCover(material.id, file);
      await onSaved();
    } catch (err) {
      // A missing bucket is not a broken material: say what the server said
      // and leave the form open so they can carry on without a picture.
      setError(err.message);
    } finally {
      setCoverBusy(false);
      e.target.value = '';
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center p-0 sm:p-4
         bg-black/70 backdrop-blur-md" onClick={onClose}>
      <div role="dialog" aria-modal="true"
           aria-label={editing ? `Edit ${material.title}` : 'Add to the library'}
           data-testid="material-dialog"
           className="w-full max-w-md max-h-[88dvh] overflow-y-auto pb-safe
             rounded-t-2xl sm:rounded-card
             bg-gradient-to-b from-bat-surface to-bat-bg ring-1 ring-bat-line-strong
             shadow-lift animate-rise-in"
           onClick={(e) => e.stopPropagation()}>
        <form className="p-4 space-y-3" onSubmit={submit}>
          <div className="mx-auto mb-1 h-1 w-10 rounded-full bg-bat-line sm:hidden" />
          <h3 className="text-[11px] font-mono uppercase tracking-[0.14em] text-ink-muted">
            {editing ? 'This material' : 'Add to the library'}
          </h3>

          {error && (
            <div role="alert" data-testid="material-dialog-error"
                 className="rounded-chip bg-signal-late/10 ring-1 ring-signal-late/30
                   px-3 py-2 text-[11px] text-signal-late">
              {error}
            </div>
          )}

          <Field label="Title">
            <input className={fieldClass} value={draft.title} autoFocus
                   placeholder="The Long Book"
                   data-testid="material-title"
                   onChange={set('title')} />
          </Field>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <Field label="Kind">
              <input className={fieldClass} value={draft.kind}
                     placeholder="book, course, training, ctf"
                     data-testid="material-kind"
                     onChange={set('kind')} />
            </Field>
            <Field label="Unit">
              <input className={fieldClass} value={draft.unit}
                     placeholder="pages, videos, labs"
                     data-testid="material-unit"
                     onChange={set('unit')} />
            </Field>
          </div>

          <Field label="Author">
            <input className={fieldClass} value={draft.author}
                   placeholder="optional"
                   data-testid="material-author"
                   onChange={set('author')} />
          </Field>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <Field label="Total" hint="Leave blank if the length is genuinely unknown.">
              <input className={fieldClass} type="number" min="0" step="any"
                     inputMode="decimal" value={draft.total}
                     placeholder="unknown"
                     data-testid="material-total"
                     onChange={set('total')} />
            </Field>
            <Field label="Opening" hint="How far in you already were when adding it.">
              <input className={fieldClass} type="number" min="0" step="any"
                     inputMode="decimal" value={draft.opening}
                     placeholder="0"
                     data-testid="material-opening"
                     onChange={set('opening')} />
            </Field>
          </div>

          {editing && (
            <Field label="Cover" hint="Optional. Without one the card draws its own.">
              <input type="file" accept="image/*" aria-label="Cover image"
                     disabled={coverBusy}
                     data-testid="material-cover-input"
                     onChange={uploadCover}
                     className="block w-full min-h-[44px] sm:min-h-0 text-xs text-ink-muted
                       file:mr-3 file:rounded-chip file:border-0 file:bg-bat-raised
                       file:px-3 file:py-2 file:min-h-[44px] sm:file:min-h-0
                       file:text-[11px] file:font-mono file:uppercase file:tracking-widest
                       file:text-ink" />
            </Field>
          )}
          {coverBusy && (
            <p className="text-[10px] font-mono uppercase tracking-widest text-ink-faint">
              Uploading cover...
            </p>
          )}

          {confirmDelete ? (
            <div className="rounded-chip bg-signal-late/10 ring-1 ring-signal-late/30 px-3 py-2 space-y-2"
                 data-testid="material-delete-confirm">
              <p className="text-[11px] leading-relaxed text-ink-muted">
                Delete &ldquo;{material.title}&rdquo;? This cannot be undone.
                {material.habit && (
                  <> Unlink &ldquo;{material.habit.name}&rdquo; first if it is still pointed at it.</>
                )}
              </p>
              <div className="flex gap-2">
                <Button tone="danger" size="sm" disabled={busy} onClick={remove}
                        data-testid="material-delete-yes">
                  {busy ? 'Deleting...' : 'Delete it'}
                </Button>
                <Button tone="ghost" size="sm" disabled={busy}
                        onClick={() => setConfirmDelete(false)}>
                  Keep it
                </Button>
              </div>
            </div>
          ) : (
            <div className="flex items-center gap-2 pt-1">
              {editing && (
                <Button tone="danger" size="sm" disabled={busy}
                        onClick={() => setConfirmDelete(true)}
                        data-testid="material-delete">
                  <Trash2 size={12} /> Delete
                </Button>
              )}
              <Button tone="ghost" className="ml-auto" onClick={onClose}>
                Cancel
              </Button>
              <Button tone="self" type="submit" disabled={busy}
                      data-testid="material-save">
                {busy ? 'Saving...' : editing ? 'Save' : 'Add it'}
              </Button>
            </div>
          )}
        </form>
      </div>
    </div>
  );
}

export default function LibraryPanel({ habits = [], onRefreshHabits }) {
  const [materials, setMaterials] = useState(null);
  const [dialog, setDialog] = useState(null);   // { material } or { material: null }

  // The app's list, not a second copy fetched here. A copy was why a habit
  // made from a book did not show up under Habits until the browser was
  // reloaded: the two lists were never the same list.
  const load = async () => {
    try {
      setMaterials(await api.getMaterials());
    } catch {
      setMaterials([]);
    }
    // Making, linking or unlinking a habit changes both screens, so both
    // are refreshed by the one call every card already makes.
    if (onRefreshHabits) await onRefreshHabits();
  };

  useEffect(() => { load(); }, []);

  return (
    <div data-testid="library-panel">
      <PageHeader
        title="LIBRARY"
        action={(
          <Button tone="self" onClick={() => setDialog({ material: null })}
                  data-testid="material-add">
            <Plus size={12} /> Add
          </Button>
        )}
      />

      {materials !== null && materials.length === 0 && (
        <EmptyState>
          Nothing in the library yet. Add a book, course or challenge and link
          the habit that moves it.
        </EmptyState>
      )}

      {materials && materials.length > 0 && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4">
          {materials.map((material) => (
            <MaterialCard
              key={material.id}
              material={material}
              habits={habits}
              onEdit={(m) => setDialog({ material: m })}
              onChanged={load}
            />
          ))}
        </div>
      )}

      {dialog && (
        <MaterialDialog
          material={dialog.material}
          onSaved={load}
          onClose={() => setDialog(null)}
        />
      )}
    </div>
  );
}

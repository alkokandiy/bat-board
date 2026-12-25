import React, { useEffect, useState } from 'react';
import { Check, Moon, Pencil, Plus, SlidersHorizontal, Sunrise, Timer, Trash2 } from 'lucide-react';
import { api } from '../utils/api';
import { PageHeader, Panel, Button, EmptyState, Field, IconButton, RowMenu, Segmented, fieldClass } from './ui';
import HabitDetailPanel from './HabitDetailPanel';
import HabitFields, { useHabitForm } from './HabitFields';
import { dayLabel } from '../utils/today';

const PERIOD_WORD = { daily: 'today', weekly: 'this week', monthly: 'this month' };

function target(habit) {
  return habit.times_target || 1;
}

function keptThisPeriod(habit) {
  // "Three times a week" is not kept on the first of the three. The server
  // counts this properly; trust it when it is there, and fall back to the
  // date arithmetic for a payload that predates the field.
  if (habit.done_this_period !== undefined && habit.done_this_period !== null) {
    return habit.done_this_period >= target(habit);
  }
  if (!habit.last_completed) return false;
  const last = new Date(habit.last_completed);
  const now = new Date();
  if (habit.frequency === 'weekly') {
    return (now - last) / 86400000 < 7 && last <= now;
  }
  if (habit.frequency === 'monthly') {
    return last.getFullYear() === now.getFullYear() && last.getMonth() === now.getMonth();
  }
  return last.toDateString() === now.toDateString();
}

function dateKey(value) {
  return value ? String(value).slice(0, 10) : '';
}

/**
 * Changing a habit you already keep.
 *
 * The same fields in the same order as making one, because they are the
 * same questions — a second form here is how the library came to make
 * habits the habits screen could not. Keyed on the habit in the caller, so
 * opening a different one starts from ITS values rather than the last.
 */
function EditDialog({ habit, onClose, onSaved }) {
  // A habit working through a book counts what the book counts. The server
  // refuses to change it; showing it fixed is the UI doing its half of the
  // same rule, rather than offering a choice that will be rejected.
  const form = useHabitForm({ habit, lockedUnit: habit.working_through ? habit.unit : null });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [until, setUntil] = useState(dateKey(habit.target_date));

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.updateHabit(habit.id, {
        ...form.editPayload(),
        // Only when it changed. null takes the date off.
        ...(until !== dateKey(habit.target_date) ? { target_date: until || null } : {}),
      });
      await onSaved();
      onClose();
    } catch (err) {
      setError(err.message || 'Could not save that.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center p-0 sm:p-4
         bg-black/70 backdrop-blur-md" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label={`Edit "${habit.name}"`}
           data-testid="habit-edit-dialog"
           className="w-full max-w-md max-h-[88dvh] overflow-y-auto pb-safe
             rounded-t-2xl sm:rounded-card
             bg-gradient-to-b from-bat-surface to-bat-bg ring-1 ring-bat-line-strong
             shadow-lift animate-rise-in"
           onClick={(e) => e.stopPropagation()}>
        <div className="p-4 space-y-3.5 text-xs">
          <div className="mx-auto mb-1 h-1 w-10 rounded-full bg-bat-line sm:hidden" />
          <h3 className="text-[11px] font-mono uppercase tracking-[0.14em] text-ink-muted">
            This habit
          </h3>

          {error && (
            <div role="alert" data-testid="habit-edit-error"
                 className="rounded-chip bg-signal-late/10 ring-1 ring-signal-late/30
                   px-3 py-2 text-[11px] text-signal-late">{error}</div>
          )}

          <HabitFields form={form} idPrefix="habit-edit" />

          <Field label="Until" hint="Leave it empty to keep going. When the day comes the habit stops asking, and keeps everything it earned.">
            <input
              type="date"
              value={until}
              onChange={(e) => setUntil(e.target.value)}
              aria-label="End date"
              className={fieldClass}
            />
          </Field>

          {habit.working_through && (
            <p className="text-[10px] leading-relaxed text-ink-faint">
              Working through {habit.working_through}, so it counts {habit.unit}.
              Unlink it in the library to count something else.
            </p>
          )}

          {/* What a change does NOT do. Said once, here, because the
              alternative is somebody raising a goal and wondering whether
              they have just lost three weeks. */}
          <p className="text-[10px] leading-relaxed text-ink-faint">
            Days already recorded keep what they earned. A new goal counts
            from now on.
          </p>

          <div className="flex gap-2">
            <Button size="sm" tone="self" onClick={save} disabled={busy || !form.valid}
                    data-testid="habit-edit-save">
              {busy ? 'Saving...' : 'Save'}
            </Button>
            <Button size="sm" tone="ghost" disabled={busy} onClick={onClose}>Cancel</Button>
          </div>
        </div>
      </div>
    </div>
  );
}

export function AmountDialog({ habit, onClose, onSubmit }) {
  // Pre-filled with what is already logged, in `set` mode: the commonest
  // reason to open this box is that the number in it is wrong, and
  // starting from blank would make correcting a day an exercise in mental
  // arithmetic. Adding is one toggle away.
  const [mode, setMode] = useState('set');
  const [value, setValue] = useState(String(habit.amount_this_period ?? 0));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const submit = async (e) => {
    e.preventDefault();
    const raw = String(value).trim();
    const amount = Number(raw);
    // Empty is rejected separately from zero. A number input hands back ""
    // for anything it will not accept — a minus sign among them — and
    // Number("") is 0, so treating the two the same would silently log a
    // zero for a refusal. Zero itself is a real answer in `set` mode: it
    // is how a day is cleared.
    if (raw === '' || !Number.isFinite(amount) || amount < 0) {
      setError('That is not an amount.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await onSubmit(habit.id, amount, mode);
      onClose();
    } catch (err) {
      setError(err.message || 'That did not save.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/70 px-0 sm:px-4"
      role="dialog"
      aria-modal="true"
      aria-label={`Log an amount on "${habit.name}"`}
      onClick={onClose}
    >
      <form
        onSubmit={submit}
        onClick={(e) => e.stopPropagation()}
        data-testid="habit-amount-dialog"
        className="w-full sm:max-w-sm bg-bat-raised ring-1 ring-bat-line
                   rounded-t-2xl sm:rounded-card pb-safe"
      >
        <div className="p-4 space-y-3">
        <div>
          <h3 className="text-sm font-semibold text-ink">{habit.name}</h3>
          <p className="text-[11px] text-ink-faint font-mono mt-0.5">
            {habit.amount_this_period ?? 0} of {habit.goal}{habit.unit ? ` ${habit.unit}` : ''} so far
          </p>
        </div>

        <Segmented
          label="Add to it, or replace it"
          value={mode}
          onChange={(m) => { setMode(m); setValue(m === 'set' ? String(habit.amount_this_period ?? 0) : ''); }}
          options={[
            { value: 'set', label: 'Total is' },
            { value: 'add', label: 'Add' },
          ]}
        />

        <Field label={habit.unit ? `How many ${habit.unit}` : 'How many'}>
          {/* No `min` on purpose. The browser's own constraint check
              silently refuses to submit an out-of-range number, which left
              the guard in `submit` unreachable and the person staring at a
              Save button that did nothing. Saying why, in words, beats a
              native bubble that cannot be worded. */}
          <input
            type="number"
            step="any"
            autoFocus
            value={value}
            onChange={(e) => setValue(e.target.value)}
            data-testid="habit-amount-input"
            className={fieldClass}
          />
        </Field>

        {error && (
          <p className="text-[11px] text-signal-late" data-testid="habit-amount-error">{error}</p>
        )}

        <div className="flex gap-2 justify-end pt-1">
          <Button type="button" tone="ghost" size="sm" onClick={onClose}>Cancel</Button>
          <Button type="submit" tone="self" size="sm" disabled={busy}
                  data-testid="habit-amount-save">
            {busy ? 'Saving…' : 'Save'}
          </Button>
        </div>
        </div>
      </form>
    </div>
  );
}

/** Making one. A sheet, so the page is for keeping habits and not for a form. */
function NewDialog({ onClose, onMade }) {
  // Every field, and the payload, come from the one form the library uses too.
  const form = useHabitForm();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const submit = async (e) => {
    e.preventDefault();
    if (!form.valid || busy) return;
    setBusy(true);
    setError(null);
    try {
      await api.createHabit(form.payload());
    } catch (err) {
      setError(err.message || 'That habit was not saved.');
      setBusy(false);
      return;
    }
    onMade(form.values.name.trim());
  };

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center p-0 sm:p-4
         bg-black/70 backdrop-blur-md" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label="New habit"
           className="w-full max-w-md max-h-[88dvh] overflow-y-auto pb-safe
             rounded-t-2xl sm:rounded-card
             bg-gradient-to-b from-bat-surface to-bat-bg ring-1 ring-bat-line-strong
             shadow-lift animate-rise-in"
           onClick={(e) => e.stopPropagation()}>
        <form onSubmit={submit} className="p-4 space-y-3.5 text-xs">
          <div className="mx-auto mb-1 h-1 w-10 rounded-full bg-bat-line sm:hidden" />
          <h3 className="text-base font-semibold text-ink">New habit</h3>
          {error && (
            <div role="alert" className="rounded-chip bg-signal-late/10 ring-1 ring-signal-late/30
              px-3 py-2 text-xs text-signal-late">{error}</div>
          )}
          <HabitFields form={form} />
          <div className="flex gap-2">
            <Button type="submit" tone="self" disabled={busy || !form.valid} className="flex-1">
              {busy ? 'Saving...' : 'Start tracking'}
            </Button>
            <Button type="button" tone="ghost" disabled={busy} onClick={onClose}>Cancel</Button>
          </div>
        </form>
      </div>
    </div>
  );
}

/**
 * One habit: what it asks, how far along it is, and the button for it.
 *
 * It carried its longest run, two totals of minutes, the last date and a date
 * picker as well, on every row, every day. Those are a tap away in the
 * record; what is here is what you need in order to do it.
 *
 * `state` is where it stands: asking, kept, off (not asked for today), over.
 */
function HabitRow({ habit, state, onCheckIn, onDelete, onRest, onFocusOn, onOpenDetail, onLogAmount, onEdit }) {
  const want = target(habit);
  const quantified = habit.goal > 0;
  const done = habit.amount_this_period || 0;
  const resting = habit.resting_today === true;
  const live = state !== 'over';

  const facts = [
    want > 1 && `${habit.done_this_period || 0} of ${want} ${PERIOD_WORD[habit.frequency] || 'this period'}`,
    // Every day is what a habit is unless it says otherwise.
    habit.frequency !== 'daily' && (habit.schedule_label || habit.frequency),
    habit.streak > 1 && `${habit.streak} in a row`,
    habit.focus_minutes_period > 0 && `${habit.focus_minutes_period}m ${PERIOD_WORD[habit.frequency] || 'this period'}`,
    habit.target_date && `until ${dayLabel(habit.target_date)}`,
  ].filter(Boolean).join(' · ');

  return (
    <div
      data-testid={`habit-card-${habit.id}`}
      className={`flex items-center gap-2 pl-4 pr-2 py-3 ${state === 'asking' ? '' : 'opacity-70'}`}
    >
      <button
        type="button"
        onClick={() => onOpenDetail(habit)}
        aria-label={`Open the record for "${habit.name}"`}
        className="flex-1 min-w-0 text-left rounded-chip
          focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-self/60"
      >
        <span className="block text-[15px] font-semibold text-ink leading-snug">{habit.name}</span>
        {/* A rest they chose is not a day they failed, and the row says so. */}
        {resting && (
          <span className="mt-0.5 flex items-center gap-1 text-xs text-signal-steady">
            <Moon size={11} aria-hidden="true" /> Resting today
          </span>
        )}
        {state === 'asking' && habit.cue && (
          <span className="block mt-0.5 text-xs text-signal-steady">{habit.cue}</span>
        )}
        {state === 'asking' && habit.minimum_viable && (
          <span className="block mt-0.5 text-xs text-ink-faint">On a bad day: {habit.minimum_viable}</span>
        )}
        {/* Shown short of the goal too: two of five pages is a true thing
            about the day. The bar never says "kept". */}
        {quantified && live && (
          <span className="mt-1.5 flex items-center gap-2" data-testid={`habit-amount-${habit.id}`}>
            <span className="h-1.5 w-full max-w-[140px] rounded-full bg-bat-line overflow-hidden" aria-hidden="true">
              <span
                className={`block h-full rounded-full transition-all duration-300 ease-soft ${
                  done >= habit.goal ? 'bg-signal-good' : 'bg-signal-self'}`}
                style={{ width: `${Math.min(100, Math.round((done / habit.goal) * 100))}%` }}
              />
            </span>
            <span className="text-xs text-ink-muted tabular-nums whitespace-nowrap">
              {done} of {habit.goal}{habit.unit ? ` ${habit.unit}` : ''}
            </span>
          </span>
        )}
        {facts && <span className="block mt-1 text-xs text-ink-faint">{facts}</span>}
      </button>

      {state === 'kept' ? (
        <span className="inline-flex items-center gap-1 px-2 text-xs font-semibold text-signal-good">
          <Check size={14} strokeWidth={3} aria-hidden="true" /> Kept
        </span>
      ) : live && (
        // Still offered while resting and on a day it was not asked for:
        // doing it anyway really happened. Quieter, because neither asks.
        <Button
          tone={state === 'asking' && !resting ? 'self' : 'ghost'}
          size="sm"
          onClick={() => (quantified && habit.entry_mode === 'manual'
            ? onLogAmount(habit) : onCheckIn(habit.id))}
          data-testid={`habit-checkin-${habit.id}`}
          className="min-w-[72px] sm:min-h-[34px]"
        >
          {/* What the tap ADDS, so nobody presses "Check in" expecting the
              day to be done and finds one page logged. */}
          {!quantified ? 'Check in'
            : habit.entry_mode === 'manual' ? 'Log…'
              : habit.entry_mode === 'all' ? `+${habit.goal}`
                : `+${habit.step ?? habit.goal}`}
        </Button>
      )}

      <RowMenu
        label={`More for "${habit.name}"`}
        items={[
          live && onFocusOn && { text: 'Focus on it', icon: Timer, onSelect: () => onFocusOn(habit.id) },
          live && quantified && { text: 'Type an amount', icon: Pencil, onSelect: () => onLogAmount(habit) },
          { text: 'Edit', icon: SlidersHorizontal, onSelect: () => onEdit(habit) },
          live && {
            text: resting ? 'Back on today' : 'Rest today',
            icon: resting ? Sunrise : Moon,
            onSelect: () => onRest(habit.id, habit.name, resting),
          },
          { text: 'Delete', icon: Trash2, tone: 'danger', onSelect: () => onDelete(habit.id, habit.name) },
        ]}
      />
    </div>
  );
}

/** A group that is there to be looked up, not to ask. Closed until wanted. */
function Folded({ title, note, children, ...rest }) {
  return (
    <details {...rest}>
      <summary className="cursor-pointer px-1 py-2.5 text-xs text-ink-muted hover:text-ink transition-colors">
        {title}
      </summary>
      {note && <p className="px-1 pb-2 text-xs leading-relaxed text-ink-faint">{note}</p>}
      <div className="rounded-card bg-bat-surface ring-1 ring-bat-line divide-y divide-white/[0.04]">{children}</div>
    </details>
  );
}

export default function HabitsPanel({ habits = [], onRefreshHabits, onRefreshAccount, onFocusOn, openHabit = null }) {
  const [making, setMaking] = useState(false);
  const [actionError, setActionError] = useState(null);
  const [flash, setFlash] = useState(null);
  // Which habit's record is open, if any.
  const [detail, setDetail] = useState(null);
  // Asked for by name, from the brief or the command line.
  useEffect(() => {
    if (openHabit?.id === 'new') { setMaking(true); return; }
    const habit = openHabit && habits.find((h) => h.id === openHabit.id);
    if (habit) setDetail(habit);
  }, [openHabit?.at]);
  // Which habit is having an amount typed into it, if any.
  const [logging, setLogging] = useState(null);
  // Which habit is being changed, if any.
  const [editing, setEditing] = useState(null);

  useEffect(() => {
    if (!flash) return;
    const t = setTimeout(() => setFlash(null), 2600);
    return () => clearTimeout(t);
  }, [flash]);

  const handleMade = async (name) => {
    setMaking(false);
    setFlash(`Tracking "${name}"`);
    await onRefreshHabits();
    await onRefreshAccount();
  };

  // What to SAY about a habit that just came back from the server. One
  // function, because both the tap and the typed box must obey the same
  // rule: never the word "kept" before the goal is actually reached. The
  // tap went through `checkInHabit`, which the server routes to the same
  // amount path — so the reply looks identical and the message was the
  // only thing still congratulating somebody at three of four pages.
  const describeKept = (updated) => {
    const goal = updated?.goal || 0;
    if (goal > 0) {
      const done = updated?.amount_this_period || 0;
      const left = Math.max(0, goal - done);
      if (left > 0) {
        return `${done} of ${goal}${updated?.unit ? ` ${updated.unit}` : ''} — ${left} to go`;
      }
    }
    return updated?.name ? `Kept "${updated.name}"` : 'Kept';
  };

  const handleLogAmount = async (habitId, amount, mode = 'add') => {
    setActionError(null);
    const updated = await api.logHabitAmount(habitId, { amount, mode });
    setFlash(describeKept(updated));
    await onRefreshHabits();
    await onRefreshAccount();
    return updated;
  };

  const handleCheckIn = async (habitId) => {
    try {
      setActionError(null);
      const updated = await api.checkInHabit(habitId);
      setFlash(describeKept(updated));
      await onRefreshHabits();
      await onRefreshAccount();
    } catch (err) {
      setActionError(err.message || "Check-in failed");
    }
  };

  const handleDelete = async (id, habitName) => {
    if (!confirm(`Stop tracking "${habitName}"? Its history goes with it.`)) return;
    try {
      setActionError(null);
      await api.deleteHabit(id);
      setFlash(`Stopped tracking "${habitName}"`);
      await onRefreshHabits();
      await onRefreshAccount();
    } catch (err) {
      setActionError(err.message || "Delete failed");
    }
  };

  const handleRest = async (habitId, habitName, resting) => {
    try {
      setActionError(null);
      if (resting) {
        await api.unrestHabit(habitId);
        setFlash(`"${habitName}" counts again`);
      } else {
        await api.restHabit(habitId, {});
        setFlash(`Resting "${habitName}" today — it will not count against you`);
      }
      await onRefreshHabits();
    } catch (err) {
      setActionError(err.message || 'Could not change the rest day');
    }
  };

  // Due today AND not yet kept. Before, a weekly habit sat in "still to
  // keep" all seven days, because nothing recorded which day it was for.
  const dueToday = (h) => h.due_today !== false;
  // Past its end date. Taken out of every live group first: a habit that has
  // run its course is not "not due today", which reads as back tomorrow.
  const over = (h) => h.is_over === true;
  const finished = habits.filter(over);
  const live = habits.filter((h) => !over(h));
  const pending = live.filter((h) => dueToday(h) && !keptThisPeriod(h));
  const kept = live.filter(keptThisPeriod);
  const notDueToday = live.filter((h) => !dueToday(h) && !keptThisPeriod(h));

  const habitStats = [
    ...(pending.length ? [{ label: 'still to keep', value: pending.length, tone: 'warn' }] : []),
    ...(kept.length ? [{ label: 'kept', value: kept.length }] : []),
  ];

  const row = (state) => (habit) => (
    <HabitRow key={habit.id} habit={habit} state={state}
      onCheckIn={handleCheckIn} onLogAmount={setLogging} onEdit={setEditing}
      onDelete={handleDelete} onRest={handleRest} onFocusOn={onFocusOn}
      onOpenDetail={setDetail} />
  );

  return (
    <div className="space-y-4 max-w-3xl">
      <PageHeader title="HABITS" stats={habitStats} action={(
        <Button tone="self" onClick={() => setMaking(true)}>
          <Plus size={14} strokeWidth={3} /> New habit
        </Button>
      )} />

      {actionError && (
        <div role="alert" className="rounded-chip bg-signal-late/10 ring-1 ring-signal-late/30 px-3 py-2 text-xs text-signal-late">
          {actionError}
        </div>
      )}

      <Panel title="Still to keep" meta={`${pending.length}`} bodyClassName="divide-y divide-white/[0.04]">
        {habits.length === 0 ? (
          <EmptyState>Nothing tracked yet</EmptyState>
        ) : pending.length === 0 ? (
          <EmptyState compact>Nothing left to keep today</EmptyState>
        ) : pending.map(row('asking'))}
      </Panel>

      {/* Kept habits used to vanish from the screen entirely, so you could
          not see what you had already done, only what you had not. */}
      {kept.length > 0 && <Folded title={`Kept (${kept.length})`}>{kept.map(row('kept'))}</Folded>}
      {notDueToday.length > 0 && (
        <Folded title={`Not due today (${notDueToday.length})`}>{notDueToday.map(row('off'))}</Folded>
      )}
      {/* Finished, not failed and not deleted: the end date arriving is the
          habit doing what it was told. */}
      {finished.length > 0 && (
        <Folded title={`Finished (${finished.length})`} data-testid="habits-finished"
          note="These reached the end date you set. They ask for nothing now, and everything they earned is kept.">
          {finished.map(row('over'))}
        </Folded>
      )}

      {making && <NewDialog onClose={() => setMaking(false)} onMade={handleMade} />}

      {editing && (
        <EditDialog
          // Keyed on the habit, so opening a different one starts from ITS
          // values rather than reusing the first one's state.
          key={editing.id}
          habit={habits.find((h) => h.id === editing.id) || editing}
          onClose={() => setEditing(null)}
          onSaved={async () => {
            await onRefreshHabits();
            setFlash(`Saved "${editing.name}"`);
          }}
        />
      )}

      {logging && (

        <AmountDialog

          habit={habits.find((h) => h.id === logging.id) || logging}

          onClose={() => setLogging(null)}

          onSubmit={handleLogAmount}

        />

      )}

      {detail && (
        <HabitDetailPanel
          habitId={detail.id}
          habitName={detail.name}
          habit={habits.find((h) => h.id === detail.id) || detail}
          onClose={() => setDetail(null)}
          onChanged={async () => {
            await onRefreshHabits?.();
            await onRefreshAccount?.();
          }}
        />
      )}

      {flash && (
        <div
          role="status"
          className="fixed z-[60] bottom-20 mb-safe md:bottom-6 md:mb-0 inset-x-4 mx-auto w-fit animate-rise-in
            rounded-chip bg-bat-raised ring-1 ring-bat-line-strong shadow-lift
            px-4 py-2.5 text-sm text-ink max-w-md truncate"
        >
          {flash}
        </div>
      )}
    </div>
  );
}

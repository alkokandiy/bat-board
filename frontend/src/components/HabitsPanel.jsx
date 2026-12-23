import React, { useEffect, useState } from 'react';
import { Check, Flag, Moon, Pencil, Sunrise, Timer, Trash2 } from 'lucide-react';
import { api } from '../utils/api';
import { PageHeader, Panel, Button, EmptyState, Field, IconButton, Segmented, fieldClass } from './ui';
import HabitDetailPanel from './HabitDetailPanel';

const FREQUENCY_LABEL = { daily: 'daily', weekly: 'weekly', monthly: 'monthly' };

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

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
 * How it is actually going.
 *
 * The row used to lead with the consecutive streak and award an "ON FIRE"
 * badge above three — which is the chain framing this codebase bans outright,
 * and the reason a single blameless missed day reads as total failure. The
 * screen simply never showed it. Now the honest measure is the headline and
 * the run is a footnote. The points say nothing about how it is going — a
 * check-in is worth the same whatever kind of week it has been — so this is
 * the only thing on the row that does.
 */
function Adherence({ habit }) {
  const window = habit.adherence_window || 0;
  const done = habit.adherence_done || 0;
  if (!window) return null;
  const rate = done / window;
  const tone = rate >= 0.7 ? 'bg-signal-good' : rate >= 0.4 ? 'bg-signal-warn' : 'bg-bat-line-strong';

  return (
    <div className="flex items-center gap-2 mt-2">
      <div className="h-1 w-full max-w-[90px] shrink rounded-full bg-bat-surface overflow-hidden">
        <div className={`h-full rounded-full transition-all duration-300 ease-soft ${tone}`}
             style={{ width: `${Math.round(rate * 100)}%` }} />
      </div>
      <span className="text-[10px] font-mono text-ink-muted tabular-nums whitespace-nowrap">
        {done} of your last {window}
      </span>
    </div>
  );
}

function AmountDialog({ habit, onClose, onSubmit }) {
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

function HabitRow({ habit, kept, onCheckIn, onDelete, onSetTargetDate, onRest, onFocusOn, onOpenDetail, onLogAmount }) {
  const want = target(habit);
  const quantified = habit.goal > 0;
  const resting = habit.resting_today === true;
  // The card itself opens the record. It used to be a small calendar glyph
  // among four other glyphs, which nobody read as "the whole history is in
  // here" — the obvious thing to click is the habit.
  const open = onOpenDetail ? () => onOpenDetail(habit.id, habit.name) : undefined;

  return (
    <div
      {...(open ? {
        role: 'button',
        tabIndex: 0,
        'aria-label': `Open the record for "${habit.name}"`,
        onClick: open,
        onKeyDown: (e) => {
          if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(); }
        },
      } : {})}
      data-testid={`habit-card-${habit.id}`}
      className={`group rounded-tile bg-bat-raised ring-1 p-3.5
        transition-all duration-200 ease-soft
        ${open ? 'cursor-pointer' : ''}
        ${kept ? 'ring-bat-line opacity-55' : 'ring-bat-line hover:ring-bat-line-strong hover:shadow-lift'}`}
    >
      <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-2 sm:gap-3">
        <div className="flex-1 min-w-0">
          <div className="flex items-center flex-wrap gap-1.5">
            <h3 className={`text-sm font-semibold tracking-wide ${kept ? 'text-ink-muted' : 'text-ink'}`}>
              {habit.name}
            </h3>
            <span className="text-[9px] font-mono uppercase tracking-widest px-1.5 py-0.5 rounded-chip ring-1 ring-bat-line text-ink-faint">
              {habit.schedule_label || FREQUENCY_LABEL[habit.frequency] || habit.frequency}
            </span>
            {/* How far through the period they are. Without it, two of three
                reads as a missed week. */}
            {want > 1 && (
              <span className="text-[9px] font-mono uppercase tracking-widest px-1.5 py-0.5 rounded-chip ring-1 ring-bat-line text-ink-muted tabular-nums">
                {habit.done_this_period || 0} of {want} {PERIOD_WORD[habit.frequency] || 'this period'}
              </span>
            )}
            {/* A rest they chose is not a day they failed, and the row has to
                say so — otherwise it reads as outstanding all day. */}
            {resting && (
              <span className="inline-flex items-center gap-1 text-[9px] font-mono uppercase tracking-widest px-1.5 py-0.5 rounded-chip ring-1 ring-bat-line text-signal-steady">
                <Moon size={9} /> Resting today
              </span>
            )}
          </div>

          {/* The cue is the strongest lever there is, so it reads as the
              instruction rather than as a grey afterthought. */}
          {habit.cue && (
            <p className="text-[11px] text-signal-steady/80 mt-1">{habit.cue}</p>
          )}
          {/* The floor, not a lesser option: doing this still fires the cue
              and closes the reward, which is the loop being built. */}
          {habit.minimum_viable && (
            <p className="text-[11px] text-ink-faint mt-1">
              On a bad day: <span className="text-signal-good">{habit.minimum_viable}</span>
            </p>
          )}
          {habit.description && (
            <p className="text-xs text-ink-muted mt-1 leading-snug">{habit.description}</p>
          )}

          {/* How far into today's goal, for a habit that counts. Shown
              SHORT of the goal too — two of five pages is a true thing
              about the day, and hiding it until the goal is reached would
              throw away the only number that makes a partial day visible.
              The bar never says "kept": that word belongs to the chip
              above, which only appears when the goal is actually met. */}
          {habit.goal > 0 && (
            <div className="mt-1.5 flex items-center gap-2" data-testid={`habit-amount-${habit.id}`}>
              <div className="h-1 w-full max-w-[90px] shrink rounded-full bg-bat-surface overflow-hidden">
                <div
                  className={`h-full rounded-full transition-all duration-300 ease-soft ${
                    (habit.amount_this_period || 0) >= habit.goal ? 'bg-signal-good' : 'bg-signal-self'}`}
                  style={{ width: `${Math.min(100, Math.round(((habit.amount_this_period || 0) / habit.goal) * 100))}%` }}
                />
              </div>
              <span className="text-[10px] font-mono text-ink-muted tabular-nums whitespace-nowrap">
                {habit.amount_this_period || 0} of {habit.goal}{habit.unit ? ` ${habit.unit}` : ''}
              </span>
            </div>
          )}

          <Adherence habit={habit} />

          <div className="flex items-center flex-wrap gap-x-3 gap-y-1 text-[10px] font-mono text-ink-faint mt-1.5">
            {habit.streak > 0 && <span>{habit.streak} in a row</span>}
            {habit.best_streak > 0 && <span>best {habit.best_streak}</span>}
            {/* Time on it THIS period, not for ever. The lifetime total only
                ever went up, so it grew past meaning and never answered the
                question actually in front of you: is today done yet. */}
            {habit.focus_minutes_period > 0 && (
              <span className="text-signal-self">
                {habit.focus_minutes_period}m {PERIOD_WORD[habit.frequency] || 'this period'}
              </span>
            )}
            {habit.focus_minutes > 0 && <span>{habit.focus_minutes}m all told</span>}
            {habit.last_completed && (
              <span>last {new Date(habit.last_completed).toLocaleDateString()}</span>
            )}
          </div>
        </div>

        {/* Every control in here acts on the habit, so its click must stop at
            the button. Without this, checking in or deleting would also open
            the record behind it — and a delete that opens a dialog over the
            thing it just removed is the worst of the four. */}
        <div
          className="flex items-center gap-1.5 shrink-0 self-end sm:self-auto"
          onClick={(e) => e.stopPropagation()}
          onKeyDown={(e) => e.stopPropagation()}
        >
          {kept ? (
            <span className="inline-flex items-center gap-1 text-[10px] font-mono uppercase tracking-widest text-signal-good">
              <Check size={12} strokeWidth={3} /> kept
            </span>
          ) : (
            // Still offered while resting, and deliberately so: somebody may
            // change their mind and do it anyway, and refusing the check-in
            // would make the rest a decision they could not take back.
            <>
              {/* On a counting habit the button says what the tap ADDS, so
                  nobody presses "Check in" expecting the day to be done and
                  finds one page logged. `manual` has no honest short label
                  for a tap, so it opens the box instead. */}
              <Button
                tone={resting ? 'ghost' : 'self'}
                size="sm"
                onClick={() => (quantified && habit.entry_mode === 'manual'
                  ? onLogAmount?.(habit)
                  : onCheckIn(habit.id))}
                data-testid={`habit-checkin-${habit.id}`}
              >
                {!quantified ? 'Check in'
                  : habit.entry_mode === 'manual' ? 'Log…'
                  : habit.entry_mode === 'all' ? `+${habit.goal}`
                  : `+${habit.step ?? habit.goal}`}
              </Button>
              {/* A second way in for the other two modes: a tap is a step,
                  and this is for the day you did four at once. */}
              {quantified && habit.entry_mode !== 'manual' && (
                <IconButton
                  label={`Log an amount on "${habit.name}"`}
                  icon={Pencil}
                  onClick={() => onLogAmount?.(habit)}
                />
              )}
            </>
          )}
          <div className="opacity-60 group-hover:opacity-100 focus-within:opacity-100 transition-opacity duration-200 flex items-center gap-1.5">
            {/* ADDED beside the others, never replacing one. The calendar
                chip was made to mean "focus" and stopped meaning anything
                else, which is exactly the mistake not to repeat. */}
            {onFocusOn && (
              <IconButton
                label={`Focus on "${habit.name}"`}
                icon={Timer}
                onClick={() => onFocusOn(habit.id)}
              />
            )}
            <IconButton
              label={resting ? `Back on "${habit.name}"` : `Take a rest day on "${habit.name}"`}
              icon={resting ? Sunrise : Moon}
              onClick={() => onRest(habit.id, habit.name, resting)}
            />
            <IconButton
              label={`Delete "${habit.name}"`}
              icon={Trash2}
              tone="danger"
              onClick={() => onDelete(habit.id, habit.name)}
            />
          </div>
        </div>
      </div>

      {/* An end date is a real thing to want — "do this until the exam" — but
          it was a bare date input labelled "Target end date:" on every single
          row, which made forty habits into forty date pickers. It opens only
          when there is one, or when you ask for one. */}
      <details
        className="mt-2"
        onClick={(e) => e.stopPropagation()}
        onKeyDown={(e) => e.stopPropagation()}
      >
        <summary className="text-[10px] font-mono uppercase tracking-[0.14em] text-ink-faint hover:text-ink-muted cursor-pointer transition-colors duration-200 inline-flex items-center gap-1">
          <Flag size={10} />
          {habit.target_date
            ? `until ${new Date(habit.target_date).toLocaleDateString()}`
            : 'set an end date'}
        </summary>
        <input
          type="date"
          defaultValue={dateKey(habit.target_date)}
          onChange={(e) => onSetTargetDate(habit.id, e.target.value || null)}
          aria-label={`End date for "${habit.name}"`}
          className={`${fieldClass} font-mono mt-1.5 w-auto text-xs`}
        />
      </details>
    </div>
  );
}

export default function HabitsPanel({ habits = [], onRefreshHabits, onRefreshAccount, onFocusOn }) {
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [frequency, setFrequency] = useState('daily');
  // The when-and-where. Naming a trigger that already happens is the
  // strongest lever there is for a habit actually sticking.
  const [cue, setCue] = useState('');
  const [minimumViable, setMinimumViable] = useState('');
  const [weekdays, setWeekdays] = useState([]);
  // Particular days, or a number of times — the two are different promises
  // and the server refuses both at once, so the form has to make you choose.
  const [weeklyMode, setWeeklyMode] = useState('days');
  const [timesPerWeek, setTimesPerWeek] = useState('3');
  // A goal turns the habit from a tick into a count. Off by default and
  // deliberately so: `minimum_viable` is the better half of the same idea,
  // and the evidence says shrinking a goal beats tracking fractions of it.
  const [counts, setCounts] = useState(false);
  const [goal, setGoal] = useState('');
  const [unit, setUnit] = useState('');
  const [step, setStep] = useState('');
  const [entryMode, setEntryMode] = useState('auto');
  const [dayOfMonth, setDayOfMonth] = useState('');
  const [intervalDays, setIntervalDays] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [actionError, setActionError] = useState(null);
  const [flash, setFlash] = useState(null);
  // Which habit's record is open, if any. {id, name} rather than an id alone
  // so the panel has a title before its first fetch returns.
  const [detail, setDetail] = useState(null);
  const openDetail = (id, name) => setDetail({ id, name });
  // Which habit is having an amount typed into it, if any.
  const [logging, setLogging] = useState(null);

  useEffect(() => {
    if (!flash) return;
    const t = setTimeout(() => setFlash(null), 2600);
    return () => clearTimeout(t);
  }, [flash]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!name.trim()) return;

    setLoading(true);
    setError(null);
    try {
      await api.createHabit({
        name,
        description: description.trim() || null,
        frequency,
        cue: cue.trim() || null,
        minimum_viable: minimumViable.trim() || null,
        weekdays: frequency === 'weekly' && weeklyMode === 'days' && weekdays.length
          ? weekdays.sort((a, b) => a - b).join(',')
          : null,
        // Exactly one of the two ever leaves here. Sending both is a 400,
        // and rightly so: naming the days already says how many.
        times_per_period: frequency === 'weekly' && weeklyMode === 'times' && timesPerWeek
          ? Number(timesPerWeek)
          : null,
        day_of_month: frequency === 'monthly' && dayOfMonth ? Number(dayOfMonth) : null,
        interval_days: frequency === 'interval' && intervalDays ? Number(intervalDays) : null,
        // All four or none. A unit with nothing to count, or a step with no
        // goal, are fields that would reappear attached to a different
        // number later.
        ...(counts && Number(goal) > 0 ? {
          goal: Number(goal),
          unit: unit.trim() || null,
          step: entryMode === 'auto' && Number(step) > 0 ? Number(step) : null,
          entry_mode: entryMode,
        } : {}),
      });
      setFlash(`Tracking "${name.trim()}"`);
      setName('');
      setDescription('');
      setCue('');
      setMinimumViable('');
      setWeekdays([]);
      setWeeklyMode('days');
      setTimesPerWeek('3');
      setDayOfMonth('');
      setIntervalDays('');
      setCounts(false);
      setGoal('');
      setUnit('');
      setStep('');
      setEntryMode('auto');
      setFrequency('daily');
      await onRefreshHabits();
      await onRefreshAccount();
    } catch (err) {
      console.error(err);
      setError(err.message || "Failed to create habit.");
    } finally {
      setLoading(false);
    }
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

  const handleSetTargetDate = async (habitId, dateStr) => {
    try {
      await api.updateHabit(habitId, { target_date: dateStr || null });
      await onRefreshHabits();
    } catch (err) {
      console.error(err);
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
  const bestStreak = habits.reduce((max, h) => Math.max(max, h.best_streak || h.streak || 0), 0);
  // Live only, like `tracked`. Nagging about a missing trigger on a habit
  // that has already run its course is advice about nothing.
  const withoutCue = live.filter((h) => !(h.cue || '').trim()).length;
  const withoutFloor = live.filter((h) => !(h.minimum_viable || '').trim()).length;

  const habitStats = habits.length === 0
    ? [{ label: 'none yet', value: '' }]
    : [
        { label: 'tracked', value: live.length },
        ...(pending.length
          ? [{ label: 'still to keep', value: pending.length, tone: 'warn' }]
          : [{ label: 'all kept', value: '', tone: 'good' }]),
        ...(bestStreak ? [{ label: 'day best run', value: bestStreak }] : []),
        ...(withoutCue ? [{ label: 'without a trigger', value: withoutCue }] : []),
        ...(withoutFloor ? [{ label: 'with no bad-day version', value: withoutFloor }] : []),
      ];

  return (
    <div className="space-y-4">
      <PageHeader title="RECURRING RITUALS" stats={habitStats} />

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-gutter items-start">
        <Panel title="New ritual" className="order-2 lg:order-1 lg:sticky lg:top-4">
          {error && (
            <div className="rounded-chip bg-signal-late/10 ring-1 ring-signal-late/30 px-3 py-2 text-[11px] text-signal-late mb-3">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-3.5 text-xs">
            <Field label="What is it">
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Fifty press-ups"
                className={fieldClass}
                required
              />
            </Field>

            <Field label="Trigger" hint="Tie it to something that already happens. It is the single biggest thing that makes a habit stick.">
              <input
                type="text"
                value={cue}
                onChange={(e) => setCue(e.target.value)}
                placeholder="After I put the kettle on"
                maxLength={200}
                className={fieldClass}
              />
            </Field>

            <Field label="On a bad day" hint="The two-minute version. Doing it still counts — a habit you can keep on the worst day survives the weeks the full one would not.">
              <input
                type="text"
                value={minimumViable}
                onChange={(e) => setMinimumViable(e.target.value)}
                placeholder="Five of them"
                maxLength={200}
                className={fieldClass}
              />
            </Field>

            {/* Off unless asked for. Most habits are better as a tick, and
                the field above is the stronger version of the same idea —
                so this reads as an option, never as the next question. */}
            <div className="pt-0.5">
              <label className="inline-flex items-center gap-2 cursor-pointer text-[11px] text-ink-muted">
                <input
                  type="checkbox"
                  checked={counts}
                  onChange={(e) => setCounts(e.target.checked)}
                  data-testid="habit-counts"
                  className="accent-signal-self w-3.5 h-3.5"
                />
                Count an amount, not just a tick
              </label>
            </div>

            {counts && (
              <div className="space-y-3.5 rounded-tile bg-bat-surface/60 ring-1 ring-bat-line p-3">
                <div className="grid grid-cols-2 gap-2">
                  <Field label="How much">
                    <input
                      type="number"
                      min="0"
                      step="any"
                      value={goal}
                      onChange={(e) => setGoal(e.target.value)}
                      placeholder="5"
                      data-testid="habit-goal"
                      className={fieldClass}
                    />
                  </Field>
                  <Field label="Of what">
                    <input
                      type="text"
                      value={unit}
                      onChange={(e) => setUnit(e.target.value)}
                      placeholder="pages"
                      maxLength={20}
                      data-testid="habit-unit"
                      className={fieldClass}
                    />
                  </Field>
                </div>

                <Field label="Adding it up" hint="Partial progress is kept either way — but it earns nothing and keeps nothing until it reaches the goal.">
                  <Segmented
                    value={entryMode}
                    onChange={setEntryMode}
                    options={[
                      { value: 'auto', label: 'A tap at a time' },
                      { value: 'manual', label: 'Type it' },
                      { value: 'all', label: 'All at once' },
                    ]}
                  />
                </Field>

                {entryMode === 'auto' && (
                  <Field label="One tap adds" hint="Leave it empty and a tap logs the whole goal.">
                    <input
                      type="number"
                      min="0"
                      step="any"
                      value={step}
                      onChange={(e) => setStep(e.target.value)}
                      placeholder="1"
                      data-testid="habit-step"
                      className={fieldClass}
                    />
                  </Field>
                )}
              </div>
            )}

            <Field label="How often">
              <select value={frequency} onChange={(e) => setFrequency(e.target.value)} className={fieldClass}>
                <option value="daily">Every day</option>
                <option value="weekly">On certain days</option>
                <option value="monthly">Once a month, on a date</option>
                <option value="interval">Every few days</option>
              </select>
            </Field>

            {/* "Every week" used to mean "some day, who knows". Saying which
                days is the whole point of choosing it. */}
            {/* A labelled group, not a Field: a <label> may wrap one form
                control, not seven buttons. Inside one, each button's
                accessible name is computed from the whole label rather than
                its own text, so a screen reader announces the same thing
                seven times. */}
            {/* Two different promises. Three named days is the stricter one
                and more than most people can keep; "three times, you pick"
                is the version that survives a bad Tuesday. The server
                refuses both at once, so the form makes you choose. */}
            {frequency === 'weekly' && (
              <div>
                <span className="mb-1.5 block text-[10px] font-mono uppercase tracking-[0.14em] text-ink-muted">
                  How you want to keep it
                </span>
                <Segmented
                  label="How you want to keep it"
                  value={weeklyMode}
                  onChange={setWeeklyMode}
                  options={[
                    { value: 'days', label: 'Certain days' },
                    { value: 'times', label: 'N times a week' },
                  ]}
                />
              </div>
            )}

            {frequency === 'weekly' && weeklyMode === 'times' && (
              <Field label="How many times a week" hint="Whichever days they land on. The week counts as kept once you reach the number.">
                <input
                  type="number"
                  min={1}
                  max={7}
                  value={timesPerWeek}
                  onChange={(e) => setTimesPerWeek(e.target.value)}
                  className={fieldClass}
                />
              </Field>
            )}

            {frequency === 'weekly' && weeklyMode === 'days' && (
              <div role="group" aria-label="Which days">
                <span className="mb-1.5 block text-[10px] font-mono uppercase tracking-[0.14em] text-ink-muted">
                  Which days
                </span>
                <div className="flex flex-wrap gap-1">
                  {WEEKDAYS.map((label, i) => {
                    const on = weekdays.includes(i);
                    return (
                      <button
                        key={label}
                        type="button"
                        aria-pressed={on}
                        onClick={() => setWeekdays(on ? weekdays.filter((d) => d !== i) : [...weekdays, i])}
                        className={`px-2 py-1 rounded-chip text-[10px] font-mono uppercase tracking-wider
                          transition-all duration-200 ease-soft active:scale-[0.94]
                          focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-self/60 ${
                          on ? 'bg-signal-self text-bat-bg font-bold' : 'bg-bat-raised text-ink-faint ring-1 ring-bat-line hover:text-ink-muted'
                        }`}
                      >
                        {label}
                      </button>
                    );
                  })}
                </div>
                <span className="mt-1.5 block text-[10px] leading-snug text-ink-faint">
                  Leave all unticked for "any day that week".
                </span>
              </div>
            )}

            {frequency === 'monthly' && (
              <Field label="Which date" hint="The 31st happens on the last day of shorter months.">
                <input type="number" min={1} max={31} value={dayOfMonth}
                  onChange={(e) => setDayOfMonth(e.target.value)}
                  placeholder="1" className={fieldClass} />
              </Field>
            )}

            {frequency === 'interval' && (
              <Field label="Every how many days" hint="Counted from today.">
                <input type="number" min={1} max={365} value={intervalDays}
                  onChange={(e) => setIntervalDays(e.target.value)}
                  placeholder="3" className={fieldClass} />
              </Field>
            )}

            <Field label="Notes">
              <textarea
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Anything you'll want to remember."
                className={`${fieldClass} h-16 resize-none`}
              />
            </Field>

            <Button type="submit" tone="self" disabled={loading} className="w-full py-2.5">
              {loading ? 'Saving...' : 'Start tracking'}
            </Button>
          </form>
        </Panel>

        <div className="order-1 lg:order-2 lg:col-span-2 space-y-gutter">
          {actionError && (
            <div className="rounded-chip bg-signal-late/10 ring-1 ring-signal-late/30 px-3 py-2 text-[11px] text-signal-late">
              {actionError}
            </div>
          )}

          <Panel title="Still to keep" meta={`${pending.length}`} bodyClassName="p-3 space-y-2">
            {habits.length === 0 ? (
              <EmptyState>Nothing tracked yet</EmptyState>
            ) : pending.length === 0 ? (
              <EmptyState compact>All kept — come back tomorrow</EmptyState>
            ) : (
              pending.map((habit) => (
                <HabitRow
                  key={habit.id}
                  habit={habit}
                  kept={false}
                  onCheckIn={handleCheckIn} onLogAmount={setLogging}
                  onDelete={handleDelete}
                  onSetTargetDate={handleSetTargetDate}
                  onRest={handleRest} onFocusOn={onFocusOn}
                  onOpenDetail={openDetail}
                />
              ))
            )}
          </Panel>

          {notDueToday.length > 0 && (
            <details>
              <summary className="text-[10px] font-mono uppercase tracking-[0.14em] text-ink-faint hover:text-ink-muted cursor-pointer px-1 py-2 transition-colors duration-200">
                Not due today ({notDueToday.length})
              </summary>
              <div className="space-y-2 mt-2">
                {notDueToday.map((habit) => (
                  <HabitRow key={habit.id} habit={habit} kept
                    onCheckIn={handleCheckIn} onLogAmount={setLogging} onDelete={handleDelete}
                    onSetTargetDate={handleSetTargetDate} onRest={handleRest} onFocusOn={onFocusOn}
                    onOpenDetail={openDetail} />
                ))}
              </div>
            </details>
          )}

          {/* Finished, not failed and not deleted: the end date arriving is
              the habit doing what it was told. Nothing is taken back — the
              points are earned and `best_streak` is never reset. */}
          {finished.length > 0 && (
            <details data-testid="habits-finished">
              <summary className="text-[10px] font-mono uppercase tracking-[0.14em] text-ink-faint hover:text-ink-muted cursor-pointer px-1 py-2 transition-colors duration-200">
                Finished ({finished.length})
              </summary>
              <p className="px-1 pb-2 text-[10px] leading-relaxed text-ink-faint">
                These reached the end date you set. They ask for nothing now,
                and everything they earned is kept.
              </p>
              <div className="space-y-2 mt-1 opacity-60">
                {finished.map((habit) => (
                  <HabitRow key={habit.id} habit={habit} kept
                    onCheckIn={handleCheckIn} onLogAmount={setLogging} onDelete={handleDelete}
                    onSetTargetDate={handleSetTargetDate} onRest={handleRest} onFocusOn={onFocusOn}
                    onOpenDetail={openDetail} />
                ))}
              </div>
            </details>
          )}

          {/* Kept habits used to vanish from the screen entirely, so you could
              not see what you had already done — only what you had not. */}
          {kept.length > 0 && (
            <details>
              <summary className="text-[10px] font-mono uppercase tracking-[0.14em] text-ink-faint hover:text-ink-muted cursor-pointer px-1 py-2 transition-colors duration-200">
                Kept ({kept.length})
              </summary>
              <div className="space-y-2 mt-2">
                {kept.map((habit) => (
                  <HabitRow
                    key={habit.id}
                    habit={habit}
                    kept
                    onCheckIn={handleCheckIn} onLogAmount={setLogging}
                    onDelete={handleDelete}
                    onSetTargetDate={handleSetTargetDate}
                    onRest={handleRest} onFocusOn={onFocusOn}
                    onOpenDetail={openDetail}
                  />
                ))}
              </div>
            </details>
          )}
        </div>
      </div>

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
          className="fixed bottom-5 left-1/2 -translate-x-1/2 z-[60] animate-rise-in
            rounded-chip bg-bat-raised ring-1 ring-bat-line-strong shadow-lift
            px-4 py-2 text-[11px] text-ink-muted max-w-[90vw] truncate"
        >
          {flash}
        </div>
      )}
    </div>
  );
}

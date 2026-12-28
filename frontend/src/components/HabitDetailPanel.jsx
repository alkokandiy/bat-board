import React, { useEffect, useState } from 'react';
import { X } from 'lucide-react';
import { api } from '../utils/api';
import { StatTile, Button, EmptyState } from './ui';
import AmountDialog from './AmountDialog';

const WEEKDAY_HEADERS = ['M', 'T', 'W', 'T', 'F', 'S', 'S'];

const STATE_STYLES = {
  done: 'bg-signal-self text-bat-bg ring-1 ring-signal-self',
  // Before the habit existed. Nearly invisible on purpose: these days are
  // not a record of anything, and giving them weight would invite the same
  // misreading the red squares did.
  before: 'bg-transparent text-ink-faint/25',
  // A rest is a decision, not a gap. It has to look like the neutral thing
  // it is, or the calendar tells the person off for taking one.
  rested: 'bg-bat-raised text-ink-muted ring-1 ring-bat-line-strong',
  missed: 'bg-signal-late/20 text-signal-late ring-1 ring-signal-late/40',
  not_due: 'bg-transparent text-ink-faint/40',
  upcoming: 'bg-transparent text-ink-faint ring-1 ring-bat-line',
  // The day being lived in. Outlined in the colour that means "kept" but
  // not filled with it: the shape of a done day, waiting to be one.
  today: 'bg-signal-self/10 text-ink ring-1 ring-signal-self/70 font-bold',
};

const STATE_LABELS = {
  done: 'Done',
  before: 'Not started yet',
  rested: 'Rested',
  missed: 'Missed',
  not_due: 'Not due',
  upcoming: 'Upcoming',
  today: 'Today, still open',
};

const LEGEND_SWATCHES = {
  done: 'bg-signal-self',
  before: 'bg-bat-surface/50 ring-1 ring-bat-line/30',
  rested: 'bg-bat-raised ring-1 ring-bat-line-strong',
  missed: 'bg-signal-late/30 ring-1 ring-signal-late/50',
  not_due: 'bg-bat-surface ring-1 ring-bat-line/50',
  upcoming: 'bg-transparent ring-1 ring-bat-line-strong',
  today: 'bg-signal-self/10 ring-1 ring-signal-self/70',
};

const LEGEND_ORDER = ['done', 'today', 'rested', 'missed', 'not_due', 'upcoming', 'before'];

const toMonthString = (date) =>
  `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`;

const monthLabel = (month) => {
  const [year, m] = month.split('-').map(Number);
  return new Date(year, m - 1, 1).toLocaleDateString('en-US', { month: 'long', year: 'numeric' });
};

// Monday-first, derived from the date itself. Indexing into the payload would
// be right only when the month happens to start on a Monday.
const weekdayIndex = (dateStr) => {
  const d = new Date(`${dateStr}T00:00:00`);
  return (d.getDay() + 6) % 7;
};

const dayNumber = (dateStr) => Number(dateStr.slice(8, 10));

// Whether a square can be tapped is the server's answer, not a guess from
// its colour. It was a guess once — `done` or `missed` — which shut out the
// likeliest day of the month to be tapped. The rule turns on the user's own
// today, which this side cannot know: the device's local date is not the
// day their habits run on. It is also wider than the colours suggest, and
// deliberately so: a Mondays-only habit shows `not_due` on a Thursday, yet
// somebody who did it anyway is entitled to say so.
const isEditable = (day) => day.editable === true;

export default function HabitDetailPanel({ habitId, habitName, habit = null, onClose, onChanged }) {
  const [month, setMonth] = useState(() => toMonthString(new Date()));
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [busyDay, setBusyDay] = useState(null);
  const [version, setVersion] = useState(0);
  // The day whose amount is being typed, on a habit that counts.
  const [asking, setAsking] = useState(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    // The previous month deliberately STAYS on screen while the next one
    // loads. Clearing it collapsed the dialog to the height of one line of
    // text and then snapped it back, which read as the thing breaking every
    // time you pressed an arrow. A month grid is always about the same size,
    // so holding the old one keeps the box still.
    api.getHabitHistory(habitId, month)
      .then((result) => {
        if (!cancelled) setData(result);
      })
      .catch((err) => {
        if (!cancelled) setError(err.message || 'Could not load this habit.');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [habitId, month, version]);

  /**
   * Put a past day right.
   *
   * He read four pages yesterday and again today, tapped today, and the
   * calendar said he had missed yesterday — with no way to say otherwise.
   * A record you cannot correct quietly teaches that the record is not
   * worth keeping straight.
   *
   * Tapping is a toggle in both directions on purpose: a calendar you can
   * tap is a calendar you can mistap, and an edit that only goes one way is
   * a trap rather than a correction.
   */
  const toggleDay = async (day) => {
    if (!isEditable(day) || busyDay) return;
    // A habit that counts is asked for its number, whichever way the day
    // stands. A bare check-in here logged the whole goal, on top of anything
    // already there, and taking one back threw the real number away.
    if (data.goal > 0) {
      setAsking(day);
      return;
    }
    setBusyDay(day.date);
    setError(null);
    try {
      if (day.state === 'done') {
        await api.removeHabitCheckIn(habitId, day.date);
      } else {
        await api.checkInHabit(habitId, day.date);
      }
      setVersion((v) => v + 1);
      // The streak and the points moved, and they are on the screen behind
      // this dialog.
      await onChanged?.();
    } catch (err) {
      setError(err.message || 'That day would not change.');
    } finally {
      setBusyDay(null);
    }
  };

  const saveAmount = async (id, amount, mode) => {
    await api.logHabitAmount(id, { amount, mode, on: asking.date });
    setVersion((v) => v + 1);
    await onChanged?.();
  };

  // Escape closes it; every other dialog on the web does, and nothing here
  // is held unsaved — each tap has already been written when it returns.
  useEffect(() => {
    const onKey = (e) => { 
      if (e.key !== 'Escape') return;
      // The box on top first, then the record under it.
      if (asking) setAsking(null); else onClose?.();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose, asking]);

  const currentMonth = toMonthString(new Date());
  const canGoForward = month < currentMonth;

  const changeMonth = (offset) => {
    const [year, m] = month.split('-').map(Number);
    const next = new Date(year, m - 1 + offset, 1);
    const nextMonth = toMonthString(next);
    if (nextMonth > currentMonth) return;
    setMonth(nextMonth);
  };

  const leadingBlanks = data && data.days.length ? weekdayIndex(data.days[0].date) : 0;
  // The chart's ceiling: the goal, or the biggest day if somebody went
  // well past it. Scaling to the goal alone would clip a 12-page day on a
  // 5-page habit to look identical to a 5-page one.
  // A little headroom over whichever is larger, so the goal line sits
  // inside the box rather than flush along its top edge — where it reads
  // as the frame of the chart instead of as a line to reach.
  const chartMax = data && data.goal > 0
    ? Math.max(data.goal, ...data.days.map((d) => d.amount || 0)) * 1.15
    : 1;

  return (
    // A dialog, not a panel below the list. It used to render underneath
    // everything, so it looked like the button had done nothing and was only
    // found by scrolling. A record you have to hunt for is a record nobody
    // reads.
    <>
    <div
      className="fixed inset-0 z-50 flex items-end sm:items-center justify-center p-0 sm:p-4 bg-black/70 backdrop-blur-md"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={`Record for ${data?.name || habitName || 'this habit'}`}
        data-testid="habit-detail-dialog"
        className="w-full max-w-lg max-h-[88dvh] overflow-y-auto pb-safe rounded-t-2xl sm:rounded-card
          bg-gradient-to-b from-bat-surface to-bat-bg ring-1 ring-bat-line-strong shadow-lift
          animate-rise-in"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-3 px-5 py-3.5
          border-b border-white/[0.04] sticky top-0 bg-bat-surface/95 backdrop-blur z-10">
          <h2 className="text-[11px] font-mono uppercase tracking-[0.14em] text-ink-muted truncate">
            {data?.name || habitName || 'HABIT'}
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close habit history"
            className="text-ink-faint hover:text-ink transition-colors duration-200 shrink-0"
          >
            <X size={14} />
          </button>
        </div>

        {/* A floor under the body. A month grid plus its legend and figures is
            always about this tall, so reserving it stops the dialog jumping
            between the first paint and the data arriving. */}
        <div className="p-4 space-y-4 min-h-[26rem]">
      <div className="flex items-center justify-between gap-3">
        <Button
          tone="ghost"
          size="sm"
          onClick={() => changeMonth(-1)}
          aria-label="Previous month"
        >
          ←
        </Button>
        <span className="text-xs font-mono uppercase tracking-widest text-ink-muted">
          {monthLabel(month)}
        </span>
        <Button
          tone="ghost"
          size="sm"
          onClick={() => changeMonth(1)}
          disabled={!canGoForward}
          aria-label="Next month"
        >
          →
        </Button>
      </div>

      {error && (
        <div className="rounded-chip bg-signal-late/10 ring-1 ring-signal-late/30 px-3 py-2 text-[11px] text-signal-late">
          {error}
        </div>
      )}

      {!error && loading && !data && (
        <div className="py-20 text-center text-ink-faint font-mono text-xs">GATHERING THE RECORD...</div>
      )}

      {!error && data && data.days.length === 0 && (
        <EmptyState>Nothing recorded this month</EmptyState>
      )}

      {!error && data && data.days.length > 0 && (
        <div
          data-testid="habit-month"
          aria-busy={loading || undefined}
          className={`space-y-4 transition-opacity duration-150 ${loading ? 'opacity-40' : ''}`}
        >
          <div>
            <div className="grid grid-cols-7 gap-1 mb-1">
              {WEEKDAY_HEADERS.map((label, i) => (
                <div key={`${label}-${i}`} className="text-center text-[9px] font-mono uppercase tracking-widest text-ink-faint">
                  {label}
                </div>
              ))}
            </div>
            <div className="grid grid-cols-7 gap-1">
              {Array.from({ length: leadingBlanks }, (_, i) => (
                <div key={`blank-${i}`} aria-hidden="true" />
              ))}
              {data.days.map((d) => {
                const editable = isEditable(d);
                const counted = data.goal > 0;
                const how = counted && d.amount > 0
                  ? `, ${d.amount} of ${data.goal}${data.unit ? ` ${data.unit}` : ''}` : '';
                const label = `${d.date}: ${STATE_LABELS[d.state] || d.state}${how}`;
                const does = counted ? 'Write how much you did'
                  : d.state === 'done' ? 'Take this check-in back' : 'Check in for this day';
                return (
                  <button
                    key={d.date}
                    type="button"
                    disabled={!editable || !!busyDay}
                    data-testid={`habit-day-${d.date}`}
                    data-state={d.state}
                    data-editable={editable || undefined}
                    aria-pressed={editable ? d.state === 'done' : undefined}
                    aria-label={editable
                      ? `${label}. ${does}`
                      : label}
                    title={editable
                      ? `${d.date} · ${STATE_LABELS[d.state]}${how} — tap to change`
                      : `${d.date} · ${STATE_LABELS[d.state] || d.state}`}
                    onClick={() => toggleDay(d)}
                    className={`aspect-square w-full rounded-chip flex items-center justify-center
                      text-[11px] font-mono tabular-nums transition-all duration-150
                      ${editable
                        // The focus ring is only on the cells that take a
                        // tap. Putting it on every cell dressed a rest day
                        // in the colour that means "kept".
                        ? `cursor-pointer hover:brightness-125 hover:scale-[1.06]
                           focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-self/60`
                        : 'cursor-default'}
                      ${busyDay === d.date ? 'opacity-50' : ''}
                      ${STATE_STYLES[d.state] || STATE_STYLES.not_due}`}
                  >
                    {dayNumber(d.date)}
                  </button>
                );
              })}
            </div>
          </div>

          <p className="text-[10px] font-mono text-ink-faint">
            {data.goal > 0
              ? `Tap any day up to today to write how ${data.unit ? `many ${data.unit}` : 'much'} you did.`
              : 'Tap any day up to today to check in, or to take a check-in back.'}
          </p>

          <div data-testid="habit-legend" className="flex flex-wrap items-center gap-x-4 gap-y-2">
            {LEGEND_ORDER.map((state) => (
              <span key={state} className="inline-flex items-center gap-1.5 text-[10px] font-mono text-ink-faint">
                <span className={`w-2.5 h-2.5 rounded-[3px] ${LEGEND_SWATCHES[state]}`} aria-hidden="true" />
                {STATE_LABELS[state]}
              </span>
            ))}
          </div>

          {/* The daily-goals chart, for a habit that counts. One bar a day
              against the goal line, and bars SHORT of the line are drawn —
              that is the whole point of keeping amounts: a month of
              four-page days against a five-page goal is a different story
              from a month of nothing, and the calendar above cannot tell
              them apart because neither was a kept day. */}
          {data.goal > 0 && (
            <div data-testid="habit-goal-chart" className="space-y-1.5">
              <div className="flex items-baseline justify-between">
                <span className="text-[10px] font-mono uppercase tracking-[0.14em] text-ink-muted">
                  Against the goal
                </span>
                <span className="text-[10px] font-mono text-ink-faint tabular-nums">
                  {data.amount_this_month ?? 0}{data.unit ? ` ${data.unit}` : ''} this month
                </span>
              </div>
              <div className="relative h-16 flex items-end gap-[2px]">
                {/* The goal line itself, so a short bar is visibly short of
                    something rather than just small. */}
                <div
                  aria-hidden
                  className="absolute left-0 right-0 border-t border-dashed border-signal-self/40"
                  style={{ bottom: `${(data.goal / chartMax) * 100}%` }}
                />
                {data.days.map((d) => {
                  const amount = d.amount || 0;
                  const met = amount >= data.goal;
                  return (
                    <div
                      key={d.date}
                      title={`${d.date}: ${amount}${data.unit ? ` ${data.unit}` : ''} of ${data.goal}`}
                      className="flex-1 min-w-0 flex items-end"
                      style={{ height: '100%' }}
                    >
                      <div
                        className={`w-full rounded-t-[2px] transition-all duration-200 ${
                          amount === 0 ? 'bg-bat-surface'
                            : met ? 'bg-signal-good' : 'bg-signal-self/50'}`}
                        style={{ height: `${Math.max(amount > 0 ? 4 : 2, (amount / chartMax) * 100)}%` }}
                      />
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {(habit?.description || habit?.focus_minutes > 0) && (
            <p className="text-xs leading-relaxed text-ink-muted">
              {[habit.description, habit.focus_minutes > 0 && `${habit.focus_minutes} minutes of focus on it so far.`]
                .filter(Boolean).join(' · ')}
            </p>
          )}

          <div data-testid="habit-figures" className="grid grid-cols-2 sm:grid-cols-3 gap-3">
            <StatTile
              label="Check-in rate"
              value={data.check_in_rate == null ? '—' : `${data.check_in_rate}%`}
              hint={`${data.done_this_month} done · ${data.rested_this_month} rested`}
            />
            <StatTile label="Done this month" value={data.done_this_month} />
            <StatTile label="Current streak" value={data.streak} />
            <StatTile label="Best streak" value={data.best_streak} />
            <StatTile label="Total check-ins" value={data.total_check_ins} />
            {data.goal > 0 && (
              <StatTile
                label={data.unit ? `${data.unit} this month` : 'Logged this month'}
                value={data.amount_this_month ?? 0}
                hint={`goal ${data.goal}${data.unit ? ` ${data.unit}` : ''} a time`}
              />
            )}
          </div>
        </div>
      )}
        </div>
      </div>
    </div>
    {asking && (
      <AmountDialog
        habit={{ id: habitId, name: data.name, goal: data.goal, unit: data.unit }}
        day={asking}
        onClose={() => setAsking(null)}
        onSubmit={saveAmount}
      />
    )}
    </>
  );
}

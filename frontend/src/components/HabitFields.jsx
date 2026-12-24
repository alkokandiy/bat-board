import React from 'react';
import { Field, Segmented, fieldClass } from './ui';

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

// Every field a habit has, and the one place that turns them into what the
// server takes. Two forms that each built their own payload is how the
// library came to make habits that the habits screen could not: the short
// one left `step` and `entry_mode` out, so a tap logged the whole goal and
// there was no way to type the pages you actually read.
const EMPTY = {
  name: '',
  description: '',
  frequency: 'daily',
  cue: '',
  minimumViable: '',
  weekdays: [],
  weeklyMode: 'days',
  timesPerWeek: '3',
  counts: false,
  goal: '',
  unit: '',
  step: '',
  entryMode: 'auto',
  dayOfMonth: '',
  intervalDays: '',
};

/**
 * @param lockedUnit  The library passes the material's unit. Counting is then
 *   not a choice — a book is pages whatever anyone decides — so `counts` is
 *   held on, and the unit is shown rather than typed. It belongs to the hook
 *   and not only to the markup: the payload has to know too, or the goal is
 *   dropped on the way out and the habit arrives as a tick.
 */
/** Fill the form from a habit the server already has. */
export function valuesOf(habit) {
  if (!habit) return EMPTY;
  // Split BEFORE converting, and drop the empties first: "".split(',') is
  // [""], and Number("") is 0, so a habit with no chosen days opened with
  // Monday already ticked.
  const weekdays = (habit.weekdays || '')
    .split(',')
    .map((d) => d.trim())
    .filter(Boolean)
    .map(Number)
    .filter((d) => Number.isInteger(d) && d >= 0 && d <= 6);
  return {
    ...EMPTY,
    name: habit.name || '',
    description: habit.description || '',
    frequency: habit.frequency || 'daily',
    cue: habit.cue || '',
    minimumViable: habit.minimum_viable || '',
    weekdays,
    // Which of the two weekly promises this habit made. Stored as the one
    // that is set, so the form opens on the answer already given.
    weeklyMode: habit.times_per_period > 1 ? 'times' : 'days',
    timesPerWeek: String(habit.times_per_period || 3),
    counts: habit.goal > 0,
    goal: habit.goal > 0 ? String(habit.goal) : '',
    unit: habit.unit || '',
    step: habit.step > 0 ? String(habit.step) : '',
    entryMode: habit.entry_mode || 'auto',
    dayOfMonth: habit.day_of_month ? String(habit.day_of_month) : '',
    intervalDays: habit.interval_days ? String(habit.interval_days) : '',
  };
}

export function useHabitForm({ lockedUnit = null, habit = null } = {}) {
  const [values, setValues] = React.useState(() => valuesOf(habit));
  const set = (key, value) => setValues((v) => ({ ...v, [key]: value }));
  const reset = () => setValues(valuesOf(habit));
  const counts = lockedUnit ? true : values.counts;

  // The whole contract, in one place. Callers send this and nothing else.
  const payload = () => ({
    name: values.name.trim(),
    description: values.description.trim() || null,
    frequency: values.frequency,
    cue: values.cue.trim() || null,
    minimum_viable: values.minimumViable.trim() || null,
    weekdays: values.frequency === 'weekly' && values.weeklyMode === 'days' && values.weekdays.length
      ? [...values.weekdays].sort((a, b) => a - b).join(',')
      : null,
    // Exactly one of the two ever leaves here. Sending both is a 400, and
    // rightly so: naming the days already says how many.
    times_per_period: values.frequency === 'weekly' && values.weeklyMode === 'times' && values.timesPerWeek
      ? Number(values.timesPerWeek)
      : null,
    day_of_month: values.frequency === 'monthly' && values.dayOfMonth ? Number(values.dayOfMonth) : null,
    interval_days: values.frequency === 'interval' && values.intervalDays ? Number(values.intervalDays) : null,
    // All four or none. A unit with nothing to count, or a step with no
    // goal, are fields that would reappear attached to a different number
    // later.
    ...(counts && Number(values.goal) > 0 ? {
      goal: Number(values.goal),
      unit: lockedUnit || values.unit.trim() || null,
      step: values.entryMode === 'auto' && Number(values.step) > 0 ? Number(values.step) : null,
      entry_mode: values.entryMode,
    } : {}),
  });

  // An edit is not a creation with fewer fields. Every Optional on the
  // server means "leave this alone", so a field the person emptied has to
  // travel as the value that CLEARS it — "" for the words, 1 for a count
  // that is no longer a count — or emptying anything would silently do
  // nothing. Measured against the service, not assumed.
  const editPayload = () => {
    const weekly = values.frequency === 'weekly';
    return {
      ...payload(),
      description: values.description.trim(),
      cue: values.cue.trim(),
      minimum_viable: values.minimumViable.trim(),
      // "" is the empty set of days; 1 is stored as "no number was given".
      weekdays: weekly && values.weeklyMode === 'days'
        ? [...values.weekdays].sort((a, b) => a - b).join(',')
        : '',
      times_per_period: weekly && values.weeklyMode === 'times' && values.timesPerWeek
        ? Number(values.timesPerWeek)
        : 1,
      // 0 is the documented way back out of counting, and it takes the
      // step and the unit with it.
      goal: counts && Number(values.goal) > 0 ? Number(values.goal) : 0,
    };
  };

  const valid = Boolean(values.name.trim()) && (!counts || Number(values.goal) > 0);

  return { values, set, reset, payload, editPayload, valid, lockedUnit, counts };
}

export default function HabitFields({ form, idPrefix = 'habit' }) {
  const { values, set, lockedUnit, counts } = form;

  return (
    <>
      <Field label="What is it">
        <input
          type="text"
          value={values.name}
          onChange={(e) => set('name', e.target.value)}
          placeholder="Fifty press-ups"
          aria-label="Habit name"
          className={fieldClass}
          required
        />
      </Field>

      <Field label="Trigger" hint="Tie it to something that already happens. It is the single biggest thing that makes a habit stick.">
        <input
          type="text"
          value={values.cue}
          onChange={(e) => set('cue', e.target.value)}
          placeholder="After I put the kettle on"
          maxLength={200}
          className={fieldClass}
        />
      </Field>

      <Field label="On a bad day" hint="The two-minute version. Doing it still counts — a habit you can keep on the worst day survives the weeks the full one would not.">
        <input
          type="text"
          value={values.minimumViable}
          onChange={(e) => set('minimumViable', e.target.value)}
          placeholder="Five of them"
          maxLength={200}
          className={fieldClass}
        />
      </Field>

      {/* Off unless asked for. Most habits are better as a tick, and the
          field above is the stronger version of the same idea — so this
          reads as an option, never as the next question. Hidden entirely
          when the unit is fixed: there is nothing left to decide. */}
      {!lockedUnit && (
        <div className="pt-0.5">
          <label className="inline-flex items-center gap-2 cursor-pointer text-[11px] text-ink-muted">
            <input
              type="checkbox"
              checked={values.counts}
              onChange={(e) => set('counts', e.target.checked)}
              data-testid={`${idPrefix}-counts`}
              className="accent-signal-self w-3.5 h-3.5"
            />
            Count an amount, not just a tick
          </label>
        </div>
      )}

      {counts && (
        <div className="space-y-3.5 rounded-tile bg-bat-surface/60 ring-1 ring-bat-line p-3">
          <div className="grid grid-cols-2 gap-2">
            <Field label="How much">
              <input
                type="number"
                min="0"
                step="any"
                value={values.goal}
                onChange={(e) => set('goal', e.target.value)}
                placeholder="5"
                aria-label={lockedUnit ? `How many ${lockedUnit} each time` : 'How much'}
                data-testid={`${idPrefix}-goal`}
                className={fieldClass}
              />
            </Field>
            <Field label="Of what">
              {lockedUnit ? (
                <div className={`${fieldClass} text-ink-muted`} data-testid={`${idPrefix}-unit-fixed`}>
                  {lockedUnit}
                </div>
              ) : (
                <input
                  type="text"
                  value={values.unit}
                  onChange={(e) => set('unit', e.target.value)}
                  placeholder="pages"
                  maxLength={20}
                  data-testid={`${idPrefix}-unit`}
                  className={fieldClass}
                />
              )}
            </Field>
          </div>

          <Field label="Adding it up" hint="Partial progress is kept either way — but it earns nothing and keeps nothing until it reaches the goal.">
            <Segmented
              value={values.entryMode}
              onChange={(v) => set('entryMode', v)}
              options={[
                { value: 'auto', label: 'A tap at a time' },
                { value: 'manual', label: 'Type it' },
                { value: 'all', label: 'All at once' },
              ]}
            />
          </Field>

          {/* The hint names no unit: units here are plural, so working one
              into the sentence produces "one pages at a time". */}
          {values.entryMode === 'auto' && (
            <Field label="One tap adds" hint="Leave it empty and a tap logs the whole goal, which is rarely what you want when the goal is a number you build up to.">
              <input
                type="number"
                min="0"
                step="any"
                value={values.step}
                onChange={(e) => set('step', e.target.value)}
                placeholder="1"
                data-testid={`${idPrefix}-step`}
                className={fieldClass}
              />
            </Field>
          )}
        </div>
      )}

      <Field label="How often">
        <select value={values.frequency} onChange={(e) => set('frequency', e.target.value)}
                aria-label="How often" className={fieldClass}>
          <option value="daily">Every day</option>
          <option value="weekly">On certain days</option>
          <option value="monthly">Once a month, on a date</option>
          <option value="interval">Every few days</option>
        </select>
      </Field>

      {/* Two different promises. Three named days is the stricter one and
          more than most people can keep; "three times, you pick" is the
          version that survives a bad Tuesday. The server refuses both at
          once, so the form makes you choose. */}
      {values.frequency === 'weekly' && (
        <div>
          <span className="mb-1.5 block text-[10px] font-mono uppercase tracking-[0.14em] text-ink-muted">
            How you want to keep it
          </span>
          <Segmented
            label="How you want to keep it"
            value={values.weeklyMode}
            onChange={(v) => set('weeklyMode', v)}
            options={[
              { value: 'days', label: 'Certain days' },
              { value: 'times', label: 'N times a week' },
            ]}
          />
        </div>
      )}

      {values.frequency === 'weekly' && values.weeklyMode === 'times' && (
        <Field label="How many times a week" hint="Whichever days they land on. The week counts as kept once you reach the number.">
          <input
            type="number"
            min={1}
            max={7}
            value={values.timesPerWeek}
            onChange={(e) => set('timesPerWeek', e.target.value)}
            className={fieldClass}
          />
        </Field>
      )}

      {/* A labelled group, not a Field: a <label> may wrap one form control,
          not seven buttons. Inside one, each button's accessible name is
          computed from the whole label rather than its own text, so a screen
          reader announces the same thing seven times. */}
      {values.frequency === 'weekly' && values.weeklyMode === 'days' && (
        <div role="group" aria-label="Which days">
          <span className="mb-1.5 block text-[10px] font-mono uppercase tracking-[0.14em] text-ink-muted">
            Which days
          </span>
          <div className="flex flex-wrap gap-1">
            {WEEKDAYS.map((label, i) => {
              const on = values.weekdays.includes(i);
              return (
                <button
                  key={label}
                  type="button"
                  aria-pressed={on}
                  onClick={() => set('weekdays', on
                    ? values.weekdays.filter((d) => d !== i)
                    : [...values.weekdays, i])}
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

      {values.frequency === 'monthly' && (
        <Field label="Which date" hint="The 31st happens on the last day of shorter months.">
          <input type="number" min={1} max={31} value={values.dayOfMonth}
            onChange={(e) => set('dayOfMonth', e.target.value)}
            placeholder="1" className={fieldClass} />
        </Field>
      )}

      {values.frequency === 'interval' && (
        <Field label="Every how many days" hint="Counted from today.">
          <input type="number" min={1} max={365} value={values.intervalDays}
            onChange={(e) => set('intervalDays', e.target.value)}
            placeholder="3" className={fieldClass} />
        </Field>
      )}

      <Field label="Notes">
        <textarea
          value={values.description}
          onChange={(e) => set('description', e.target.value)}
          placeholder="Anything you'll want to remember."
          className={`${fieldClass} h-16 resize-none`}
        />
      </Field>
    </>
  );
}

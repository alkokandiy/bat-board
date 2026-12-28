import React, { useState } from 'react';
import { Button, Field, Segmented, fieldClass } from './ui';

// Not `dayLabel`: that one speaks of due dates, and would call last Friday
// "3 days late".
const spoken = (date) => new Date(`${date}T00:00:00`)
  .toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' });

/**
 * How much was done, for a habit that counts.
 *
 * One box for today and for every day before it. The calendar had a second
 * way in, a bare check-in, and that logged the whole goal for a day nobody
 * had said a number about.
 *
 * @param day  A past day being put right: `{ date, amount }`. Without it the
 *   box is about now.
 */
export default function AmountDialog({ habit, day = null, onClose, onSubmit }) {
  // Saving replaces one day, so the box opens on one day. On a weekly goal
  // it opened on the week's total and put all of it onto today.
  const logged = (day ? day.amount : habit.amount_today ?? habit.amount_this_period) ?? 0;
  const inAll = day ? logged : habit.amount_this_period ?? logged;
  // A past day with nothing on it opens empty: a waiting 0 has to be deleted
  // before the real number can be typed.
  const start = day && !logged ? '' : String(logged);
  // Pre-filled with what is already logged, in `set` mode: the commonest
  // reason to open this box is that the number in it is wrong, and
  // starting from blank would make correcting a day an exercise in mental
  // arithmetic. Adding is one toggle away.
  const [mode, setMode] = useState('set');
  const [value, setValue] = useState(start);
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
      aria-label={`Log an amount on "${habit.name}"${day ? ` for ${day.date}` : ''}`}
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
            {day ? `${spoken(day.date)}: ` : ''}{inAll} of {habit.goal}{habit.unit ? ` ${habit.unit}` : ''}{day ? '' : ' so far'}
          </p>
        </div>

        <Segmented
          label="Add to it, or replace it"
          value={mode}
          onChange={(m) => { setMode(m); setValue(m === 'set' ? start : ''); }}
          options={[
            { value: 'set', label: 'Total is' },
            { value: 'add', label: 'Add' },
          ]}
        />

        <Field label={habit.unit ? `How many ${habit.unit}` : 'How many'}
               hint={mode === 'set' && inAll !== logged ? 'Just for today. The other days stay as they are.'
                 : day && logged > 0 && mode === 'set' ? 'Put 0 to clear this day.' : undefined}>
          {/* No `min` on purpose. The browser's own constraint check
              silently refuses to submit an out-of-range number, which left
              the guard in `submit` unreachable and the person staring at a
              Save button that did nothing. Saying why, in words, beats a
              native bubble that cannot be worded. */}
          <input
            type="number"
            step="any"
            autoFocus
            // Typing replaces what is there. Without it, correcting 15 to 5
            // quietly makes 155.
            onFocus={(e) => e.target.select()}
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

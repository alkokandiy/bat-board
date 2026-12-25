import React, { useEffect, useState } from 'react';
import { Pencil, Plus, Target, Trash2 } from 'lucide-react';
import { api } from '../utils/api';
import { Button, IconButton } from './ui';
import { fieldClass } from './ui/Field';
import { formatPlain, parseToMinor } from '../utils/money';

/**
 * Things you are saving for.
 *
 * The progress bar is the part everybody builds and the least useful thing on
 * the card. What a person actually wants to know is whether the date they
 * picked is reachable, and the only honest answer to that is their own
 * record — which is why "cleared in 2 of 6" sits beside the monthly figure
 * rather than the figure standing alone. A number nobody has ever managed and
 * a number they clear most months look identical until you say which it is.
 *
 * Every figure here is the server's. Nothing on this screen recomputes a
 * total, because a second implementation of the arithmetic is a second
 * opportunity to disagree with the ledger.
 */

function describePace(goal) {
  const pace = goal.pace;
  if (!pace || goal.reached) return null;
  if (pace.basis === 'thin') {
    return `Not enough months logged yet to say how fast this is going — ${pace.periods} of ${pace.needs_periods}.`;
  }
  if (pace.basis === 'other_currency') {
    // Saying a number of months here would mean guessing an exchange rate,
    // and a date made of a guessed rate is worse than no date.
    return `Your money comes in as ${pace.main_currency}, so how many months away this is depends on a rate nothing here knows.`;
  }
  if (pace.months_to_target == null) {
    return 'Nothing has been left over in a typical recent month, so this is not moving at the moment.';
  }
  // Past a couple of years, months stop being a unit anybody thinks in:
  // "642 months" is arithmetically right and tells you nothing, where
  // "54 years" makes the same answer legible — including when the honest
  // answer is that the goal is out of reach at this rate.
  const months = pace.months_to_target;
  const span = months >= 24
    ? `${Math.round(months / 12)} years`
    : `${months} ${months === 1 ? 'month' : 'months'}`;
  return `${span} at what you usually have spare — ${pace.projected_date}.`;
}

function Verdict({ goal }) {
  const v = goal.verdict;
  if (!v) return null;
  const cleared = v.cleared_in;
  const outOf = v.out_of;
  // Tone from the record, not from the size of the number. Never having
  // managed it is the thing worth colouring; a stretch is not a failure.
  const tone = cleared === undefined ? 'text-ink-muted'
    : cleared === 0 ? 'text-signal-late'
    : cleared * 2 >= outOf ? 'text-signal-good'
    : 'text-signal-self';
  return (
    <div className="mt-1.5 text-[11px] leading-relaxed" data-testid={`goal-verdict-${goal.id}`}>
      <span className="text-ink-muted">
        {v.overdue ? 'That date has passed. To finish it now' : `By ${goal.target_date}`}
        {' '}needs{' '}
      </span>
      <span className="font-mono tabular-nums text-ink">
        {formatPlain(v.required_monthly.minor, goal.currency)}
      </span>
      <span className="text-ink-muted">
        {v.months_left === 0 ? ' outright' : ' a month'}
      </span>
      {cleared !== undefined && (
        <span className={tone}>
          {' · '}
          {cleared === 0
            ? `not once in the last ${outOf}`
            : `cleared in ${cleared} of ${outOf}`}
        </span>
      )}
    </div>
  );
}

function GoalCard({ goal, onEdit }) {
  const pct = Math.round(goal.progress * 100);
  return (
    <div data-testid={`goal-${goal.id}`}
         className="px-1 py-3 border-b border-white/[0.03]">
      <div className="flex items-center gap-2">
        <span className="truncate text-sm text-ink">{goal.name}</span>
        {goal.reached && (
          <span className="shrink-0 text-[9px] font-mono tracking-widest text-signal-good
                           border border-signal-good/40 rounded px-1.5 py-0.5">
            REACHED
          </span>
        )}
        <IconButton className="ml-auto shrink-0" onClick={() => onEdit(goal)}
                    label={`Edit ${goal.name}`} icon={Pencil}
                    data-testid={`goal-edit-${goal.id}`} />
      </div>

      <div className="mt-1.5 flex items-baseline gap-1.5 font-mono text-sm tabular-nums">
        <span className="text-ink">{formatPlain(goal.saved.minor, goal.currency)}</span>
        <span className="text-ink-faint text-xs">of</span>
        <span className="text-ink-muted">{formatPlain(goal.target.minor, goal.currency)}</span>
        <span className="text-ink-faint text-xs">{goal.currency}</span>
        <span className="ml-auto text-xs text-ink-muted">{pct}%</span>
      </div>

      <div className="mt-2 h-1.5 rounded-full bg-bat-raised overflow-hidden"
           role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}
           aria-label={goal.name}>
        <div className={`h-full rounded-full transition-all ${
                goal.reached ? 'bg-signal-good' : 'bg-signal-self'}`}
             style={{ width: `${Math.max(pct, pct > 0 ? 2 : 0)}%` }} />
      </div>

      {describePace(goal) && (
        <div className="mt-2 text-[11px] leading-relaxed text-ink-muted"
             data-testid={`goal-pace-${goal.id}`}>
          {describePace(goal)}
        </div>
      )}
      <Verdict goal={goal} />

      {goal.accounts.length > 0 && (
        <div className="mt-1.5 text-[10px] text-ink-faint">
          From {goal.accounts.map((a) => a.name).join(', ')}
        </div>
      )}
    </div>
  );
}

function GoalDialog({ goal, accounts, currency, onSaved, onClose }) {
  const editing = !!goal;
  const [name, setName] = useState(goal?.name || '');
  const [amount, setAmount] = useState(
    goal ? String(goal.target.minor / 100) : '');
  // Fixed once the goal exists: the attached accounts are in it, and letting
  // it change would leave a target measured in units nothing else is in.
  const [cur, setCur] = useState(goal?.currency || currency || 'UZS');
  const [date, setDate] = useState(goal?.target_date || '');
  const [picked, setPicked] = useState(
    () => new Set((goal?.accounts || []).map((a) => a.id)));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  // Only accounts in the goal's currency can count toward it. Showing the
  // others greyed would invite the one mistake this feature must not make.
  const eligible = accounts.filter((a) => a.currency === cur);
  const currencies = [...new Set(accounts.map((a) => a.currency))];

  const toggle = (id) => setPicked((prev) => {
    const next = new Set(prev);
    if (next.has(id)) next.delete(id); else next.add(id);
    return next;
  });

  const submit = async (e) => {
    e.preventDefault();
    setError(null);
    const minor = parseToMinor(amount, cur);
    if (!name.trim()) { setError('Give it a name.'); return; }
    if (!minor || minor <= 0) { setError('Give it a target worth saving for.'); return; }
    setBusy(true);
    try {
      const body = {
        name: name.trim(),
        target_minor: minor,
        account_ids: [...picked],
        ...(date ? { target_date: date } : {}),
      };
      if (editing) {
        if (!date) body.clear_target_date = true;
        await api.updateFinanceGoal(goal.id, body);
      } else {
        await api.createFinanceGoal({ ...body, currency: cur });
      }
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
      await api.deleteFinanceGoal(goal.id);
      await onSaved();
      onClose();
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center p-0 sm:p-4
         bg-black/70 backdrop-blur-md" onClick={onClose}>
      <div role="dialog" aria-modal="true"
           aria-label={editing ? 'Edit this goal' : 'Something to save for'}
           data-testid="goal-dialog"
           className="w-full max-w-md max-h-[88dvh] overflow-y-auto pb-safe
             rounded-t-2xl sm:rounded-card
             bg-gradient-to-b from-bat-surface to-bat-bg ring-1 ring-bat-line-strong
             shadow-lift animate-rise-in"
           onClick={(e) => e.stopPropagation()}>
        {/* The padding is on an inner wrapper: `pb-safe` out there sets
            padding-bottom, which would eat a `p-4` on the same element. */}
        <form className="p-4 space-y-3" onSubmit={submit}>
          <div className="mx-auto mb-1 h-1 w-10 rounded-full bg-bat-line sm:hidden" />
          <h3 className="text-[11px] font-mono uppercase tracking-[0.14em] text-ink-muted">
            {editing ? 'This goal' : 'Something to save for'}
          </h3>

          <label className="block">
            <span className="text-[10px] font-mono uppercase tracking-wider text-ink-muted">What for</span>
            <input className={fieldClass} value={name} autoFocus
                   placeholder="The car"
                   data-testid="goal-name"
                   onChange={(e) => setName(e.target.value)} />
          </label>

          <div className="flex gap-2">
            <label className="block flex-1">
              <span className="text-[10px] font-mono uppercase tracking-wider text-ink-muted">How much</span>
              <input className={fieldClass} value={amount} inputMode="decimal"
                     placeholder="18 000 000"
                     data-testid="goal-amount"
                     onChange={(e) => setAmount(e.target.value)} />
            </label>
            <label className="block w-28">
              <span className="text-[10px] font-mono uppercase tracking-wider text-ink-muted">Currency</span>
              {editing ? (
                /* Not editable. The accounts attached to it are in this
                   currency, and changing it would leave the target measured
                   in units nothing it watches is denominated in. */
                <div className={`${fieldClass} opacity-60`} data-testid="goal-currency-fixed">{cur}</div>
              ) : (
                <select className={fieldClass} value={cur} data-testid="goal-currency"
                        onChange={(e) => { setCur(e.target.value); setPicked(new Set()); }}>
                  {currencies.map((c) => <option key={c} value={c}>{c}</option>)}
                </select>
              )}
            </label>
          </div>

          <label className="block">
            <span className="text-[10px] font-mono uppercase tracking-wider text-ink-muted">
              By when <span className="text-ink-faint">— optional</span>
            </span>
            <input type="date" className={fieldClass} value={date}
                   data-testid="goal-date"
                   onChange={(e) => setDate(e.target.value)} />
          </label>

          <div>
            <span className="text-[10px] font-mono uppercase tracking-wider text-ink-muted">
              Which accounts count
            </span>
            {eligible.length === 0 ? (
              <p className="mt-1 text-xs text-ink-faint">
                You have no accounts in {cur}. Make one first, or pick another currency.
              </p>
            ) : (
              <div className="mt-1.5 flex flex-wrap gap-1.5" data-testid="goal-accounts">
                {eligible.map((a) => (
                  <button key={a.id} type="button" onClick={() => toggle(a.id)}
                          data-testid={`goal-account-${a.id}`}
                          className={`px-2.5 py-1.5 rounded text-[11px] border transition ${
                            picked.has(a.id)
                              ? 'bg-signal-self/10 border-signal-self/40 text-signal-self'
                              : 'bg-bat-raised border-bat-line text-ink-muted hover:text-ink'}`}>
                    {a.name}
                  </button>
                ))}
              </div>
            )}
            <p className="mt-1.5 text-[10px] text-ink-faint">
              Only accounts in {cur} can count toward a {cur} goal. The goal holds
              no money of its own — it watches these.
            </p>
          </div>

          {error && <div className="text-xs text-signal-late" data-testid="goal-error">{error}</div>}

          <div className="flex items-center gap-2 pt-1">
            {editing && (
              <IconButton onClick={remove} disabled={busy} tone="danger"
                          label={`Stop saving for ${goal.name}`} icon={Trash2}
                          data-testid="goal-delete" />
            )}
            <Button tone="ghost" type="button" className="ml-auto" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" disabled={busy} data-testid="goal-save">
              {busy ? 'Saving...' : editing ? 'Save' : 'Start it'}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}

export default function GoalsSection({ accounts, currency }) {
  const [goals, setGoals] = useState(null);
  const [dialog, setDialog] = useState(null);   // { goal } or { goal: null }

  const load = async () => {
    try {
      setGoals(await api.getFinanceGoals());
    } catch {
      setGoals([]);
    }
  };
  useEffect(() => { load(); }, []);

  return (
    <div data-testid="finance-goals">
      <div className="flex items-center gap-2 px-1 pt-1">
        <span className="text-[10px] font-mono uppercase tracking-[0.14em] text-ink-muted">
          Saving for
        </span>
        <Button tone="ghost" size="sm" className="ml-auto"
                onClick={() => setDialog({ goal: null })}
                data-testid="goal-add">
          <Plus size={11} /> Add
        </Button>
      </div>

      {goals !== null && goals.length === 0 && (
        <div className="px-1 py-4 flex items-start gap-2.5 text-xs text-ink-faint">
          <Target size={14} className="mt-0.5 shrink-0" />
          <p className="leading-relaxed">
            Nothing yet. Name something you are putting money aside for and this
            will tell you how far off it is — and whether a date you pick is one
            you have actually managed before.
          </p>
        </div>
      )}

      {(goals || []).map((g) => (
        <GoalCard key={g.id} goal={g} onEdit={(goal) => setDialog({ goal })} />
      ))}

      {dialog && (
        <GoalDialog goal={dialog.goal} accounts={accounts} currency={currency}
                    onSaved={load} onClose={() => setDialog(null)} />
      )}
    </div>
  );
}

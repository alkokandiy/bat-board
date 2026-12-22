import React, { useEffect, useMemo, useState } from 'react';
import { api } from '../utils/api';
import { Button, Field, fieldClass } from './ui';
import CategoryPicker from './CategoryPicker';
import { OPERATORS, evaluateAmount, formatMinor, groupAmount, hasArithmetic, parseToMinor, toDateString }
  from '../utils/money';

/**
 * Recording one movement of money.
 *
 * Three shapes behind one form, because that is what the ledger allows and
 * nothing else: income lands in an account, an expense leaves one, a transfer
 * does both and has no category. The fields rearrange rather than the rules
 * bending — the server refuses a wrong shape either way, and a form that lets
 * you build one only teaches you it is allowed.
 */

const KINDS = [
  { value: 'income', label: 'Income' },
  { value: 'expense', label: 'Expense' },
  { value: 'transfer', label: 'Transfer' },
];

/**
 * `existing` turns this into a correction rather than a new record.
 *
 * The same form on purpose. A separate edit screen is how the two drift
 * apart until one of them allows a shape the other refuses, and the person
 * correcting a row wants exactly the fields they had when they made it.
 */
export default function TransactionForm({ accounts = [], categories = [], defaultDate,
                                         existing = null, onSaved, onCancel }) {
  const editing = !!existing;
  const [kind, setKind] = useState(existing?.kind || 'expense');
  const [amount, setAmount] = useState(
    () => (existing ? groupAmount(formatMinor(existing.amount_minor, existing.currency)) : ''));
  // Pre-filled when opened from a calendar day: having just tapped the 14th
  // and then being asked which day you meant is a small insult.
  const [occurredOn, setOccurredOn] = useState(
    () => existing?.occurred_on || defaultDate || toDateString(new Date()));
  const [accountId, setAccountId] = useState(
    () => String(existing?.from_account_id || existing?.to_account_id || ''));
  const [toAccountId, setToAccountId] = useState(
    () => String(existing?.kind === 'transfer' ? existing.to_account_id || '' : ''));
  const [categoryId, setCategoryId] = useState(() => String(existing?.category_id || ''));
  const [note, setNote] = useState(existing?.note || '');
  const [tag, setTag] = useState(existing?.tag || '');
  const [fee, setFee] = useState(
    () => (existing?.fee_minor ? formatMinor(existing.fee_minor, existing.currency) : ''));
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);

  const live = useMemo(() => accounts.filter((a) => !a.archived), [accounts]);

  // The category list follows the kind, so an income category can never be
  // sitting selected when the form flips to an expense.
  const forKind = useMemo(
    () => categories.filter((c) => c.kind === kind),
    [categories, kind],
  );

  useEffect(() => { setCategoryId(''); }, [kind]);

  useEffect(() => {
    if (!accountId && live.length) setAccountId(String(live[0].id));
  }, [live, accountId]);

  // The currency is the account's, never a choice — otherwise a UZS row can be
  // labelled USD and every total that trusts the label is wrong.
  const currency = useMemo(() => {
    const id = kind === 'income' ? accountId : accountId;
    const found = live.find((a) => String(a.id) === String(id));
    return found?.currency || '';
  }, [live, accountId, kind]);

  const runningTotal = useMemo(
    () => evaluateAmount(amount, currency), [amount, currency]);

  const submit = async (event) => {
    event.preventDefault();
    setError(null);

    const amountMinor = parseToMinor(amount, currency);
    if (amountMinor === null && hasArithmetic(amount)) {
      // "3 000 +" is not nothing, it is unfinished, and telling someone to
      // put in an amount when they plainly have reads as the form not
      // looking at what they typed.
      setError('That sum is not finished.');
      return;
    }
    if (amountMinor === null || amountMinor <= 0) {
      setError('Put in an amount.');
      return;
    }

    const body = {
      kind,
      amount_minor: amountMinor,
      occurred_on: occurredOn,
      note: note.trim() || null,
      tag: tag.trim() || null,
    };
    if (kind === 'expense') {
      body.from_account_id = Number(accountId) || null;
      body.category_id = categoryId ? Number(categoryId) : null;
    } else if (kind === 'income') {
      body.to_account_id = Number(accountId) || null;
      body.category_id = categoryId ? Number(categoryId) : null;
    } else {
      body.from_account_id = Number(accountId) || null;
      body.to_account_id = Number(toAccountId) || null;
      const feeMinor = fee.trim() ? parseToMinor(fee, currency) : null;
      if (feeMinor) body.fee_minor = feeMinor;
    }

    if (editing) {
      // Every field is sent, nulls included, so clearing a category or the
      // far side of a record that is ceasing to be a transfer actually
      // clears it. The server tells "sent as null" from "not sent".
      body.category_id = body.category_id ?? null;
      body.from_account_id = body.from_account_id ?? null;
      body.to_account_id = body.to_account_id ?? null;
      body.fee_minor = body.fee_minor ?? null;
    }

    setSaving(true);
    try {
      if (editing) {
        await api.updateTransaction(existing.id, body);
        onSaved?.();
        return;
      }
      await api.createTransaction(body);
      setAmount('');
      setNote('');
      setTag('');
      setFee('');
      // The date deliberately STAYS, so adding three things to the same
      // day is three amounts rather than three date pickers.
      onSaved?.();
    } catch (err) {
      setError(err.message || 'That would not save.');
    } finally {
      setSaving(false);
    }
  };

  const swap = () => {
    setAccountId(toAccountId);
    setToAccountId(accountId);
  };

  return (
    <form onSubmit={submit} className="space-y-4" data-testid="transaction-form">
      <div className="grid grid-cols-3 gap-2">
        {KINDS.map((k) => (
          <button
            key={k.value}
            type="button"
            onClick={() => setKind(k.value)}
            aria-pressed={kind === k.value}
            data-testid={`kind-${k.value}`}
            className={`rounded-chip px-3 py-2 min-h-[44px] sm:min-h-0
              text-[11px] font-mono font-bold uppercase tracking-widest
              transition-all ring-1 ${kind === k.value
                ? 'bg-signal-self/15 text-signal-self ring-signal-self'
                : 'bg-bat-surface text-ink-muted ring-bat-line hover:text-ink'}`}
          >
            {k.label}
          </button>
        ))}
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <Field label="Date">
          <input type="date" value={occurredOn} aria-label="Date"
                 onChange={(e) => setOccurredOn(e.target.value)} className={fieldClass} />
        </Field>
        <Field label={currency ? `Amount (${currency})` : 'Amount'}>
          <input
            type="text" inputMode="decimal" value={amount} aria-label="Amount"
            onChange={(e) => setAmount(groupAmount(e.target.value))}
            placeholder="0" className={fieldClass}
          />
          {/* A phone's number pad has no plus sign, so the operators are
              buttons. Typing them works too, on a keyboard that has them. */}
          <div className="mt-1.5 flex items-center gap-1.5">
            {OPERATORS.map((op) => (
              <button
                key={op} type="button" aria-label={`Add ${op}`}
                data-testid={`amount-op-${op}`}
                onClick={() => setAmount((v) => groupAmount(`${v}${op}`))}
                /* These were the smallest controls in the app at 32x20,
                   on the one feature built for a phone: a number pad has
                   no plus sign, so these ARE how you add on a phone. */
                className="min-w-[44px] min-h-[40px] sm:min-h-0 sm:w-8 rounded-chip
                  bg-bat-raised py-0.5 font-mono text-sm sm:text-xs
                  text-ink-muted ring-1 ring-bat-line hover:text-ink
                  hover:ring-bat-line-strong transition-colors"
              >
                {op}
              </button>
            ))}
            {/* The running total, only once there is a sum to total. Shown
                BEFORE saving, because an amount you cannot check before you
                commit it is no better than the mental arithmetic it replaced. */}
            {hasArithmetic(amount) && (
              <span data-testid="amount-running-total"
                    className="ml-auto font-mono text-xs tabular-nums text-ink-muted">
                {runningTotal === null
                  ? '…'
                  : `= ${formatMinor(runningTotal, currency)}`}
              </span>
            )}
          </div>
        </Field>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <Field label={kind === 'income' ? 'Into' : kind === 'transfer' ? 'From' : 'Account'}>
          <select value={accountId} aria-label={kind === 'transfer' ? 'From' : 'Account'}
                  onChange={(e) => setAccountId(e.target.value)} className={fieldClass}>
            {live.map((a) => (
              <option key={a.id} value={a.id}>{a.name}</option>
            ))}
          </select>
        </Field>

        {kind === 'transfer' && (
          <Field label="To">
            <div className="flex gap-2">
              <select value={toAccountId} aria-label="To"
                      onChange={(e) => setToAccountId(e.target.value)} className={fieldClass}>
                <option value="">—</option>
                {live.map((a) => (
                  <option key={a.id} value={a.id}>{a.name}</option>
                ))}
              </select>
              <Button tone="ghost" size="sm" onClick={swap} aria-label="Swap from and to">⇅</Button>
            </div>
          </Field>
        )}
      </div>

      {/* Full width, not half a row: the grid is the point, and six columns
          squeezed into half a form is a dropdown with extra steps. */}
      {kind !== 'transfer' && (
        <CategoryPicker categories={forKind} value={categoryId} onChange={setCategoryId} />
      )}

      {kind === 'transfer' && (
        <Field label={`Fee${currency ? ` (${currency})` : ''}`}
               hint="Commission taken out on the way. The amount above is what leaves; this much less arrives.">
          {/* Grouped like the amount above it. A fee sits directly under the
              figure it is taken out of, and the pair is read together — one
              of them ungrouped is the comparison that goes wrong. */}
          <input type="text" inputMode="decimal" value={fee} aria-label="Fee"
                 onChange={(e) => setFee(groupAmount(e.target.value))}
                 placeholder="0" className={fieldClass} />
        </Field>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-[2fr,1fr] gap-3">
        <Field label="Note">
          <input type="text" value={note} aria-label="Note" maxLength={200}
                 onChange={(e) => setNote(e.target.value)}
                 placeholder="Taxi, Orbit, Abed…" className={fieldClass} />
        </Field>
        {/* Not a second category. A tag crosses the tree — "work" spans
            transport, food and tech — which is exactly what one level of
            categories cannot express. */}
        <Field label="Tag">
          <input type="text" value={tag} aria-label="Tag" maxLength={60}
                 onChange={(e) => setTag(e.target.value)}
                 placeholder="work, trip…" className={fieldClass} />
        </Field>
      </div>

      {error && (
        <div role="alert" className="rounded-chip bg-signal-late/10 ring-1 ring-signal-late/30 px-3 py-2
          text-[11px] text-signal-late">
          {error}
        </div>
      )}

      <div className="flex gap-2">
        <Button type="submit" tone="primary" size="md" disabled={saving}>
          {saving ? 'Saving' : editing ? 'Save the correction' : 'Save'}
        </Button>
        {onCancel && <Button tone="ghost" size="md" onClick={onCancel}>Cancel</Button>}
      </div>
    </form>
  );
}

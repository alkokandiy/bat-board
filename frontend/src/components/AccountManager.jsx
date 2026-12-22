import React, { useState } from 'react';
import { Plus, X } from 'lucide-react';
import { api } from '../utils/api';
import { Button, Field, fieldClass } from './ui';
import { formatMinor, groupAmount, parseToMinor } from '../utils/money';

// Grouped only once the text is already a clean number. `groupAmount` drops
// whatever is not a digit, which is right in the amount field — you watch it
// happen and retype. Here it would turn "about 50k" into a perfectly
// plausible 50 and leave nothing for the guard on save to refuse, setting an
// opening balance nobody typed and moving every total derived from it.
const CLEAN_NUMBER = /^[-\s\d.,\u202f\u00a0]*$/;
const group = (text) => (CLEAN_NUMBER.test(text) ? groupAmount(text) : text);

/**
 * Where your accounts are named, re-filed and put away.
 *
 * Until this existed an account could only be created by the API, so the
 * names the app shipped with — "Card", "Cash" — were permanent. Everybody's
 * money sits somewhere with an actual name, and a ledger that will not say
 * that name is one you keep translating in your head.
 *
 * A rename sweeps nothing: records point at the account by id, so every past
 * row reads the new name the moment it changes.
 */

const GROUPS = [
  ['cash', 'Cash'],
  ['bank', 'Bank account'],
  ['card', 'Card'],
  ['savings', 'Savings'],
  ['investment', 'Investment'],
  ['loan', 'Loan'],
  ['insurance', 'Insurance'],
  ['other', 'Other'],
];

const BLANK = {
  name: '', group: 'cash', currency: '', opening: '', settlement_day: '',
};

// A card can begin owing, which is a negative opening balance. Parsed apart
// from the digits, because the shared amount parser takes sums of money and
// a leading minus is a direction rather than part of the number.
function openingToMinor(text, currency) {
  const raw = String(text ?? '').trim();
  if (!raw) return 0;
  const negative = raw.startsWith('-');
  const minor = parseToMinor(negative ? raw.slice(1) : raw, currency);
  if (minor === null) return null;
  return negative ? -minor : minor;
}

export default function AccountManager({ accounts, currency, onChanged, onClose }) {
  const [openId, setOpenId] = useState(null);
  const [adding, setAdding] = useState(false);
  const [draft, setDraft] = useState(BLANK);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [said, setSaid] = useState(null);

  const open = openId ? accounts.find((a) => String(a.id) === String(openId)) : null;

  const start = (account) => {
    setError(null);
    setSaid(null);
    if (account) {
      setOpenId(account.id);
      setAdding(false);
      setDraft({
        name: account.name,
        group: account.group,
        currency: account.currency,
        opening: account.opening_balance_minor
          ? formatMinor(account.opening_balance_minor, account.currency)
          : '',
        settlement_day: account.settlement_day ?? '',
      });
    } else {
      setOpenId(null);
      setAdding(true);
      setDraft({ ...BLANK, currency: currency || '' });
    }
  };

  const back = () => { setOpenId(null); setAdding(false); setError(null); };

  const run = async (fn) => {
    setBusy(true);
    setError(null);
    try {
      const outcome = await fn();
      if (outcome?.outcome === 'archived') {
        setSaid(`"${outcome.name}" is on ${outcome.transactions} record`
          + `${outcome.transactions === 1 ? '' : 's'}, so it was put away rather than `
          + 'deleted — those records keep their amounts and still read its name.');
      } else if (outcome?.outcome === 'deleted') {
        setSaid(`"${outcome.name}" was deleted. Nothing was recorded on it.`);
      }
      await onChanged?.();
      back();
    } catch (err) {
      setError(err.message || 'That did not save.');
    } finally {
      setBusy(false);
    }
  };

  const save = () => run(async () => {
    const opening = openingToMinor(draft.opening, draft.currency || currency);
    if (opening === null) {
      // Refused, never coerced to zero: silently booking nothing would set
      // an opening balance the person never typed and move every total.
      throw new Error('That opening balance is not a number.');
    }
    const body = {
      name: draft.name,
      group: draft.group,
      currency: draft.currency,
      opening_balance_minor: opening,
    };
    if (draft.group === 'card' && draft.settlement_day !== '') {
      body.settlement_day = Number(draft.settlement_day);
    } else if (open) {
      // Not the same as omitting it: omitting leaves the day alone, and a
      // card you have just cleared the day on would keep its old statement.
      body.clear_settlement_day = true;
    }
    return adding
      ? api.createFinanceAccount(body)
      : api.updateFinanceAccount(open.id, body);
  });

  const editing = adding || open;

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center p-0 sm:p-4 bg-black/70 backdrop-blur-md"
         onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Accounts"
        data-testid="account-manager"
        className="w-full max-w-xl max-h-[88dvh] overflow-y-auto pb-safe rounded-t-2xl sm:rounded-card
          bg-gradient-to-b from-bat-surface to-bat-bg ring-1 ring-bat-line-strong
          shadow-lift animate-rise-in"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-3 px-5 py-3.5 border-b border-white/[0.04]">
          <h2 className="text-[11px] font-mono uppercase tracking-[0.14em] text-ink-muted">
            {adding ? 'New account' : open ? open.name : 'Accounts'}
          </h2>
          <button type="button" onClick={onClose} aria-label="Close accounts"
                  className="text-ink-faint hover:text-ink transition-colors">
            <X size={14} />
          </button>
        </div>

        <div className="p-4 space-y-4">
          {error && (
            <div role="alert" className="rounded-chip bg-signal-late/10 ring-1 ring-signal-late/30
              px-3 py-2 text-[11px] text-signal-late">{error}</div>
          )}

          {said && !editing && (
            <div data-testid="account-outcome"
                 className="rounded-chip bg-bat-raised ring-1 ring-bat-line px-3 py-2
                   text-[11px] text-ink-muted">{said}</div>
          )}

          {!editing && (
            <>
              <div className="space-y-1">
                {accounts.map((a) => (
                  <button key={a.id} type="button" onClick={() => start(a)}
                          data-testid={`account-edit-${a.id}`}
                          className="flex w-full items-center gap-3 rounded-chip px-3 py-2.5
                            min-h-[44px] text-left ring-1 ring-transparent
                            hover:bg-white/[0.04] hover:ring-bat-line transition-colors">
                    <span className="truncate text-sm text-ink">{a.name}</span>
                    <span className="ml-auto shrink-0 text-[10px] font-mono uppercase
                      tracking-widest text-ink-faint">
                      {GROUPS.find(([g]) => g === a.group)?.[1] || a.group}
                    </span>
                  </button>
                ))}
              </div>
              <Button tone="ghost" onClick={() => start(null)} data-testid="account-new">
                <Plus size={12} /> New account
              </Button>
            </>
          )}

          {editing && (
            <div className="space-y-3">
              <Field label="Name">
                <input className={fieldClass} value={draft.name} autoFocus
                       data-testid="account-name"
                       onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
              </Field>

              <Field label="Kind">
                <select className={fieldClass} value={draft.group}
                        data-testid="account-group"
                        onChange={(e) => setDraft({ ...draft, group: e.target.value })}>
                  {GROUPS.map(([id, label]) => (
                    <option key={id} value={id}>{label}</option>
                  ))}
                </select>
              </Field>

              {draft.group === 'card' && (
                <Field label="Settles on"
                       hint="The day of the month the statement cuts. Leave it blank if you settle by hand.">
                  <input className={fieldClass} type="number" min="1" max="28"
                         data-testid="account-settlement"
                         value={draft.settlement_day}
                         onChange={(e) => setDraft({ ...draft, settlement_day: e.target.value })} />
                </Field>
              )}

              <Field label="Currency"
                     hint={open && open.transaction_count > 0
                       ? 'Fixed: every amount on this account was recorded in it.'
                       : 'Three letters, like UZS or USD.'}>
                <input className={fieldClass} value={draft.currency} maxLength={3}
                       data-testid="account-currency"
                       disabled={!!(open && open.transaction_count > 0)}
                       onChange={(e) => setDraft({ ...draft, currency: e.target.value })} />
              </Field>

              <Field label="Started with"
                     hint={`What was in it before any of these records. ${
                       draft.group === 'card' || draft.group === 'loan'
                         ? 'Put a minus in front if it began owing.'
                         : 'Leave it blank for nothing.'}`}>
                <input className={fieldClass} inputMode="decimal"
                       data-testid="account-opening"
                       placeholder="0"
                       value={draft.opening}
                       onChange={(e) => setDraft({ ...draft, opening: group(e.target.value) })} />
              </Field>

              <div className="flex flex-wrap gap-2 pt-1">
                <Button tone="self" onClick={save} disabled={busy} data-testid="account-save">
                  {adding ? 'Create' : 'Save'}
                </Button>
                <Button tone="ghost" onClick={back} disabled={busy}>Back</Button>
                {open && (
                  <Button tone="danger" disabled={busy} data-testid="account-remove"
                          className="ml-auto"
                          onClick={() => run(() => api.deleteFinanceAccount(open.id))}>
                    {open.transaction_count > 0 ? 'Put away' : 'Delete'}
                  </Button>
                )}
              </div>

              {open && open.transaction_count > 0 && (
                // Said before the button is pressed, not after. "Delete" that
                // silently means archive is how people lose track of what
                // their own data did.
                <p className="text-[10px] leading-snug text-ink-faint">
                  {open.transaction_count} record{open.transaction_count === 1 ? '' : 's'} sit
                  {open.transaction_count === 1 ? 's' : ''} on this account, so it can be put
                  away but not deleted — the money has to stay in the totals it is already in.
                  Balance {open.currency} {formatMinor(open.balance_minor, open.currency)}.
                </p>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Camera, ChevronLeft, ChevronRight, FileUp, Paperclip, Pencil, Plus,
         Tags, Trash2, X } from 'lucide-react';
import { api } from '../utils/api';
import { Button, EmptyState, IconButton, Panel } from './ui';
import TransactionForm from './TransactionForm';
import LedgerImport from './LedgerImport';
import CategoryDonut, { sliceUp } from './CategoryDonut';
import CategoryManager from './CategoryManager';
import AccountManager from './AccountManager';
import ReceiptsDialog from './ReceiptsDialog';
import GoalsSection from './GoalsSection';
import { formatCompact, formatMinor, monthWindow, toDateString } from '../utils/money';

/**
 * The ledger screen: one month, four ways of looking at it.
 *
 * Daily is the record, Calendar is the shape of the month, Monthly is the year
 * at a glance, Stats is where the money went, Summary is where it sits. The
 * breakdown is the server's, not a second one computed here: a report that can
 * disagree with the header is worse than no report. The three figures at top —
 * in, out, and the difference — never move, because they are the question the
 * screen exists to answer.
 *
 * Transfers appear in Daily so the record is complete, and are excluded from
 * every total, because moving your own money between your own pockets is
 * neither earning nor spending.
 */

const VIEWS = [
  { id: 'daily', label: 'Daily' },
  { id: 'calendar', label: 'Calendar' },
  { id: 'monthly', label: 'Monthly' },
  { id: 'stats', label: 'Stats' },
  { id: 'summary', label: 'Summary' },
];

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const SHORT_DAY = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

const GROUP_LABELS = {
  cash: 'Cash', bank: 'Accounts', card: 'Card', savings: 'Savings',
  investment: 'Investments', loan: 'Loans', insurance: 'Insurance', other: 'Other',
};
// What a positive balance means you owe rather than hold.
const LIABILITY_GROUPS = ['card', 'loan'];
// What you could spend today without moving anything first. Savings and
// investments are yours, but counting them as spendable is how a month's
// budget quietly eats next year's deposit.
const ON_HAND_GROUPS = ['cash', 'bank'];

const monthLabel = (y, m) =>
  new Date(y, m, 1).toLocaleDateString('en-GB', { month: 'short', year: 'numeric' });

// Monday-first index, derived from the date itself rather than from a row's
// position, which is only right when a month happens to start on a Monday.
const weekdayIndex = (dateStr) => {
  const d = new Date(`${dateStr}T00:00:00`);
  return (d.getDay() + 6) % 7;
};

export default function FinancePanel({ onRefreshAccount }) {
  const today = new Date();
  const [year, setYear] = useState(today.getFullYear());
  const [monthIndex, setMonthIndex] = useState(today.getMonth());
  const [view, setView] = useState('daily');
  const [adding, setAdding] = useState(false);
  const [importing, setImporting] = useState(false);
  const [managing, setManaging] = useState(false);
  const [managingAccounts, setManagingAccounts] = useState(false);
  const [pickedDay, setPickedDay] = useState(null);
  const [receiptsFor, setReceiptsFor] = useState(null);
  const [editing, setEditing] = useState(null);

  const [settings, setSettings] = useState(null);
  const [accounts, setAccounts] = useState([]);
  const [categories, setCategories] = useState([]);
  const [ledger, setLedger] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);

  const startDay = settings?.period_start_day || 1;
  const window = useMemo(
    () => monthWindow(year, monthIndex, startDay),
    [year, monthIndex, startDay],
  );
  const currency = settings?.main_currency || accounts[0]?.currency || '';

  const load = useCallback(async () => {
    setError(null);
    try {
      const [s, a, c, l] = await Promise.all([
        api.getFinanceSettings(),
        api.getFinanceAccounts(),
        api.getFinanceCategories(),
        api.getLedger(window.start, window.end),
      ]);
      setSettings(s);
      setAccounts(a);
      setCategories(c);
      setLedger(l);
      return true;
    } catch (err) {
      setError(err.message || 'The ledger would not load.');
      // Reported, not thrown: the screen shows its own banner. The flag is
      // for callers that said something happened and need to know whether
      // what is now on screen reflects it.
      return false;
    } finally {
      setLoading(false);
    }
  }, [window.start, window.end]);

  useEffect(() => { load(); }, [load]);

  const step = (delta) => {
    const next = new Date(year, monthIndex + delta, 1);
    setYear(next.getFullYear());
    setMonthIndex(next.getMonth());
  };

  const totals = ledger?.totals || { income_minor: 0, expense_minor: 0, net_minor: 0 };
  const transactions = ledger?.transactions || [];

  const handleSaved = async () => {
    setAdding(false);
    await load();
    onRefreshAccount?.();
  };

  const handleDelete = async (id) => {
    await api.deleteTransaction(id);
    await load();
  };

  if (loading) {
    return <Panel title="MONEY"><div className="py-10 text-center font-mono text-xs text-ink-faint">
      OPENING THE LEDGER...
    </div></Panel>;
  }

  if (!accounts.length && !adding) {
    return (
      <Panel title="MONEY" bodyClassName="p-4">
        <EmptyState action={(
          <div className="flex flex-wrap items-center justify-center gap-2">
            <Button tone="primary" onClick={() => setAdding(true)}>Set up an account</Button>
            <Button tone="ghost" onClick={() => setImporting(true)}>
              <FileUp size={14} /> Import from Money Manager
            </Button>
          </div>
        )}>
          Nothing to track yet — add where your money sits, or bring a ledger with you
        </EmptyState>
        {importing && (
          <LedgerImport onImported={load} onClose={() => setImporting(false)} />
        )}
        {error && <p className="mt-3 text-[11px] text-signal-late">{error}</p>}
      </Panel>
    );
  }

  return (
    <div className="space-y-4">
      <Panel
        title="MONEY"
        action={(
          <div className="flex items-center gap-2">
            <Button tone="ghost" size="sm" onClick={() => setManaging(true)}>
              <Tags size={14} /> Categories
            </Button>
            <Button tone="ghost" size="sm" onClick={() => setImporting(true)}>
              <FileUp size={14} /> Import
            </Button>
            <Button tone="primary" size="sm" onClick={() => setAdding((v) => !v)}>
              <Plus size={14} /> {adding ? 'Close' : 'Add'}
            </Button>
          </div>
        )}
        bodyClassName="p-0"
      >
        {/* Month navigation */}
        <div className="flex items-center justify-center gap-4 px-4 py-3 border-b border-white/[0.04]">
          <IconButton label="Previous month" icon={ChevronLeft} size={16} onClick={() => step(-1)} />
          <span data-testid="finance-month"
                className="font-mono text-sm uppercase tracking-widest text-ink">
            {monthLabel(year, monthIndex)}
          </span>
          <IconButton label="Next month" icon={ChevronRight} size={16} onClick={() => step(1)} />
        </div>

        {/* The three figures. They never move. */}
        <div data-testid="finance-totals"
             className="grid grid-cols-3 divide-x divide-white/[0.04] border-b border-white/[0.04]">
          <Figure label="Income" value={totals.income_minor} currency={currency} tone="in" />
          <Figure label="Exp." value={totals.expense_minor} currency={currency} tone="out" />
          <Figure label="Total" value={totals.net_minor} currency={currency} tone="net" />
        </div>

        {/* Five tabs, all five reachable. It scrolled before, with nothing
            to say so: "Summary" simply ended at the edge of the screen. */}
        <div className="grid grid-cols-5 sm:flex sm:gap-1 px-1 sm:px-2 pt-2 sm:overflow-x-auto">
          {VIEWS.map((v) => (
            <button
              key={v.id}
              type="button"
              onClick={() => setView(v.id)}
              aria-pressed={view === v.id}
              data-testid={`finance-view-${v.id}`}
              className={`px-1 sm:px-3 py-2.5 text-[10px] sm:text-[11px] font-mono uppercase
                tracking-tight sm:tracking-widest whitespace-nowrap
                border-b-2 transition-colors ${view === v.id
                  ? 'border-signal-late text-ink'
                  : 'border-transparent text-ink-faint hover:text-ink-muted'}`}
            >
              {v.label}
            </button>
          ))}
        </div>

        <div className="p-3">
          {adding && (
            <div className="mb-4 rounded-tile bg-bat-surface ring-1 ring-bat-line p-3">
              <TransactionForm
                accounts={accounts}
                categories={categories}
                onSaved={handleSaved}
                onCancel={() => setAdding(false)}
              />
            </div>
          )}

          {error && <p className="mb-3 text-[11px] text-signal-late">{error}</p>}

          {view === 'daily' && (
            <DailyView rows={transactions} currency={currency} onDelete={handleDelete}
                       onEdit={setEditing} onReceipts={setReceiptsFor} />
          )}
          {view === 'calendar' && (
            <CalendarView rows={transactions} year={year} monthIndex={monthIndex}
                          window={window} currency={currency}
                          onPickDay={setPickedDay} />
          )}
          {view === 'monthly' && (
            <MonthlyView rows={transactions} window={window} currency={currency} />
          )}
          {view === 'stats' && (
            <StatsView window={window} currency={currency} />
          )}
          {view === 'summary' && (
            <SummaryView accounts={accounts} currency={currency}
                         onManage={() => setManagingAccounts(true)} />
          )}
        </div>
      </Panel>

      {importing && (
        <LedgerImport
          onImported={() => { load(); onRefreshAccount?.(); }}
          onClose={() => setImporting(false)}
        />
      )}

      {editing && (
        <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center p-0 sm:p-4
             bg-black/70 backdrop-blur-md" onClick={() => setEditing(null)}>
          <div role="dialog" aria-modal="true" aria-label="Correct this record"
               data-testid="finance-edit-dialog"
               className="w-full max-w-lg max-h-[88dvh] overflow-y-auto pb-safe
                 rounded-t-2xl sm:rounded-card
                 bg-gradient-to-b from-bat-surface to-bat-bg ring-1 ring-bat-line-strong
                 shadow-lift animate-rise-in"
               onClick={(e) => e.stopPropagation()}>
            {/* The padding sits on an inner wrapper: `pb-safe` on the sheet
                sets padding-bottom, so a `p-4` out here was being eaten. */}
            <div className="p-4">
              <TransactionForm
                accounts={accounts}
                categories={categories}
                existing={editing}
                onSaved={() => { setEditing(null); handleSaved(); }}
                onCancel={() => setEditing(null)}
              />
            </div>
          </div>
        </div>
      )}

      {receiptsFor && (
        <ReceiptsDialog
          transaction={receiptsFor}
          currency={currency}
          onChanged={load}
          onClose={() => setReceiptsFor(null)}
        />
      )}

      {managing && (
        <CategoryManager
          categories={categories}
          onChanged={load}
          onClose={() => setManaging(false)}
        />
      )}

      {managingAccounts && (
        <AccountManager
          accounts={accounts}
          currency={currency}
          /* Awaited, and a failed reload is raised: without this the manager
             announces "deleted" over a list that still shows the account,
             which reads as the delete not having worked. */
          onChanged={async () => {
            onRefreshAccount?.();
            if (!(await load())) {
              throw new Error('That worked, but the list would not reload. Reopen the screen.');
            }
          }}
          onClose={() => setManagingAccounts(false)}
        />
      )}

      {pickedDay && (
        <DayDialog
          date={pickedDay}
          rows={transactions.filter((t) => t.occurred_on === pickedDay)}
          currency={currency}
          accounts={accounts}
          categories={categories}
          onSaved={async () => { await load(); onRefreshAccount?.(); }}
          onDelete={handleDelete}
          onEdit={setEditing}
          onReceipts={setReceiptsFor}
          onClose={() => setPickedDay(null)}
        />
      )}
    </div>
  );
}


/**
 * One day, opened from the calendar.
 *
 * Both halves of what a calendar square is for: what happened on that day,
 * and adding something to it. Adding from here pre-fills the date, because
 * having just tapped the 14th and then being asked which day you meant is
 * the kind of small insult that stops people using a thing.
 */
function DayDialog({ date, rows, currency, accounts, categories,
                    onSaved, onDelete, onEdit, onReceipts, onClose }) {
  const [adding, setAdding] = useState(false);

  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') onClose?.(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const income = rows.filter((r) => r.kind === 'income')
    .reduce((t, r) => t + r.amount_minor * (r.rate_to_main || 1), 0);
  const expense = rows.filter((r) => r.kind === 'expense')
    .reduce((t, r) => t + r.amount_minor * (r.rate_to_main || 1), 0);

  const d = new Date(`${date}T00:00:00`);
  const heading = d.toLocaleDateString('en-GB', {
    weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });

  return (
    <div
      className="fixed inset-0 z-50 flex items-end sm:items-center justify-center p-0 sm:p-4 bg-black/70 backdrop-blur-md"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={`Records for ${date}`}
        data-testid="finance-day-dialog"
        className="w-full max-w-lg max-h-[88dvh] overflow-y-auto pb-safe
          rounded-t-2xl sm:rounded-card
          bg-gradient-to-b from-bat-surface to-bat-bg ring-1 ring-bat-line-strong
          shadow-lift animate-rise-in"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-3 px-5 py-3.5
          border-b border-white/[0.04] sticky top-0 bg-bat-surface/95 backdrop-blur z-10">
          <h2 className="text-[11px] font-mono uppercase tracking-[0.14em] text-ink-muted truncate">
            {heading}
          </h2>
          <button type="button" onClick={onClose} aria-label="Close day"
                  className="text-ink-faint hover:text-ink transition-colors shrink-0">
            <X size={14} />
          </button>
        </div>

        <div className="p-4 space-y-4">
          <div className="grid grid-cols-3 divide-x divide-white/[0.04]
            rounded-tile bg-bat-surface ring-1 ring-bat-line">
            <Figure label="Income" value={Math.round(income)} currency={currency} tone="in" />
            <Figure label="Exp." value={Math.round(expense)} currency={currency} tone="out" />
            <Figure label="Total" value={Math.round(income - expense)}
                    currency={currency} tone="net" />
          </div>

          {adding ? (
            <div className="rounded-tile bg-bat-surface ring-1 ring-bat-line p-3">
              <TransactionForm
                accounts={accounts}
                categories={categories}
                defaultDate={date}
                onSaved={async () => { setAdding(false); await onSaved?.(); }}
                onCancel={() => setAdding(false)}
              />
            </div>
          ) : (
            <Button tone="primary" size="md" onClick={() => setAdding(true)}>
              <Plus size={14} /> Add to this day
            </Button>
          )}

          {rows.length === 0 ? (
            <EmptyState compact>Nothing recorded on this day</EmptyState>
          ) : (
            <div data-testid="finance-day-rows">
              {rows.map((row) => (
                <Row key={row.id} row={row} currency={currency} onDelete={onDelete}
                 onEdit={onEdit} onReceipts={onReceipts} />
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

/**
 * True on a phone-width screen. Not a Tailwind `sm:` pair, because the two
 * spellings of an amount are TEXT: rendering both and hiding one with CSS
 * leaves the hidden one in the accessibility tree, and a screen reader
 * reads the month's spending out twice, in two different ways.
 */
function useNarrow() {
  const query = '(max-width: 639px)';
  const supported = typeof window !== 'undefined' && typeof window.matchMedia === 'function';
  const [narrow, setNarrow] = useState(() => (supported ? window.matchMedia(query).matches : false));
  useEffect(() => {
    if (!supported) return undefined;
    const mq = window.matchMedia(query);
    const onChange = (e) => setNarrow(e.matches);
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, [supported]);
  return narrow;
}

function Figure({ label, value, currency, tone }) {
  // The net is NEVER coloured by its sign. Blue means money in and red means
  // money out, so a red total would be saying "this is spending", which it is
  // not — it is the answer. The minus sign already says which way it went,
  // and a month that ends behind does not need the interface to tut at it.
  const colour = tone === 'in' ? 'text-sky-400'
    : tone === 'out' ? 'text-signal-late'
    : 'text-ink';
  const narrow = useNarrow();
  const full = formatMinor(value, currency);
  return (
    <div className="px-1.5 sm:px-3 py-3 text-center min-w-0"
         data-testid={`finance-figure-${label.toLowerCase().replace(/ /g, '-')}`}>
      <div className="text-[9px] sm:text-[10px] font-mono uppercase tracking-[0.1em] sm:tracking-[0.14em] text-ink-faint">{label}</div>
      {/* These are the headline. Spelled out in full, a month in som
          runs to eleven characters, and three of those across 375px forced
          them down to 11px — smaller than the row amounts underneath, so
          the summary read as a footnote to its own ledger. Shortened on a
          phone, they can be the size they deserve; the full figure stays on
          the element, and the exact arithmetic is in the rows below. */}
      <div className={`mt-1 font-mono tabular-nums whitespace-nowrap
        ${narrow ? 'text-base' : 'text-sm'} ${colour}`}
           title={full}>
        {narrow ? formatCompact(value, currency) : full}
      </div>
    </div>
  );
}

/** The record, grouped by the day it happened on. */
function DailyView({ rows, currency, onDelete, onEdit, onReceipts }) {
  const days = useMemo(() => {
    const byDay = new Map();
    for (const row of rows) {
      if (!byDay.has(row.occurred_on)) byDay.set(row.occurred_on, []);
      byDay.get(row.occurred_on).push(row);
    }
    return [...byDay.entries()].sort((a, b) => (a[0] < b[0] ? 1 : -1));
  }, [rows]);

  if (!days.length) return <EmptyState compact>Nothing recorded this month</EmptyState>;

  return (
    <div className="space-y-4" data-testid="finance-daily">
      {days.map(([date, items]) => {
        const income = items.filter((i) => i.kind === 'income')
          .reduce((t, i) => t + i.amount_minor * (i.rate_to_main || 1), 0);
        const expense = items.filter((i) => i.kind === 'expense')
          .reduce((t, i) => t + i.amount_minor * (i.rate_to_main || 1), 0);
        const d = new Date(`${date}T00:00:00`);

        return (
          <div key={date} data-testid={`finance-day-${date}`}>
            <div className="flex items-center gap-2 px-1 py-2 border-b border-white/[0.06]">
              <span className="font-mono text-lg tabular-nums text-ink">{d.getDate()}</span>
              <span className="rounded-chip bg-bat-raised px-1.5 py-0.5 text-[9px] font-mono
                uppercase tracking-widest text-ink-muted">
                {SHORT_DAY[d.getDay()]}
              </span>
              <span className="ml-auto flex items-center gap-2 min-w-0">
                {income > 0 && (
                  <span className="font-mono text-[11px] tabular-nums text-sky-400 whitespace-nowrap">
                    {formatMinor(Math.round(income), currency)}
                  </span>
                )}
                {expense > 0 && (
                  <span className="font-mono text-[11px] tabular-nums text-signal-late whitespace-nowrap">
                    {formatMinor(Math.round(expense), currency)}
                  </span>
                )}
              </span>
            </div>

            {items.map((row) => <Row key={row.id} row={row} currency={currency} onDelete={onDelete}
                 onEdit={onEdit} onReceipts={onReceipts} />)}
          </div>
        );
      })}
    </div>
  );
}

function Row({ row, currency, onDelete, onEdit, onReceipts }) {
  const transfer = row.kind === 'transfer';
  const count = row.attachment_count || 0;
  const amountColour = transfer ? 'text-ink-muted'
    : row.kind === 'income' ? 'text-sky-400' : 'text-signal-late';

  const category = transfer ? 'Transfer'
    : `${row.category_icon || ''} ${row.parent_category_name || row.category_name || 'Other'}`.trim();
  const account = transfer ? '' : (row.from_account_name || row.to_account_name || '');
  // On a phone the category gives up its own column and joins the account
  // on the second line. Held side by side it took a quarter of the width
  // and squeezed the note — the one part of the row only you wrote — down
  // to "Gro…", which is not a record of anything.
  const subtitle = [category, account].filter(Boolean).join(' · ');

  // Three 44pt targets plus the amount do not fit across 375px. The height
  // is the full 44; the width is what a row this dense can give.
  const action = 'shrink-0 flex items-center justify-center min-h-[44px] min-w-[36px]';

  return (
    <div className="group flex items-center gap-2 sm:gap-3 px-1 py-1 sm:py-2.5 border-b border-white/[0.03]"
         data-testid={`finance-row-${row.id}`} data-kind={row.kind}>
      <div className="hidden sm:block w-24 shrink-0 min-w-0">
        <div className="truncate text-[11px] text-ink-muted">{category}</div>
        {!transfer && row.parent_category_name && (
          <div className="truncate text-[10px] text-ink-faint">{row.category_name}</div>
        )}
      </div>

      <div className="min-w-0 flex-1">
        <div className="truncate text-sm text-ink">
          {transfer
            ? `${row.from_account_name} → ${row.to_account_name}`
            : (row.note || row.category_name || '—')}
        </div>
        <div className="truncate text-[11px] text-ink-faint">
          <span className="sm:hidden">{subtitle}</span>
          <span className="hidden sm:inline">{account}</span>
        </div>
      </div>

      <div className={`shrink-0 font-mono text-sm tabular-nums ${amountColour}`}>
        {formatMinor(row.amount_minor, row.currency || currency)}
      </div>

      {/* A correction, not a retype. Deleting the row and typing it again
          takes the receipt photo with it and loses the import key, so the
          next import of the same file puts the old version back. */}
      <button
        type="button"
        onClick={() => onEdit?.(row)}
        aria-label={`Correct ${row.note || 'this record'}`}
        data-testid={`finance-edit-${row.id}`}
        className={`${action} can-hover:opacity-0 can-hover:group-hover:opacity-100
          focus:opacity-100 text-ink-faint hover:text-ink transition-opacity`}
      >
        <Pencil size={15} />
      </button>

      <button
        type="button"
        onClick={() => onReceipts?.(row)}
        aria-label={count
          ? `${count} receipt${count === 1 ? '' : 's'} for ${row.note || 'this record'}`
          : `Add a receipt to ${row.note || 'this record'}`}
        data-testid={`finance-receipts-${row.id}`}
        data-count={count || undefined}
        className={`${action} gap-0.5 transition-opacity
          ${count ? 'text-ink-muted hover:text-ink'
                  : 'can-hover:opacity-0 can-hover:group-hover:opacity-100 focus:opacity-100 text-ink-faint hover:text-ink'}`}
      >
        {count ? <Paperclip size={15} /> : <Camera size={15} />}
        {count > 1 && <span className="font-mono text-[9px]">{count}</span>}
      </button>

      <button
        type="button"
        onClick={() => onDelete(row.id)}
        aria-label={`Delete ${row.note || 'this record'}`}
        className={`${action} can-hover:opacity-0 can-hover:group-hover:opacity-100
          focus:opacity-100 text-ink-faint hover:text-signal-late transition-opacity`}
      >
        <Trash2 size={15} />
      </button>
    </div>
  );
}

/** The shape of the month: what came in, what went out, on which days. */
function CalendarView({ rows, window, currency, onPickDay }) {
  const byDay = useMemo(() => {
    const map = new Map();
    for (const row of rows) {
      if (row.kind === 'transfer') continue;   // not earning, not spending
      const entry = map.get(row.occurred_on) || { income: 0, expense: 0 };
      const amount = row.amount_minor * (row.rate_to_main || 1);
      if (row.kind === 'income') entry.income += amount; else entry.expense += amount;
      map.set(row.occurred_on, entry);
    }
    return map;
  }, [rows]);

  // Built from the window, so a month that starts on payday still draws right.
  const days = useMemo(() => {
    const out = [];
    const cursor = new Date(`${window.start}T00:00:00`);
    const last = new Date(`${window.end}T00:00:00`);
    while (cursor <= last) {
      out.push(toDateString(cursor));
      cursor.setDate(cursor.getDate() + 1);
    }
    return out;
  }, [window.start, window.end]);

  const blanks = days.length ? weekdayIndex(days[0]) : 0;
  // The local day, not UTC — toISOString() would mark the wrong square for
  // anyone east of UTC late in the evening.
  const today = toDateString(new Date());

  return (
    <div data-testid="finance-calendar">
      <div className="grid grid-cols-7 gap-px mb-px">
        {WEEKDAYS.map((w) => (
          <div key={w} className="text-center text-[9px] font-mono uppercase tracking-widest text-ink-faint py-1">
            {w}
          </div>
        ))}
      </div>
      <div className="grid grid-cols-7 gap-px">
        {Array.from({ length: blanks }, (_, i) => <div key={`b-${i}`} aria-hidden="true" />)}
        {days.map((date) => {
          const entry = byDay.get(date);
          const net = entry ? entry.income - entry.expense : 0;
          const isToday = date === today;
          return (
            <div
              key={date}
              data-testid={`finance-cal-${date}`}
              data-today={isToday || undefined}
              role="button"
              tabIndex={0}
              aria-label={`${date}, open this day`}
              onClick={() => onPickDay?.(date)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onPickDay?.(date); }
              }}
              className={`min-h-[58px] rounded-[4px] p-1 text-right cursor-pointer
                transition-colors hover:bg-bat-raised
                ${isToday
                  ? 'bg-bat-raised ring-1 ring-signal-self'
                  : 'bg-bat-surface/40'}`}
            >
              <div className={`text-[10px] font-mono tabular-nums
                ${isToday ? 'text-signal-self font-bold' : 'text-ink-muted'}`}>
                {Number(date.slice(8, 10))}
              </div>
              {entry?.income > 0 && (
                <div className="text-[9px] font-mono tabular-nums text-sky-400 truncate">
                  {formatMinor(Math.round(entry.income), currency)}
                </div>
              )}
              {entry?.expense > 0 && (
                <div className="text-[9px] font-mono tabular-nums text-signal-late truncate">
                  {formatMinor(Math.round(entry.expense), currency)}
                </div>
              )}
              {entry && entry.income > 0 && entry.expense > 0 && (
                <div className="text-[9px] font-mono tabular-nums text-ink truncate">
                  {formatMinor(Math.round(net), currency)}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

/** The month broken into its weeks, which is where a bad week shows up. */
function MonthlyView({ rows, window, currency }) {
  const weeks = useMemo(() => {
    const out = [];
    const cursor = new Date(`${window.start}T00:00:00`);
    const last = new Date(`${window.end}T00:00:00`);

    while (cursor <= last) {
      const start = new Date(cursor);
      const end = new Date(cursor);
      end.setDate(end.getDate() + 6);
      if (end > last) end.setTime(last.getTime());

      const s = toDateString(start);
      const e = toDateString(end);
      let income = 0; let expense = 0;
      for (const row of rows) {
        if (row.occurred_on < s || row.occurred_on > e) continue;
        const amount = row.amount_minor * (row.rate_to_main || 1);
        if (row.kind === 'income') income += amount;
        else if (row.kind === 'expense') expense += amount;
      }
      out.push({ s, e, income: Math.round(income), expense: Math.round(expense) });
      cursor.setDate(cursor.getDate() + 7);
    }
    return out;
  }, [rows, window.start, window.end]);

  const fmt = (d) => `${d.slice(8, 10)}/${d.slice(5, 7)}`;

  return (
    <div className="divide-y divide-white/[0.04]" data-testid="finance-monthly">
      {weeks.map((w) => {
        const net = w.income - w.expense;
        return (
          <div key={w.s} data-testid={`finance-week-${w.s}`}
               className={`flex items-center gap-3 px-2 py-3 ${net < 0 ? 'bg-signal-late/[0.07]' : ''}`}>
            <span className="font-mono text-[11px] tabular-nums text-ink-muted">
              {fmt(w.s)} ~ {fmt(w.e)}
            </span>
            <span className="ml-auto font-mono text-[11px] tabular-nums text-sky-400">
              {formatMinor(w.income, currency)}
            </span>
            <span className="w-28 text-right font-mono text-[11px] tabular-nums text-signal-late">
              {formatMinor(w.expense, currency)}
            </span>
            <span className={`w-28 text-right font-mono text-[11px] tabular-nums
              ${net < 0 ? 'text-signal-late' : 'text-ink'}`}>
              {formatMinor(net, currency)}
            </span>
          </div>
        );
      })}
    </div>
  );
}

/** Where the money sits, and what it is doing. */
function SummaryView({ accounts, currency, onManage }) {
  const groups = useMemo(() => {
    const map = new Map();
    for (const a of accounts) {
      if (!map.has(a.group)) map.set(a.group, []);
      map.get(a.group).push(a);
    }
    return [...map.entries()];
  }, [accounts]);

  // A card balance is money owed, not money held — so it counts against the
  // total rather than toward it. A net worth that adds up your debts is a lie.
  const assets = accounts
    .filter((a) => !LIABILITY_GROUPS.includes(a.group))
    .reduce((t, a) => t + a.balance_minor, 0);
  const liabilities = accounts
    .filter((a) => LIABILITY_GROUPS.includes(a.group))
    .reduce((t, a) => t + Math.max(0, -a.balance_minor), 0);
  // The figure most people actually came for. Net worth answers "how am I
  // doing"; this answers "what can I spend", and the two are not the same
  // number the moment a card or a deposit is involved.
  const onHand = accounts
    .filter((a) => ON_HAND_GROUPS.includes(a.group))
    .reduce((t, a) => t + a.balance_minor, 0);

  return (
    <div className="space-y-5" data-testid="finance-summary">
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2" data-testid="finance-networth">
        <Figure label="On hand" value={onHand} currency={currency} tone="net" />
        <Figure label="Assets" value={assets} currency={currency} tone="in" />
        <Figure label="Liabilities" value={liabilities} currency={currency} tone="out" />
        <Figure label="Net" value={assets - liabilities} currency={currency} tone="net" />
      </div>

      {/* Named. The three figures above are balances; the list below is the
          accounts they came from, and until it said so the screen offered
          two unlabelled stacks of numbers and left you to tell them apart. */}
      <div className="flex items-center gap-2 px-1 pt-1">
        <span className="text-[10px] font-mono uppercase tracking-[0.14em] text-ink-muted">
          Accounts
        </span>
        <Button tone="ghost" size="sm" className="ml-auto" onClick={onManage}
                data-testid="finance-manage-accounts">
          <Pencil size={11} /> Manage
        </Button>
      </div>

      {groups.map(([group, list]) => (
        <div key={group}>
          <div className="px-1 pb-1 text-[10px] font-mono uppercase tracking-[0.14em] text-ink-faint">
            {GROUP_LABELS[group] || group}
          </div>
          {list.map((a) => (
            <div key={a.id} data-testid={`finance-account-${a.id}`}
                 className="px-1 py-2 border-b border-white/[0.03]">
              <div className="flex items-center gap-3">
                <span className="truncate text-sm text-ink">{a.name}</span>
                <span className="ml-auto font-mono text-sm tabular-nums text-ink">
                  {a.currency} {formatMinor(a.balance_minor, a.currency)}
                </span>
              </div>
              {a.statement && (
                /* Two figures, never one. The bill you owe now and what has
                   piled up since it was cut are different obligations with
                   different dates, and adding them makes a card look overdue
                   the day after you clear it. */
                <div data-testid={`finance-statement-${a.id}`}
                     className="mt-1 flex flex-wrap gap-x-3 text-[10px] text-ink-faint">
                  <span>
                    Payable{' '}
                    <span className="font-mono tabular-nums text-ink-muted">
                      {formatMinor(a.statement.payable_minor, a.currency)}
                    </span>
                  </span>
                  <span>
                    Since {a.statement.statement_on}{' '}
                    <span className="font-mono tabular-nums text-ink-muted">
                      {formatMinor(a.statement.since_minor, a.currency)}
                    </span>
                  </span>
                </div>
              )}
            </div>
          ))}
        </div>
      ))}

      <div className="pt-2 border-t border-white/[0.04]">
        <GoalsSection accounts={accounts} currency={currency} />
      </div>
    </div>
  );
}

/**
 * Where the money went.
 *
 * The breakdown comes from the server, not from the rows on screen. Computing
 * it here as well would be a second implementation of the same arithmetic, and
 * the day the two disagree — a currency rate, a subcategory rolled one way in
 * one place — is the day the person stops believing either of them.
 *
 * A parent line is the answer to "how much on food"; opening it answers "on
 * what". Spending with no category is a named line, never folded into the
 * total anonymously, because an unlabelled fifth of a month is the single most
 * useful thing this screen can tell you.
 */
function StatsView({ window, currency }) {
  const [kind, setKind] = useState('expense');
  const [report, setReport] = useState(null);
  const [open, setOpen] = useState({});
  const [error, setError] = useState(null);

  useEffect(() => {
    let live = true;
    setError(null);
    api.getFinanceReport(window.start, window.end, 12)
      // The previous report stays on screen while the new one loads: blanking
      // it makes a month step look like a crash.
      .then((r) => { if (live) setReport(r); })
      .catch((err) => { if (live) setError(err.message || 'The report would not load.'); });
    return () => { live = false; };
  }, [window.start, window.end]);

  if (error) return <p className="py-6 text-center text-[11px] text-signal-late">{error}</p>;
  if (!report) {
    return <div className="py-10 text-center font-mono text-xs text-ink-faint">ADDING IT UP...</div>;
  }

  const side = report[kind];
  const months = report.months || [];
  // One fold, one colour map: the ring and the list cannot disagree about
  // which category is which colour because they are the same calculation.
  const colourOf = new Map(sliceUp(side.categories).map((x) => [x.key, x.colour]));
  // One scale for both bars, so a tall month is tall because it was.
  const peak = Math.max(1, ...months.map((m) => Math.max(m.income_minor, m.expense_minor)));

  return (
    <div className="space-y-5" data-testid="finance-stats">
      <div className="flex gap-1">
        {[['expense', 'Out'], ['income', 'In']].map(([id, label]) => (
          <button
            key={id}
            type="button"
            onClick={() => { setKind(id); setOpen({}); }}
            aria-pressed={kind === id}
            data-testid={`finance-stats-${id}`}
            className={`rounded-chip px-3 py-1.5 text-[10px] font-mono uppercase tracking-widest
              transition-colors ${kind === id
                ? 'bg-bat-raised text-ink ring-1 ring-bat-line-strong'
                : 'text-ink-faint hover:text-ink-muted'}`}
          >
            {label}
          </button>
        ))}
        <span className="ml-auto self-center font-mono text-sm tabular-nums text-ink"
              data-testid="finance-stats-total">
          {formatMinor(side.total_minor, currency)}
        </span>
      </div>

      {side.categories.length === 0 ? (
        <p className="py-6 text-center text-xs text-ink-faint">
          Nothing {kind === 'expense' ? 'spent' : 'earned'} in this month.
        </p>
      ) : (
        <div data-testid="finance-by-category">
          <CategoryDonut
            categories={side.categories}
            total={side.total_minor}
            currency={currency}
            label={kind === 'expense' ? 'Spent' : 'Earned'}
          />
          <div className="px-1 pt-4 pb-1 text-[10px] font-mono uppercase tracking-[0.14em] text-ink-faint">
            {kind === 'expense' ? 'Where it went' : 'Where it came from'}
          </div>
          {side.categories.map((c) => {
            const key = c.category_id ?? 'none';
            const colour = colourOf.get(key) || null;
            const expandable = c.children.length > 0;
            const isOpen = !!open[key];
            return (
              <div key={key} data-testid={`finance-cat-${key}`} data-open={isOpen || undefined}>
                <button
                  type="button"
                  disabled={!expandable}
                  aria-expanded={expandable ? isOpen : undefined}
                  onClick={() => expandable && setOpen((o) => ({ ...o, [key]: !o[key] }))}
                  className="w-full text-left px-1 py-2 border-b border-white/[0.03]
                    disabled:cursor-default enabled:hover:bg-white/[0.02] transition-colors"
                >
                  <div className="flex items-center gap-3">
                    {/* The swatch ties the row to its wedge. Without it the
                        ring is a decoration you have to decode. */}
                    <span aria-hidden className="h-2.5 w-2.5 shrink-0 rounded-sm"
                          style={{ backgroundColor: colour || 'transparent',
                                   outline: colour ? 'none' : '1px solid #3a3a46' }} />
                    <span className="w-11 shrink-0 rounded-chip bg-bat-raised px-1.5 py-0.5
                      text-center text-[10px] font-mono tabular-nums text-ink-muted">
                      {c.share}%
                    </span>
                    <span className="truncate text-sm text-ink">
                      {c.icon} {c.name}
                      {expandable && (
                        <ChevronRight size={12} aria-hidden
                          className={`inline-block ml-1 text-ink-faint transition-transform
                            ${isOpen ? 'rotate-90' : ''}`} />
                      )}
                    </span>
                    <span className="ml-auto font-mono text-sm tabular-nums text-ink">
                      {formatMinor(c.amount_minor, currency)}
                    </span>
                  </div>
                  {/* Was a half-pixel line at 4% opacity, which is to say
                      invisible. Same bar, in the row's own colour, at a
                      height the eye can actually compare. */}
                  <div className="mt-2 ml-[4.75rem] h-1.5 rounded-full bg-white/[0.05]">
                    <div className="h-full rounded-full"
                         style={{ width: `${Math.min(100, c.share)}%`,
                                  backgroundColor: colour || '#3a3a46' }} />
                  </div>
                </button>

                {isOpen && (
                  <div data-testid={`finance-cat-${key}-children`} className="bg-white/[0.015]">
                    {c.children.map((kid) => (
                      <div key={kid.category_id ?? `${key}-direct`}
                           className="flex items-center gap-3 pl-14 pr-1 py-1.5
                             border-b border-white/[0.03]">
                        <span className="truncate text-xs text-ink-muted">{kid.name}</span>
                        <span className="ml-auto font-mono text-xs tabular-nums text-ink-muted">
                          {formatMinor(kid.amount_minor, currency)}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* Twelve months, in and out side by side — kept, and kept LAST. It
          answers a question worth asking once a quarter, and it was sitting
          above the one this screen is opened for: where did this month go. */}
      <details data-testid="finance-trend" className="pt-2 border-t border-white/[0.04]">
        <summary className="cursor-pointer list-none px-1 py-1 text-[10px] font-mono
          uppercase tracking-[0.14em] text-ink-faint hover:text-ink-muted">
          Last {months.length} months
        </summary>
        <div className="pt-2">
        <div className="flex items-end gap-1.5 h-24">
          {months.map((m) => (
            <div key={`${m.year}-${m.month}`} data-testid={`finance-trend-${m.year}-${m.month}`}
                 className="flex-1 flex flex-col justify-end items-center gap-1 group"
                 title={`${monthLabel(m.year, m.month - 1)} — in ${formatMinor(m.income_minor, currency)}, out ${formatMinor(m.expense_minor, currency)}`}>
              <div className="flex items-end justify-center gap-0.5 w-full h-20">
                <div className="w-1/2 max-w-[10px] rounded-t-sm bg-sky-400/70"
                     style={{ height: `${(m.income_minor / peak) * 100}%` }} />
                <div className="w-1/2 max-w-[10px] rounded-t-sm bg-signal-late/70"
                     style={{ height: `${(m.expense_minor / peak) * 100}%` }} />
              </div>
              <span className="text-[8px] font-mono text-ink-faint">
                {monthLabel(m.year, m.month - 1).slice(0, 3)}
              </span>
            </div>
          ))}
        </div>
        </div>
      </details>

    </div>
  );
}

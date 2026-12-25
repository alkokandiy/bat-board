import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import FinancePanel from '../components/FinancePanel';
import TransactionForm from '../components/TransactionForm';
import { api } from '../utils/api';

vi.mock('../utils/api', () => ({
  api: {
    getFinanceSettings: vi.fn(),
    getFinanceAccounts: vi.fn(),
    getFinanceCategories: vi.fn(),
    getLedger: vi.fn(),
    createTransaction: vi.fn(),
    updateTransaction: vi.fn(),
    deleteTransaction: vi.fn(),
    getFinanceReport: vi.fn(),
    getAttachments: vi.fn(),
    attachmentsAvailable: vi.fn(),
    uploadAttachment: vi.fn(),
    deleteAttachment: vi.fn(),
    fetchAttachmentBlob: vi.fn(),
    createFinanceAccount: vi.fn(),
    updateFinanceAccount: vi.fn(),
    deleteFinanceAccount: vi.fn(),
  },
}));

const CASH = { id: 1, name: 'Cash', group: 'cash', currency: 'UZS', balance_minor: 3000000, archived: false };
const CARD = { id: 2, name: 'Card', group: 'card', currency: 'UZS', balance_minor: -200000, archived: false };
const CATEGORIES = [
  { id: 10, name: 'Food', kind: 'expense', icon: '🍜', parent_id: null },
  { id: 11, name: 'Lunch', kind: 'expense', icon: null, parent_id: 10 },
  { id: 20, name: 'Salary', kind: 'income', icon: null, parent_id: null },
];

const txn = (over = {}) => ({
  id: 1, kind: 'expense', occurred_on: '2026-11-18', amount_minor: 600000,
  currency: 'UZS', rate_to_main: 1, fee_minor: null,
  from_account_id: 1, to_account_id: null, category_id: 10,
  note: 'Orbit', description: null, created_at: '2026-11-18T10:00:00Z',
  from_account_name: 'Cash', to_account_name: null,
  category_name: 'Food', category_icon: '🍜', parent_category_name: null,
  ...over,
});

const ledger = (transactions, totals) => ({
  start: '2026-11-01', end: '2026-11-30', main_currency: 'UZS',
  totals: totals || { income_minor: 0, expense_minor: 0, net_minor: 0 },
  transactions,
});

const share = (over = {}) => ({
  category_id: 10, name: 'Food', icon: '🍜', amount_minor: 75000,
  count: 3, share: 75.0, children: [], ...over,
});

const report = (over = {}) => ({
  start: '2026-11-01', end: '2026-11-30', main_currency: 'UZS',
  expense: {
    kind: 'expense', total_minor: 100000, main_currency: 'UZS',
    categories: [
      share(),
      share({ category_id: 30, name: 'Tech', icon: '💻', amount_minor: 25000,
              count: 1, share: 25.0 }),
    ],
  },
  income: {
    kind: 'income', total_minor: 500000, main_currency: 'UZS',
    categories: [share({ category_id: 20, name: 'Salary', icon: null,
                         amount_minor: 500000, count: 1, share: 100.0 })],
  },
  months: [
    // A month whose spending beats every month's income: the peak the bars
    // are scaled against has to be the tallest figure of EITHER side.
    { year: 2026, month: 10, start: '2026-10-01', end: '2026-10-31',
      income_minor: 400000, expense_minor: 800000, net_minor: -400000 },
    { year: 2026, month: 11, start: '2026-11-01', end: '2026-11-30',
      income_minor: 500000, expense_minor: 100000, net_minor: 400000 },
  ],
  ...over,
});

// The panel opens on the CURRENT month and these fixtures are November 2026,
// so without pinning the clock every assertion here starts failing the moment
// the month turns. It did, on 1 December.
beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.setSystemTime(new Date(2026, 10, 20, 12, 0, 0));
  vi.clearAllMocks();
  api.getFinanceSettings.mockResolvedValue({
    finance_enabled: true, main_currency: 'UZS', period_start_day: 1,
  });
  api.getFinanceAccounts.mockResolvedValue([CASH, CARD]);
  api.getFinanceCategories.mockResolvedValue(CATEGORIES);
  api.getLedger.mockResolvedValue(ledger([txn()], {
    income_minor: 987654321, expense_minor: 1111111111, net_minor: -123456790,
  }));
  api.getFinanceReport.mockResolvedValue(report());
  api.getAttachments.mockResolvedValue([]);
  api.attachmentsAvailable.mockResolvedValue({ available: true });
});

// testing-library normalises the thin thousands separator to a plain space, so
// queries here use plain spaces. The exact separator is pinned in money.test.js.
afterEach(() => { vi.useRealTimers(); });

describe('the three figures at the top', () => {
  it('shows income, expense and the net for the window', async () => {
    render(<FinancePanel />);
    const totals = await screen.findByTestId('finance-totals');
    expect(within(totals).getByText('9 876 543,21')).toBeTruthy();
    expect(within(totals).getByText('11 111 111,11')).toBeTruthy();
    expect(within(totals).getByText('-1 234 567,90')).toBeTruthy();
  });

  it('renders a negative net as negative, never as a bare number', async () => {
    render(<FinancePanel />);
    const totals = await screen.findByTestId('finance-totals');
    expect(within(totals).getByText(/^-/)).toBeTruthy();
  });
});

describe('the daily record', () => {
  it('groups rows under the day they happened on', async () => {
    render(<FinancePanel />);
    expect(await screen.findByTestId('finance-day-2026-11-18')).toBeTruthy();
  });

  it('shows a transfer as an account-to-account move, not as spending', async () => {
    api.getLedger.mockResolvedValue(ledger([
      txn({ id: 5, kind: 'transfer', amount_minor: 44400000, category_id: null,
            category_name: null, category_icon: null, note: null,
            from_account_id: 1, to_account_id: 2,
            from_account_name: 'Cash', to_account_name: 'Card' }),
    ]));
    render(<FinancePanel />);
    const row = await screen.findByTestId('finance-row-5');
    expect(row.getAttribute('data-kind')).toBe('transfer');
    expect(row.textContent).toContain('Cash → Card');
  });

  it('shows a subcategory under its parent', async () => {
    api.getLedger.mockResolvedValue(ledger([
      txn({ id: 7, category_id: 11, category_name: 'Lunch',
            parent_category_name: 'Food', category_icon: '🍜', note: 'Somsa' }),
    ]));
    render(<FinancePanel />);
    const row = await screen.findByTestId('finance-row-7');
    expect(row.textContent).toContain('Food');
    expect(row.textContent).toContain('Lunch');
  });

  it('says so plainly when the month is empty', async () => {
    api.getLedger.mockResolvedValue(ledger([]));
    render(<FinancePanel />);
    expect(await screen.findByText(/Nothing recorded this month/i)).toBeTruthy();
  });
});

describe('moving between months', () => {
  it('refetches the ledger for the new window', async () => {
    render(<FinancePanel />);
    await waitFor(() => expect(api.getLedger).toHaveBeenCalledTimes(1));
    const first = api.getLedger.mock.calls[0][0];

    fireEvent.click(screen.getByRole('button', { name: 'Previous month' }));
    await waitFor(() => expect(api.getLedger).toHaveBeenCalledTimes(2));
    expect(api.getLedger.mock.calls[1][0]).not.toBe(first);
  });
});

describe('the calendar', () => {
  it('leaves transfers out of a day cell', async () => {
    api.getLedger.mockResolvedValue(ledger([
      txn({ id: 9, kind: 'transfer', amount_minor: 44400000, category_id: null,
            from_account_id: 1, to_account_id: 2 }),
    ]));
    render(<FinancePanel />);
    await screen.findByTestId('finance-view-calendar');
    fireEvent.click(screen.getByTestId('finance-view-calendar'));
    const cell = await screen.findByTestId('finance-cal-2026-11-18');
    // Only the day number — a shuffle between your own pockets is not a figure.
    expect(cell.textContent.trim()).toBe('18');
  });

  it('puts the first day under its real weekday', async () => {
    render(<FinancePanel />);
    await screen.findByTestId('finance-view-calendar');
    fireEvent.click(screen.getByTestId('finance-view-calendar'));
    const first = await screen.findByTestId('finance-cal-2026-11-01');
    const column = Array.from(first.parentElement.children).indexOf(first);
    // 1 November 2026 is a Sunday: the seventh Monday-first column.
    expect(column).toBe(6);
  });
});

describe('the day you are standing in, and opening one', () => {
  const openCalendar = async () => {
    await screen.findByTestId('finance-view-calendar');
    fireEvent.click(screen.getByTestId('finance-view-calendar'));
  };

  it('marks today, and marks only today', async () => {
    render(<FinancePanel />);
    await openCalendar();
    // The clock is pinned to 20 November 2026 for this file.
    const today = await screen.findByTestId('finance-cal-2026-11-20');
    expect(today.getAttribute('data-today')).toBe('true');
    expect(screen.getByTestId('finance-cal-2026-11-19').getAttribute('data-today')).toBeNull();
    expect(document.querySelectorAll('[data-today="true"]').length).toBe(1);
  });

  it('opens a day and shows what happened on it', async () => {
    render(<FinancePanel />);
    await openCalendar();
    fireEvent.click(await screen.findByTestId('finance-cal-2026-11-18'));

    const dialog = await screen.findByTestId('finance-day-dialog');
    expect(dialog.getAttribute('aria-modal')).toBe('true');
    expect(dialog.textContent).toContain('Orbit');
  });

  it('opens from the keyboard too, since a cell is not a real button', async () => {
    render(<FinancePanel />);
    await openCalendar();
    fireEvent.keyDown(await screen.findByTestId('finance-cal-2026-11-18'), { key: 'Enter' });
    expect(await screen.findByTestId('finance-day-dialog')).toBeTruthy();
  });

  it('says so plainly when a day holds nothing', async () => {
    render(<FinancePanel />);
    await openCalendar();
    fireEvent.click(await screen.findByTestId('finance-cal-2026-11-05'));
    expect(await screen.findByText(/Nothing recorded on this day/i)).toBeTruthy();
  });

  it('adds to the day you opened, without asking which day again', async () => {
    api.createTransaction.mockResolvedValue({});
    render(<FinancePanel />);
    await openCalendar();
    fireEvent.click(await screen.findByTestId('finance-cal-2026-11-05'));
    fireEvent.click(await screen.findByRole('button', { name: /add to this day/i }));

    // The date is already the one that was tapped.
    expect(screen.getByLabelText('Date').value).toBe('2026-11-05');

    fireEvent.change(screen.getByLabelText('Amount'), { target: { value: '6000' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(api.createTransaction).toHaveBeenCalled());
    expect(api.createTransaction.mock.calls[0][0].occurred_on).toBe('2026-11-05');
  });

  it('closes on Escape', async () => {
    render(<FinancePanel />);
    await openCalendar();
    fireEvent.click(await screen.findByTestId('finance-cal-2026-11-18'));
    await screen.findByTestId('finance-day-dialog');
    fireEvent.keyDown(window, { key: 'Escape' });
    await waitFor(() => expect(screen.queryByTestId('finance-day-dialog')).toBeNull());
  });
});

describe('the total is an answer, not a telling-off', () => {
  it('never paints the net red, however far behind the month is', async () => {
    render(<FinancePanel />);
    const totals = await screen.findByTestId('finance-totals');
    const net = within(totals).getByText('-1 234 567,90');
    // Blue means money in and red means money out. A red TOTAL would be
    // saying "this is spending", which it is not.
    expect(net.className).not.toMatch(/signal-late/);
    expect(net.className).toMatch(/text-ink/);
  });

  it('still paints the expense column red', async () => {
    render(<FinancePanel />);
    const totals = await screen.findByTestId('finance-totals');
    expect(within(totals).getByText('11 111 111,11').className).toMatch(/signal-late/);
  });
});

describe('the summary', () => {
  it('counts a card debt against net worth rather than toward it', async () => {
    render(<FinancePanel />);
    await screen.findByTestId('finance-view-summary');
    fireEvent.click(screen.getByTestId('finance-view-summary'));
    const networth = await screen.findByTestId('finance-networth');
    // Cash 30 000,00 asset; card owes 2 000,00 → net 28 000,00. Asked per
    // figure, not by text: two of them legitimately hold the same number
    // when the only asset is cash, and a bare text match then fails for a
    // reason that has nothing to do with the arithmetic.
    const at = (name) => within(within(networth).getByTestId(`finance-figure-${name}`));
    expect(at('assets').getByText('30 000')).toBeTruthy();
    expect(at('liabilities').getByText('2 000')).toBeTruthy();
    expect(at('net').getByText('28 000')).toBeTruthy();
    // Spendable cash is not net worth: the card debt is not deducted from it,
    // and a deposit would not be added to it.
    expect(at('on-hand').getByText('30 000')).toBeTruthy();
  });

  it('says that the list under the figures is the accounts', async () => {
    // Two unlabelled stacks of numbers, and you are left to work out which
    // is which. Naming one of them is the whole fix.
    render(<FinancePanel />);
    fireEvent.click(await screen.findByTestId('finance-view-summary'));
    const summary = await screen.findByTestId('finance-summary');
    expect(within(summary).getByText('Accounts')).toBeTruthy();
  });
});

describe('when there is nothing set up yet', () => {
  it('offers to set up an account instead of showing an empty ledger', async () => {
    api.getFinanceAccounts.mockResolvedValue([]);
    api.getLedger.mockResolvedValue(ledger([]));
    render(<FinancePanel />);
    expect(await screen.findByText(/add where your money sits/i)).toBeTruthy();
  });
});

describe('the transaction form', () => {
  const renderForm = (props = {}) => {
    const onSaved = vi.fn();
    render(<TransactionForm accounts={[CASH, CARD]} categories={CATEGORIES}
                            onSaved={onSaved} {...props} />);
    return { onSaved };
  };

  it('sends an expense out of an account, never into one', async () => {
    api.createTransaction.mockResolvedValue({});
    const { onSaved } = renderForm();

    fireEvent.change(screen.getByLabelText('Amount'), { target: { value: '6000' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));

    await waitFor(() => expect(api.createTransaction).toHaveBeenCalled());
    const body = api.createTransaction.mock.calls[0][0];
    expect(body.kind).toBe('expense');
    expect(body.from_account_id).toBe(1);
    expect(body.to_account_id).toBeUndefined();
    expect(onSaved).toHaveBeenCalled();
  });

  it('sends income into an account, never out of one', async () => {
    api.createTransaction.mockResolvedValue({});
    renderForm();

    fireEvent.click(screen.getByTestId('kind-income'));
    fireEvent.change(screen.getByLabelText('Amount'), { target: { value: '17350' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));

    await waitFor(() => expect(api.createTransaction).toHaveBeenCalled());
    const body = api.createTransaction.mock.calls[0][0];
    expect(body.kind).toBe('income');
    expect(body.to_account_id).toBe(1);
    expect(body.from_account_id).toBeUndefined();
  });

  it('offers no category at all on a transfer', async () => {
    renderForm();
    expect(screen.getByTestId('category-picker')).toBeTruthy();
    fireEvent.click(screen.getByTestId('kind-transfer'));
    expect(screen.queryByTestId('category-picker')).toBeNull();
  });

  it('converts what was typed into minor units', async () => {
    api.createTransaction.mockResolvedValue({});
    renderForm();
    fireEvent.change(screen.getByLabelText('Amount'), { target: { value: '45' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));

    await waitFor(() => expect(api.createTransaction).toHaveBeenCalled());
    expect(api.createTransaction.mock.calls[0][0].amount_minor).toBe(4500);
  });

  it('groups the digits as they are typed, and still sends the right figure', async () => {
    // 470 000 and 47 000 are the same shape at a glance when the digits run
    // together, and that is the mistake this is here to stop.
    api.createTransaction.mockResolvedValue({});
    renderForm();
    const field = screen.getByLabelText('Amount');
    fireEvent.change(field, { target: { value: '470000' } });
    expect(field.value).toBe('470\u202f000');

    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(api.createTransaction).toHaveBeenCalled());
    expect(api.createTransaction.mock.calls[0][0].amount_minor).toBe(47000000);
  });

  it('adds up a sum typed into the amount field', async () => {
    // Two things at one till is one purchase, not two records, and the
    // arithmetic that used to happen in somebody's head is where the
    // factor-of-ten mistakes came from.
    api.createTransaction.mockResolvedValue({});
    renderForm();
    const field = screen.getByLabelText('Amount');
    fireEvent.change(field, { target: { value: '3000+5000' } });
    expect(field.value).toBe('3\u202f000 + 5\u202f000');
    expect(screen.getByTestId('amount-running-total').textContent).toContain('8\u202f000,00');

    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(api.createTransaction).toHaveBeenCalled());
    expect(api.createTransaction.mock.calls[0][0].amount_minor).toBe(800000);
  });

  it('offers the operators as buttons, because a number pad has none', async () => {
    renderForm();
    const field = screen.getByLabelText('Amount');
    fireEvent.change(field, { target: { value: '3000' } });
    fireEvent.click(screen.getByTestId('amount-op-+'));
    expect(field.value).toBe('3\u202f000 + ');
  });

  it('says a sum is unfinished rather than that there is no amount', async () => {
    renderForm();
    fireEvent.change(screen.getByLabelText('Amount'), { target: { value: '3000+' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByText(/not finished/i)).toBeTruthy();
    expect(api.createTransaction).not.toHaveBeenCalled();
  });

  it('groups the fee as it is typed, like the amount above it', async () => {
    renderForm();
    fireEvent.click(screen.getByTestId('kind-transfer'));
    fireEvent.change(screen.getByLabelText('Amount'), { target: { value: '110000' } });
    // A fee sits directly under the figure it comes out of and the pair is
    // read together, so one of them ungrouped is the comparison that fails.
    fireEvent.change(screen.getByLabelText('Fee'), { target: { value: '3300' } });
    expect(screen.getByLabelText('Amount').value).toBe('110\u202f000');
    expect(screen.getByLabelText('Fee').value).toBe('3\u202f300');
  });

  it('sends the grouped fee as the minor units it stands for', async () => {
    api.createTransaction.mockResolvedValue({});
    renderForm();
    fireEvent.click(screen.getByTestId('kind-transfer'));
    fireEvent.change(screen.getByLabelText('Amount'), { target: { value: '110000' } });
    fireEvent.change(screen.getByLabelText('Fee'), { target: { value: '3300' } });
    fireEvent.change(screen.getByLabelText('To'), { target: { value: String(CARD.id) } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));

    // The separator is display only: what is typed and what is sent must not
    // drift, or grouping would quietly change the figure it was added to read.
    await waitFor(() => expect(api.createTransaction).toHaveBeenCalled());
    expect(api.createTransaction.mock.calls[0][0].fee_minor).toBe(330000);
  });

  it('shows no running total until there is a sum to total', async () => {
    renderForm();
    fireEvent.change(screen.getByLabelText('Amount'), { target: { value: '47000' } });
    expect(screen.queryByTestId('amount-running-total')).toBeNull();
  });

  it('refuses to send an empty amount rather than booking zero', async () => {
    renderForm();
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByRole('alert')).toBeTruthy();
    expect(api.createTransaction).not.toHaveBeenCalled();
  });

  it('shows the server refusal rather than failing silently', async () => {
    api.createTransaction.mockRejectedValue(new Error('A transfer has to go somewhere else'));
    renderForm();
    fireEvent.change(screen.getByLabelText('Amount'), { target: { value: '100' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));

    expect(await screen.findByText('A transfer has to go somewhere else')).toBeTruthy();
  });

  it('drops a chosen category when the kind changes, so a wrong pairing cannot be sent', async () => {
    api.createTransaction.mockResolvedValue({});
    renderForm();

    fireEvent.click(screen.getByTestId('category-tile-10'));
    fireEvent.click(screen.getByTestId('kind-income'));
    fireEvent.change(screen.getByLabelText('Amount'), { target: { value: '100' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));

    await waitFor(() => expect(api.createTransaction).toHaveBeenCalled());
    expect(api.createTransaction.mock.calls[0][0].category_id).toBeNull();
  });
});

describe('where the money went', () => {
  const openStats = async () => {
    render(<FinancePanel />);
    fireEvent.click(await screen.findByTestId('finance-view-stats'));
    return screen.findByTestId('finance-stats');
  };

  it('shows the breakdown the server computed, not one of its own', async () => {
    await openStats();
    // Nothing here is derived from the rows on screen: a second implementation
    // of the same arithmetic is a report that can disagree with the header.
    await waitFor(() => expect(api.getFinanceReport).toHaveBeenCalled());
    const [start, end] = api.getFinanceReport.mock.calls[0];
    expect(start).toBe('2026-11-01');
    expect(end).toBe('2026-11-30');

    const breakdown = await screen.findByTestId('finance-by-category');
    expect(within(breakdown).getByText('75%')).toBeTruthy();
    expect(within(breakdown).getByText('25%')).toBeTruthy();
    expect(within(breakdown).getByText('750')).toBeTruthy();
  });

  it('ranks the categories as the server ranked them', async () => {
    await openStats();
    const breakdown = await screen.findByTestId('finance-by-category');
    const order = Array.from(breakdown.querySelectorAll('[data-testid^="finance-cat-"]'))
      .map((el) => el.getAttribute('data-testid'));
    expect(order).toEqual(['finance-cat-10', 'finance-cat-30']);
  });

  it('opens a category to show its subcategories, and only then', async () => {
    api.getFinanceReport.mockResolvedValue(report({
      expense: {
        kind: 'expense', total_minor: 100000, main_currency: 'UZS',
        categories: [share({
          children: [
            { category_id: 11, name: 'Lunch', icon: null, amount_minor: 50000,
              count: 2, share: 50.0 },
            { category_id: 12, name: 'Dinner', icon: null, amount_minor: 25000,
              count: 1, share: 25.0 },
          ],
        })],
      },
    }));
    await openStats();
    expect(screen.queryByText('Lunch')).toBeNull();

    // Scoped to the row: the ring's wedge carries a <title> saying "Food"
    // too, which is the point of it, and an unscoped query now sees both.
    const row = await screen.findByTestId('finance-cat-10');
    fireEvent.click(within(row).getByText(/Food/));
    const kids = await screen.findByTestId('finance-cat-10-children');
    expect(within(kids).getByText('Lunch')).toBeTruthy();
    expect(within(kids).getByText('Dinner')).toBeTruthy();
    expect(within(kids).getByText('500')).toBeTruthy();
  });

  it('leads with the ring and keeps the twelve months folded away below it', async () => {
    // The trend answers a question worth asking once a quarter, and it was
    // sitting above the one this screen is opened for.
    await openStats();
    const stats = await screen.findByTestId('finance-stats');
    const donut = await screen.findByTestId('finance-donut');
    const trend = within(stats).getByTestId('finance-trend');
    expect(trend.tagName).toBe('DETAILS');
    expect(trend.open).toBe(false);
    expect(donut.compareDocumentPosition(trend)
      & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('does not offer to open a category that has no subcategories', async () => {
    await openStats();
    const tech = await screen.findByTestId('finance-cat-30');
    expect(tech.querySelector('button').disabled).toBe(true);
  });

  it('switches to income without going back to the server', async () => {
    await openStats();
    await waitFor(() => expect(api.getFinanceReport).toHaveBeenCalledTimes(1));

    fireEvent.click(screen.getByTestId('finance-stats-income'));
    expect(await screen.findByText('Salary')).toBeTruthy();
    expect(screen.queryByText(/Food/)).toBeNull();
    // Both sides came in one call; a round trip here would be a spinner for nothing.
    expect(api.getFinanceReport).toHaveBeenCalledTimes(1);
  });

  it('names unlabelled spending rather than hiding it in a total', async () => {
    api.getFinanceReport.mockResolvedValue(report({
      expense: {
        kind: 'expense', total_minor: 100000, main_currency: 'UZS',
        categories: [share({ category_id: null, name: 'Uncategorised', icon: null,
                             amount_minor: 40000, share: 40.0 })],
      },
    }));
    await openStats();
    expect(await screen.findByText('Uncategorised')).toBeTruthy();
    expect(screen.getByTestId('finance-cat-none')).toBeTruthy();
  });

  it('draws one bar per month on a single shared scale', async () => {
    await openStats();
    const trend = await screen.findByTestId('finance-trend');
    expect(within(trend).getByTestId('finance-trend-2026-10')).toBeTruthy();
    expect(within(trend).getByTestId('finance-trend-2026-11')).toBeTruthy();
    // The tallest figure anywhere in the strip is the 100% bar: scaling each
    // month to itself would make every month look the same height.
    const bars = trend.querySelectorAll('[style*="height"]');
    const heights = Array.from(bars).map((b) => b.style.height);
    expect(heights).toContain('100%');            // October's 800 000 out
    expect(heights).toContain('62.5%');           // November's 500 000 in
    expect(heights).toContain('12.5%');           // November's 100 000 out
  });

  it('says so plainly when there is nothing to break down', async () => {
    api.getFinanceReport.mockResolvedValue(report({
      expense: { kind: 'expense', total_minor: 0, main_currency: 'UZS', categories: [] },
    }));
    await openStats();
    expect(await screen.findByText(/Nothing spent in this month/i)).toBeTruthy();
  });

  it('shows the refusal rather than an empty report', async () => {
    api.getFinanceReport.mockRejectedValue(new Error('The window ends before it starts'));
    render(<FinancePanel />);
    fireEvent.click(await screen.findByTestId('finance-view-stats'));
    expect(await screen.findByText('The window ends before it starts')).toBeTruthy();
  });
});

describe('receipts on a row', () => {
  it('shows a paperclip only where something is actually kept', async () => {
    api.getLedger.mockResolvedValue(ledger([
      txn({ id: 1, attachment_count: 0 }),
      txn({ id: 2, attachment_count: 2, note: 'Taxi' }),
    ]));
    render(<FinancePanel />);
    const kept = await screen.findByTestId('finance-receipts-2');
    expect(screen.queryByTestId('finance-receipts-1')).toBeNull();
    expect(kept.getAttribute('data-count')).toBe('2');
    // The count is on the row itself: asking per row would be a query each.
    expect(within(kept).getByText('2')).toBeTruthy();
  });

  it('says how many there are, so the label is not just an icon', async () => {
    api.getLedger.mockResolvedValue(ledger([txn({ id: 3, attachment_count: 1,
                                                  note: 'Lunch' })]));
    render(<FinancePanel />);
    expect(await screen.findByLabelText('1 receipt for Lunch')).toBeTruthy();
  });

  it('opens the receipts for that record', async () => {
    api.getLedger.mockResolvedValue(ledger([txn({ id: 4, attachment_count: 1 })]));
    api.getAttachments.mockResolvedValue([]);
    render(<FinancePanel />);
    fireEvent.click(await screen.findByTestId('finance-receipts-4'));
    expect(await screen.findByTestId('receipts-dialog')).toBeTruthy();
    await waitFor(() => expect(api.getAttachments).toHaveBeenCalledWith(4));
  });
});


describe('what is on a row', () => {
  const menu = async (over) => {
    api.getLedger.mockResolvedValue(ledger([txn({ note: 'Somsa', ...over })]));
    render(<FinancePanel />);
    fireEvent.click(await screen.findByRole('button', { name: 'More for Somsa' }));
  };

  it('adds a receipt to a record that has none, from its menu', async () => {
    await menu({ attachment_count: 0 });
    fireEvent.click(screen.getByRole('menuitem', { name: 'Add a receipt' }));
    expect(await screen.findByTestId('receipts-dialog')).toBeTruthy();
  });

  it('deletes from the menu, and names what', async () => {
    api.deleteTransaction.mockResolvedValue({});
    await menu();
    fireEvent.click(screen.getByRole('menuitem', { name: 'Delete Somsa' }));
    await waitFor(() => expect(api.deleteTransaction).toHaveBeenCalledWith(1));
  });

  // Red and blue alone say nothing to somebody who cannot tell them apart.
  it('says in or out with a sign, and gives a transfer neither', async () => {
    api.getLedger.mockResolvedValue(ledger([
      txn({ id: 1, amount_minor: 500000 }),
      txn({ id: 2, kind: 'income', amount_minor: 700000 }),
      txn({ id: 3, kind: 'transfer', amount_minor: 900000, from_account_name: 'Cash', to_account_name: 'Card' }),
    ]));
    render(<FinancePanel />);
    expect((await screen.findByTestId('finance-row-1')).textContent).toMatch(/-5\u202f000$/);
    expect(screen.getByTestId('finance-row-2').textContent).toMatch(/\+7\u202f000$/);
    expect(screen.getByTestId('finance-row-3').textContent).toMatch(/Transfer9\u202f000$/);
  });

  it('is never without a picture', async () => {
    api.getLedger.mockResolvedValue(ledger([
      txn({ id: 1, category_icon: null, category_name: null, category_id: null }),
      txn({ id: 2, category_icon: '🍜' }),
    ]));
    render(<FinancePanel />);
    expect((await screen.findByTestId('finance-row-1')).textContent).toContain('🏷️');
    expect(screen.getByTestId('finance-row-2').textContent).toContain('🍜');
  });
});

describe('correcting a record that is already there', () => {
  /**
   * The one from the screenshots: a hat and a scarf, logged as clothes, filed
   * under Food, with nothing that could move it. Deleting and retyping is not
   * a fix — it throws away the receipt photo hanging off the row and loses
   * the import key, so the next import of the same file restores the old
   * version.
   */
  const openEditor = async (over = {}) => {
    api.getLedger.mockResolvedValue(ledger([txn(over)]));
    api.updateTransaction.mockResolvedValue({});
    render(<FinancePanel />);
    fireEvent.click(await screen.findByTestId('finance-edit-1'));
    return screen.findByTestId('finance-edit-dialog');
  };

  it('opens the record with its own values already in the fields', async () => {
    await openEditor();
    expect(screen.getByLabelText('Amount').value).toBe('6\u202f000,00');
    expect(screen.getByLabelText('Date').value).toBe('2026-11-18');
    expect(screen.getByLabelText('Note').value).toBe('Orbit');
    // The kind it already is, not the form's default.
    expect(screen.getByRole('button', { name: 'Expense' })
      .getAttribute('aria-pressed')).toBe('true');
  });

  it('patches the row rather than creating a second one', async () => {
    await openEditor();
    fireEvent.change(screen.getByLabelText('Amount'), { target: { value: '8000' } });
    fireEvent.click(screen.getByRole('button', { name: /save the correction/i }));

    await waitFor(() => expect(api.updateTransaction).toHaveBeenCalled());
    const [id, body] = api.updateTransaction.mock.calls[0];
    expect(id).toBe(1);
    expect(body.amount_minor).toBe(800000);
    expect(api.createTransaction).not.toHaveBeenCalled();
  });

  it('sends an explicit null so a category can actually be cleared', async () => {
    // "Not sent" and "sent as empty" have to be different, or a misfile
    // could never be undone — only moved somewhere else.
    await openEditor({ category_id: null, category_name: null });
    fireEvent.click(screen.getByRole('button', { name: /save the correction/i }));
    await waitFor(() => expect(api.updateTransaction).toHaveBeenCalled());
    expect(api.updateTransaction.mock.calls[0][1].category_id).toBeNull();
  });

  it('carries a tag, which the importer used to throw away', async () => {
    await openEditor({ tag: 'work' });
    expect(screen.getByLabelText('Tag').value).toBe('work');
  });

  it('closes without saving when the correction is abandoned', async () => {
    await openEditor();
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    await waitFor(() =>
      expect(screen.queryByTestId('finance-edit-dialog')).toBeNull());
    expect(api.updateTransaction).not.toHaveBeenCalled();
  });
});


describe('accounts you can correct', () => {
  const openManager = async () => {
    render(<FinancePanel />);
    fireEvent.click(await screen.findByTestId('finance-view-summary'));
    fireEvent.click(await screen.findByTestId('finance-manage-accounts'));
    return screen.findByTestId('account-manager');
  };

  it('renames an account without touching anything else', async () => {
    api.updateFinanceAccount.mockResolvedValue({ ...CARD, name: 'Humo' });
    await openManager();

    fireEvent.click(screen.getByTestId('account-edit-2'));
    fireEvent.change(screen.getByTestId('account-name'), { target: { value: 'Humo' } });
    fireEvent.click(screen.getByTestId('account-save'));

    await waitFor(() => expect(api.updateFinanceAccount).toHaveBeenCalled());
    const [id, body] = api.updateFinanceAccount.mock.calls[0];
    expect(id).toBe(2);
    expect(body.name).toBe('Humo');
  });

  it('creates a second card', async () => {
    api.createFinanceAccount.mockResolvedValue({ ...CARD, id: 3, name: 'Uzum' });
    await openManager();

    fireEvent.click(screen.getByTestId('account-new'));
    fireEvent.change(screen.getByTestId('account-name'), { target: { value: 'Uzum' } });
    fireEvent.change(screen.getByTestId('account-group'), { target: { value: 'card' } });
    fireEvent.click(screen.getByTestId('account-save'));

    await waitFor(() => expect(api.createFinanceAccount).toHaveBeenCalled());
    const body = api.createFinanceAccount.mock.calls[0][0];
    expect(body).toMatchObject({ name: 'Uzum', group: 'card', currency: 'UZS' });
  });

  it('takes the opening balance in money, not in minor units', async () => {
    api.createFinanceAccount.mockResolvedValue({ ...CASH, id: 4 });
    await openManager();
    fireEvent.click(screen.getByTestId('account-new'));
    fireEvent.change(screen.getByTestId('account-name'), { target: { value: 'Wallet' } });
    // Typed as it is spoken. Asking for 5000000 and calling it "minor units"
    // is how somebody books a hundredth of what they meant.
    fireEvent.change(screen.getByTestId('account-opening'), { target: { value: '50 000' } });
    fireEvent.click(screen.getByTestId('account-save'));

    await waitFor(() => expect(api.createFinanceAccount).toHaveBeenCalled());
    expect(api.createFinanceAccount.mock.calls[0][0].opening_balance_minor).toBe(5000000);
  });

  it('groups the opening balance as it is typed', async () => {
    await openManager();
    fireEvent.click(screen.getByTestId('account-new'));
    fireEvent.change(screen.getByTestId('account-opening'), { target: { value: '5000000' } });
    // Seven digits is exactly where a factor of ten hides.
    expect(screen.getByTestId('account-opening').value).toBe('5\u202f000\u202f000');
  });

  it('groups an opening balance that begins owing, minus and all', async () => {
    await openManager();
    fireEvent.click(screen.getByTestId('account-new'));
    fireEvent.change(screen.getByTestId('account-opening'), { target: { value: '-2500000' } });
    expect(screen.getByTestId('account-opening').value).toBe('- 2\u202f500\u202f000');
  });

  it('lets a card start out owing', async () => {
    api.createFinanceAccount.mockResolvedValue({ ...CARD, id: 4 });
    await openManager();
    fireEvent.click(screen.getByTestId('account-new'));
    fireEvent.change(screen.getByTestId('account-name'), { target: { value: 'Uzum' } });
    fireEvent.change(screen.getByTestId('account-group'), { target: { value: 'card' } });
    fireEvent.change(screen.getByTestId('account-opening'), { target: { value: '-2 000' } });
    fireEvent.click(screen.getByTestId('account-save'));

    await waitFor(() => expect(api.createFinanceAccount).toHaveBeenCalled());
    expect(api.createFinanceAccount.mock.calls[0][0].opening_balance_minor).toBe(-200000);
  });

  it('leaves words in the opening balance alone instead of filtering them to a number', async () => {
    await openManager();
    fireEvent.click(screen.getByTestId('account-new'));
    fireEvent.change(screen.getByTestId('account-opening'), { target: { value: 'about 50k' } });
    // Grouping must not become a filter here: stripping the letters would
    // leave a plausible 50 and nothing for the guard on save to refuse.
    expect(screen.getByTestId('account-opening').value).toBe('about 50k');
  });

  it('refuses an opening balance that is not a number', async () => {
    await openManager();
    fireEvent.click(screen.getByTestId('account-new'));
    fireEvent.change(screen.getByTestId('account-name'), { target: { value: 'Wallet' } });
    fireEvent.change(screen.getByTestId('account-opening'), { target: { value: 'about 50k' } });
    fireEvent.click(screen.getByTestId('account-save'));

    // Coercing it to zero would set an opening balance nobody typed and move
    // every total that follows from it.
    await screen.findByRole('alert');
    expect(api.createFinanceAccount).not.toHaveBeenCalled();
  });

  it('shows an existing opening balance as money, ready to correct', async () => {
    api.getFinanceAccounts.mockResolvedValue([
      { ...CASH, opening_balance_minor: 5000000, transaction_count: 0 },
    ]);
    await openManager();
    fireEvent.click(screen.getByTestId('account-edit-1'));
    // The thin separator this app formats with, not a plain space: the value
    // sits in an input, which testing-library does not normalise.
    expect(screen.getByTestId('account-opening').value).toBe('50\u202f000,00');
  });

  it('says what removing did, once the list has caught up', async () => {
    api.getFinanceAccounts.mockResolvedValue([{ ...CASH, transaction_count: 4 }]);
    api.deleteFinanceAccount.mockResolvedValue(
      { outcome: 'archived', transactions: 4, name: 'Cash' });
    await openManager();
    fireEvent.click(screen.getByTestId('account-edit-1'));
    fireEvent.click(screen.getByTestId('account-remove'));

    const said = await screen.findByTestId('account-outcome');
    // In the words of the thing it actually did, with the count that made it
    // do that rather than the other one.
    expect(said.textContent).toMatch(/put away/i);
    expect(said.textContent).toMatch(/4 records/);
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('does not claim success when the list would not reload', async () => {
    api.deleteFinanceAccount.mockResolvedValue(
      { outcome: 'deleted', transactions: 0, name: 'Cash' });
    await openManager();
    fireEvent.click(screen.getByTestId('account-edit-1'));
    // The delete worked; the refetch did not. Saying "deleted" over a list
    // that still shows the account reads as the delete not having worked.
    api.getFinanceAccounts.mockRejectedValue(new Error('offline'));
    fireEvent.click(screen.getByTestId('account-remove'));

    await screen.findByRole('alert');
    expect(screen.queryByTestId('account-outcome')).toBeNull();
  });

  it('asks for a settlement day only on a card', async () => {
    await openManager();
    // Cash: the question does not apply, so it is not asked.
    fireEvent.click(screen.getByTestId('account-edit-1'));
    expect(screen.queryByTestId('account-settlement')).toBeNull();
    fireEvent.change(screen.getByTestId('account-group'), { target: { value: 'card' } });
    expect(screen.getByTestId('account-settlement')).toBeTruthy();
  });

  it('freezes the currency once records sit on the account', async () => {
    api.getFinanceAccounts.mockResolvedValue([
      { ...CASH, transaction_count: 12 }, { ...CARD, transaction_count: 0 },
    ]);
    await openManager();

    // Changing it would relabel every past amount on the account: the same
    // figures, a different currency, with nothing in the record to show it.
    fireEvent.click(screen.getByTestId('account-edit-1'));
    expect(screen.getByTestId('account-currency').disabled).toBe(true);
    fireEvent.click(screen.getByText('Back'));
    fireEvent.click(screen.getByTestId('account-edit-2'));
    expect(screen.getByTestId('account-currency').disabled).toBe(false);
  });

  it('says it will put away, not delete, an account that holds records', async () => {
    api.getFinanceAccounts.mockResolvedValue([{ ...CASH, transaction_count: 12 }]);
    await openManager();
    fireEvent.click(screen.getByTestId('account-edit-1'));
    // The word on the button matches what the button does, before it is
    // pressed. "Delete" that silently archives is how people lose track of
    // what their own data did.
    expect(screen.getByTestId('account-remove').textContent).toMatch(/Put away/);
  });

  it('offers a real delete for an account nothing was recorded on', async () => {
    api.getFinanceAccounts.mockResolvedValue([{ ...CASH, transaction_count: 0 }]);
    await openManager();
    fireEvent.click(screen.getByTestId('account-edit-1'));
    expect(screen.getByTestId('account-remove').textContent).toMatch(/Delete/);
  });
});

describe("a card's statement", () => {
  const summary = async () => {
    render(<FinancePanel />);
    fireEvent.click(await screen.findByTestId('finance-view-summary'));
    return screen.findByTestId('finance-summary');
  };

  it('shows what is payable apart from what has piled up since', async () => {
    api.getFinanceAccounts.mockResolvedValue([CASH, {
      ...CARD,
      settlement_day: 25,
      statement: { statement_on: '2026-10-25', payable_minor: 150000, since_minor: 50000 },
    }]);
    await summary();
    const line = screen.getByTestId('finance-statement-2');
    // Two obligations with two dates. Adding them makes a card look overdue
    // the day after you clear it.
    expect(within(line).getByText('1 500')).toBeTruthy();
    expect(within(line).getByText('500')).toBeTruthy();
    expect(line.textContent).toMatch(/2026-10-25/);
  });

  it('shows nothing for a card with no settlement day', async () => {
    await summary();
    expect(screen.queryByTestId('finance-statement-2')).toBeNull();
  });
});

describe('what you can actually spend', () => {
  it('leaves savings out of the on-hand figure', async () => {
    api.getFinanceAccounts.mockResolvedValue([
      CASH,
      { id: 5, name: 'Deposit', group: 'savings', currency: 'UZS',
        balance_minor: 5000000, archived: false },
    ]);
    render(<FinancePanel />);
    fireEvent.click(await screen.findByTestId('finance-view-summary'));
    const networth = await screen.findByTestId('finance-networth');
    const at = (name) => within(within(networth).getByTestId(`finance-figure-${name}`));
    // Savings are yours, but calling them spendable is how a month's budget
    // quietly eats next year's deposit.
    expect(at('on-hand').getByText('30 000')).toBeTruthy();
    expect(at('assets').getByText('80 000')).toBeTruthy();
  });
});

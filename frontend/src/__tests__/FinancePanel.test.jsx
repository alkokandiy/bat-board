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
    deleteTransaction: vi.fn(),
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
    // Cash 30 000,00 asset; card owes 2 000,00 → net 28 000,00.
    expect(within(networth).getByText('30 000,00')).toBeTruthy();
    expect(within(networth).getByText('2 000,00')).toBeTruthy();
    expect(within(networth).getByText('28 000,00')).toBeTruthy();
  });

  it('breaks spending down by category with a share', async () => {
    api.getLedger.mockResolvedValue(ledger([
      txn({ id: 1, amount_minor: 75000, category_name: 'Food', parent_category_name: null }),
      txn({ id: 2, amount_minor: 25000, category_name: 'Tech',
            parent_category_name: null, category_icon: '💻' }),
    ]));
    render(<FinancePanel />);
    await screen.findByTestId('finance-view-summary');
    fireEvent.click(screen.getByTestId('finance-view-summary'));
    const breakdown = await screen.findByTestId('finance-by-category');
    expect(within(breakdown).getByText('75%')).toBeTruthy();
    expect(within(breakdown).getByText('25%')).toBeTruthy();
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
    expect(screen.getByLabelText('Category')).toBeTruthy();
    fireEvent.click(screen.getByTestId('kind-transfer'));
    expect(screen.queryByLabelText('Category')).toBeNull();
  });

  it('converts what was typed into minor units', async () => {
    api.createTransaction.mockResolvedValue({});
    renderForm();
    fireEvent.change(screen.getByLabelText('Amount'), { target: { value: '45' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));

    await waitFor(() => expect(api.createTransaction).toHaveBeenCalled());
    expect(api.createTransaction.mock.calls[0][0].amount_minor).toBe(4500);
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

    fireEvent.change(screen.getByLabelText('Category'), { target: { value: '10' } });
    fireEvent.click(screen.getByTestId('kind-income'));
    fireEvent.change(screen.getByLabelText('Amount'), { target: { value: '100' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));

    await waitFor(() => expect(api.createTransaction).toHaveBeenCalled());
    expect(api.createTransaction.mock.calls[0][0].category_id).toBeNull();
  });
});

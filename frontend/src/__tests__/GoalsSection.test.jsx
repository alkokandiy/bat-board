import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, act, within, waitFor } from '@testing-library/react';
import GoalsSection from '../components/GoalsSection';
import { api } from '../utils/api';

vi.mock('../utils/api', () => ({
  api: {
    getFinanceGoals: vi.fn(),
    createFinanceGoal: vi.fn(),
    updateFinanceGoal: vi.fn(),
    deleteFinanceGoal: vi.fn(),
  },
}));

const ACCOUNTS = [
  { id: 1, name: 'Cash', group: 'cash', currency: 'UZS', balance_minor: 3000000 },
  { id: 2, name: 'Pot', group: 'savings', currency: 'UZS', balance_minor: 45000000 },
  { id: 3, name: 'Dollars', group: 'savings', currency: 'USD', balance_minor: 450000 },
];

const money = (minor) => ({ said: String(minor), minor });

const goal = (over = {}) => ({
  id: 7, name: 'The car', currency: 'UZS',
  target: money(180000000), saved: money(45000000), remaining: money(135000000),
  progress: 0.25, reached: false, target_date: null, archived: false,
  accounts: [{ id: 2, name: 'Pot' }],
  pace: { basis: 'history', periods: 6, monthly_surplus: money(10000000),
          months_to_target: 14, projected_date: '2028-02-20' },
  ...over,
});

async function mount(goals = [goal()]) {
  api.getFinanceGoals.mockResolvedValue(goals);
  await act(async () => {
    render(<GoalsSection accounts={ACCOUNTS} currency="UZS" />);
  });
}

beforeEach(() => vi.clearAllMocks());

describe('how far off it is', () => {
  it('shows saved against target, not just a bar', async () => {
    await mount();
    const card = screen.getByTestId('goal-7');
    expect(within(card).getByText('450 000,00')).toBeInTheDocument();
    expect(within(card).getByText('1 800 000,00')).toBeInTheDocument();
    expect(within(card).getByText('25%')).toBeInTheDocument();
    expect(within(card).getByRole('progressbar').getAttribute('aria-valuenow')).toBe('25');
  });

  it('says how many months at the rate they actually save', async () => {
    await mount();
    expect(screen.getByTestId('goal-pace-7').textContent)
      .toMatch(/14 months at what you usually have spare — 2028-02-20/);
  });

  it('says years once months stop being a unit anyone thinks in', async () => {
    // 642 months is arithmetically right and tells a person nothing. The
    // point of saying it in years is that an out-of-reach goal reads as one.
    await mount([goal({ pace: { basis: 'history', periods: 6,
                                monthly_surplus: money(700000),
                                months_to_target: 642,
                                projected_date: '2080-06-22' } })]);
    const text = screen.getByTestId('goal-pace-7').textContent;
    expect(text).toMatch(/54 years at what you usually have spare/);
    expect(text).not.toMatch(/642/);
  });

  it('still counts in months for anything inside two years', async () => {
    await mount([goal({ pace: { basis: 'history', periods: 6,
                                monthly_surplus: money(10000000),
                                months_to_target: 23,
                                projected_date: '2028-11-22' } })]);
    expect(screen.getByTestId('goal-pace-7').textContent).toMatch(/23 months/);
  });

  it('says plainly when there are too few months to tell', async () => {
    await mount([goal({ pace: { basis: 'thin', periods: 2, needs_periods: 3 } })]);
    expect(screen.getByTestId('goal-pace-7').textContent)
      .toMatch(/Not enough months logged yet/);
  });

  it('does not invent an exchange rate for a goal in another currency', async () => {
    await mount([goal({ pace: { basis: 'other_currency', main_currency: 'UZS' } })]);
    const text = screen.getByTestId('goal-pace-7').textContent;
    expect(text).toMatch(/depends on a rate nothing here knows/);
    // The prose may say "how many months"; what it must never do is name a
    // number of them, because that would be an exchange rate in disguise.
    expect(text).not.toMatch(/\d+\s*months?/);
  });

  it('describes a stalled goal rather than forecasting never', async () => {
    await mount([goal({ pace: { basis: 'history', periods: 6,
                                monthly_surplus: money(-500000),
                                months_to_target: null, reason: 'nothing_spare' } })]);
    expect(screen.getByTestId('goal-pace-7').textContent)
      .toMatch(/not moving at the moment/);
  });

  it('marks a reached goal as done and drops the pace line', async () => {
    await mount([goal({ reached: true, progress: 1, saved: money(180000000),
                        remaining: money(0) })]);
    expect(screen.getByText('REACHED')).toBeInTheDocument();
    expect(screen.queryByTestId('goal-pace-7')).toBeNull();
  });
});

describe('whether the date they picked is reachable', () => {
  const withVerdict = (v) => goal({
    target_date: '2027-06-20',
    verdict: { months_left: 6, required_monthly: money(22500000),
               overdue: false, ...v },
  });

  it('puts the monthly figure next to how often they have managed it', async () => {
    await mount([withVerdict({ cleared_in: 2, out_of: 6 })]);
    const v = screen.getByTestId('goal-verdict-7');
    // \u202f is the narrow no-break space the money formatter groups with.
    expect(v.textContent).toMatch(/By 2027-06-20 needs 225\u202f000,00 a month/);
    expect(v.textContent).toMatch(/cleared in 2 of 6/);
  });

  it('says outright when they have never once managed it', async () => {
    await mount([withVerdict({ cleared_in: 0, out_of: 6 })]);
    const v = screen.getByTestId('goal-verdict-7');
    expect(v.textContent).toMatch(/not once in the last 6/);
    expect(v.innerHTML).toMatch(/signal-late/);
  });

  it('reads as encouraging when they clear it most months', async () => {
    await mount([withVerdict({ cleared_in: 5, out_of: 6 })]);
    expect(screen.getByTestId('goal-verdict-7').innerHTML).toMatch(/signal-good/);
  });

  it('asks for the whole remainder when the date is this month', async () => {
    await mount([withVerdict({ months_left: 0, cleared_in: 0, out_of: 6 })]);
    expect(screen.getByTestId('goal-verdict-7').textContent).toMatch(/outright/);
  });

  it('says a past date has passed instead of pretending it has not', async () => {
    await mount([withVerdict({ months_left: 0, overdue: true, cleared_in: 1, out_of: 6 })]);
    expect(screen.getByTestId('goal-verdict-7').textContent)
      .toMatch(/That date has passed/);
  });
});

describe('making one', () => {
  it('offers only accounts in the goal currency', async () => {
    await mount([]);
    await act(async () => { fireEvent.click(screen.getByTestId('goal-add')); });
    const picker = screen.getByTestId('goal-accounts');
    expect(within(picker).getByText('Cash')).toBeInTheDocument();
    expect(within(picker).getByText('Pot')).toBeInTheDocument();
    // The som/dollar mix is the one bug this feature must not have.
    expect(within(picker).queryByText('Dollars')).toBeNull();
  });

  it('swaps the eligible accounts when the currency changes', async () => {
    await mount([]);
    await act(async () => { fireEvent.click(screen.getByTestId('goal-add')); });
    await act(async () => {
      fireEvent.change(screen.getByTestId('goal-currency'), { target: { value: 'USD' } });
    });
    const picker = screen.getByTestId('goal-accounts');
    expect(within(picker).getByText('Dollars')).toBeInTheDocument();
    expect(within(picker).queryByText('Pot')).toBeNull();
  });

  it('sends real money as minor units', async () => {
    api.createFinanceGoal.mockResolvedValue(goal());
    await mount([]);
    await act(async () => { fireEvent.click(screen.getByTestId('goal-add')); });
    await act(async () => {
      fireEvent.change(screen.getByTestId('goal-name'), { target: { value: 'The car' } });
      fireEvent.change(screen.getByTestId('goal-amount'), { target: { value: '18000000' } });
    });
    await act(async () => { fireEvent.click(screen.getByTestId('goal-account-2')); });
    await act(async () => { fireEvent.click(screen.getByTestId('goal-save')); });
    expect(api.createFinanceGoal).toHaveBeenCalledWith({
      name: 'The car', target_minor: 1800000000, currency: 'UZS', account_ids: [2],
    });
  });

  it('refuses a goal with no target rather than creating a zero one', async () => {
    await mount([]);
    await act(async () => { fireEvent.click(screen.getByTestId('goal-add')); });
    await act(async () => {
      fireEvent.change(screen.getByTestId('goal-name'), { target: { value: 'The car' } });
    });
    await act(async () => { fireEvent.click(screen.getByTestId('goal-save')); });
    expect(screen.getByTestId('goal-error')).toBeInTheDocument();
    expect(api.createFinanceGoal).not.toHaveBeenCalled();
  });

  it('says what a goal is, where someone has none', async () => {
    await mount([]);
    expect(screen.getByText(/whether a date you pick is one you have actually managed/))
      .toBeInTheDocument();
  });
});

describe('changing one', () => {
  it('will not let the currency drift away from the accounts', async () => {
    await mount();
    await act(async () => { fireEvent.click(screen.getByTestId('goal-edit-7')); });
    expect(screen.getByTestId('goal-currency-fixed').textContent).toBe('UZS');
    expect(screen.queryByTestId('goal-currency')).toBeNull();
  });

  it('clears a date that is emptied rather than leaving the old one', async () => {
    api.updateFinanceGoal.mockResolvedValue(goal());
    await mount([goal({ target_date: '2027-06-20' })]);
    await act(async () => { fireEvent.click(screen.getByTestId('goal-edit-7')); });
    await act(async () => {
      fireEvent.change(screen.getByTestId('goal-date'), { target: { value: '' } });
    });
    await act(async () => { fireEvent.click(screen.getByTestId('goal-save')); });
    expect(api.updateFinanceGoal.mock.calls[0][1].clear_target_date).toBe(true);
  });

  it('deletes the goal and says nothing about moving money', async () => {
    api.deleteFinanceGoal.mockResolvedValue({ deleted: true, money_moved: false });
    await mount();
    await act(async () => { fireEvent.click(screen.getByTestId('goal-edit-7')); });
    await act(async () => { fireEvent.click(screen.getByTestId('goal-delete')); });
    expect(api.deleteFinanceGoal).toHaveBeenCalledWith(7);
    await waitFor(() => expect(screen.queryByTestId('goal-dialog')).toBeNull());
  });
});

import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, act, within } from '@testing-library/react';
import Debrief from '../components/Debrief';
import { api } from '../utils/api.js';

vi.mock('../utils/api.js', () => ({ api: { getDebrief: vi.fn(), updateMission: vi.fn() } }));

const record = (over) => ({
  span: 'day', start: '2026-11-20', end: '2026-11-20', is_today: true,
  done: [], left: [], habits: [], focus: [{ date: '2026-11-20', minutes: 0 }], ...over,
});
const left = { id: 4, title: 'Lab report', priority: 'medium', due_date: '2026-11-18' };
const habit = (over) => ({ id: 1, name: 'Read', kept: 0, asked: 1, rested: 0, last_day_state: 'missed', ...over });

const show = async (over) => {
  api.getDebrief.mockResolvedValue(record(over));
  const fns = {
    onOpen: vi.fn(),
    onRefreshMissions: vi.fn().mockResolvedValue(), onRefreshAccount: vi.fn().mockResolvedValue(),
  };
  await act(async () => { render(<Debrief {...fns} />); });
  return fns;
};
const click = (name) => act(async () => { fireEvent.click(screen.getByRole('button', { name })); });

beforeEach(() => { vi.clearAllMocks(); api.updateMission.mockResolvedValue({}); });

describe('what was left', () => {
  // The day after the SERVER's today. This device may be a day away from it.
  it('goes to tomorrow in one tap, and back', async () => {
    const { onRefreshMissions } = await show({ left: [left] });
    await click('Tomorrow — Lab report');
    expect(api.updateMission).toHaveBeenLastCalledWith(4, { due_date: '2026-11-21T00:00:00Z' });
    expect(onRefreshMissions).toHaveBeenCalled();
    await click('Undo');
    expect(api.updateMission).toHaveBeenLastCalledWith(4, { due_date: '2026-11-18T00:00:00Z' });
  });

  it('goes to a day they pick, to no day, or to done', async () => {
    await show({ left: [left] });
    await act(async () => {
      fireEvent.change(screen.getByLabelText('Another day — Lab report'), { target: { value: '2026-12-24' } });
    });
    expect(api.updateMission).toHaveBeenLastCalledWith(4, { due_date: '2026-12-24T00:00:00Z' });
    await click('No date — Lab report');
    expect(api.updateMission).toHaveBeenLastCalledWith(4, { due_date: null });
    await click('Done — Lab report');
    expect(api.updateMission).toHaveBeenLastCalledWith(4, { status: 'completed' });
  });

  it('says so when it did not move', async () => {
    api.updateMission.mockRejectedValue(new Error('No signal'));
    await show({ left: [left] });
    await click('Tomorrow — Lab report');
    expect(screen.getByRole('status')).toHaveTextContent('No signal');
  });
});

describe('the record', () => {
  it('names each habit by what the day says of it', async () => {
    await show({ habits: [
      habit({ id: 1, name: 'Read', last_day_state: 'done' }), habit({ id: 2, name: 'Run', last_day_state: 'rested' }),
      habit({ id: 3, name: 'Write', last_day_state: 'today' }), habit({ id: 4, name: 'Cook' }),
    ] });
    const rows = screen.getAllByRole('listitem').map((r) => r.textContent.trim());
    expect(rows).toEqual(['Read Kept', 'Run Rested', 'Write Not yet', 'Cook Not kept']);
  });

  it('gives no score', async () => {
    await show({ habits: [habit()], done: [{ id: 9, title: 'Call' }] });
    expect(document.body.textContent).not.toMatch(/%|score|out of/i);
  });

  it('counts a week, and leaves out a number nobody promised', async () => {
    await show({ span: 'week', start: '2026-11-16', habits: [
      habit({ kept: 3, asked: 5, rested: 1 }), habit({ id: 2, name: 'Pay rent', kept: 1, asked: null }),
    ] });
    await click('Week');
    expect(api.getDebrief).toHaveBeenLastCalledWith('week', null);
    expect(screen.getByText('3 of 5 · rested 1')).toBeTruthy();
    expect(screen.getByText('kept 1')).toBeTruthy();
  });
});

describe('looking further back', () => {
  it('cannot go past today, and goes back a day', async () => {
    await show();
    expect(screen.getByRole('button', { name: 'The day after' })).toBeDisabled();
    await click('The day before');
    expect(api.getDebrief).toHaveBeenLastCalledWith('day', '2026-11-19');
  });

  // Opened on a Friday, the week before still has its weekend in it.
  it('goes back to a whole week, and forward to this one', async () => {
    await show({ span: 'week', start: '2026-11-16' });
    await click('Week');
    await click('The week before');
    expect(api.getDebrief).toHaveBeenLastCalledWith('week', '2026-11-15');
    api.getDebrief.mockResolvedValue(record({ span: 'week', start: '2026-11-09', end: '2026-11-15', is_today: false }));
    await click('Day'); await click('Week');
    await click('The week after');
    expect(api.getDebrief).toHaveBeenLastCalledWith('week', null);
  });

  it('says it did not load, and tries again', async () => {
    api.getDebrief.mockRejectedValueOnce(new Error('No signal'));
    await act(async () => { render(<Debrief onOpen={vi.fn()} />); });
    expect(within(screen.getByRole('alert')).getByText(/No signal/)).toBeTruthy();
    expect(screen.queryByText('Nothing left over')).toBeNull();
    api.getDebrief.mockResolvedValue(record());
    await click('Try again');
    expect(screen.getByText('Nothing left over')).toBeTruthy();
  });
});

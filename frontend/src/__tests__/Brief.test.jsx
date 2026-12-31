import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { cleanup, render, screen, fireEvent, act } from '@testing-library/react';
import Brief from '../components/Brief';
import { buildCommands } from '../components/CommandLine';
import { addDays, dayKey } from '../utils/today';
import { api } from '../utils/api.js';

vi.mock('../utils/api.js', () => ({
  api: {
    getAlfredWork: () => Promise.resolve({ doing: [], ready: [], regular: [] }),
    getCalendarEvents: vi.fn(), getCountdowns: vi.fn(), updateMission: vi.fn(),
    checkInHabit: vi.fn(), logHabitAmount: vi.fn(), removeHabitCheckIn: vi.fn(),
  },
}));
vi.mock('../utils/migrateLocalStorage.js', () => ({ migrateOnce: vi.fn().mockResolvedValue() }));

const due = (n) => `${dayKey(addDays(new Date(), n))}T00:00:00Z`;
const mission = (over) => ({ id: 1, title: 'Lab report', status: 'pending', priority: 'medium', due_date: due(-2), ...over });
const habit = (over) => ({ id: 5, name: 'Read', due_today: true, times_target: 1, done_this_period: 0, ...over });

const show = async (props = {}) => {
  const fns = {
    onCapture: vi.fn().mockResolvedValue(), onGo: vi.fn(), onOpen: vi.fn(), onFocusOn: vi.fn(),
    onRefreshMissions: vi.fn(), onRefreshHabits: vi.fn(), onRefreshAccount: vi.fn(),
  };
  await act(async () => { render(<Brief missions={[]} habits={[]} {...fns} {...props} />); });
  return fns;
};
const click = (name) => act(async () => { fireEvent.click(screen.getByRole('button', { name })); });
const lit = () => screen.getByTestId('signal').dataset.lit;

beforeEach(() => {
  vi.clearAllMocks();
  api.getCalendarEvents.mockResolvedValue([]);
  api.getCountdowns.mockResolvedValue([]);
  api.updateMission.mockResolvedValue({});
  api.checkInHabit.mockResolvedValue({});
  api.logHabitAmount.mockResolvedValue({});
  api.removeHabitCheckIn.mockResolvedValue({});
});

describe('the signal', () => {
  it('is lit for something late', async () => { await show({ missions: [mission()] }); expect(lit()).toBe('true'); });
  it('is lit for something due today', async () => {
    await show({ missions: [mission({ due_date: due(0) })] });
    expect(lit()).toBe('true');
  });
  it('stays dark for tomorrow, and for a habit', async () => {
    await show({ missions: [mission({ due_date: due(1) })], habits: [habit()] });
    expect(lit()).toBe('false');
  });
});

describe('acting from the brief', () => {
  it('completes a mission, and takes it back', async () => {
    await show({ missions: [mission()] });
    await click('Complete "Lab report"');
    expect(api.updateMission).toHaveBeenLastCalledWith(1, { status: 'completed' });
    await click('Undo');
    expect(api.updateMission).toHaveBeenLastCalledWith(1, { status: 'pending' });
  });

  it('keeps a habit, and takes it back', async () => {
    await show({ habits: [habit()] });
    await click('Keep — Read');
    expect(screen.getByText('Kept: Read')).toBeTruthy();
    await click('Undo');
    expect(api.removeHabitCheckIn).toHaveBeenCalledWith(5);
  });

  // Two of four pages is real in the record and is not a kept day.
  it('never says kept short of the goal, and undoes to the earlier number', async () => {
    api.checkInHabit.mockResolvedValue({ amount_this_period: 3 });
    await show({ habits: [habit({ goal: 4, step: 1, unit: 'pages', amount_this_period: 2 })] });
    await click('+1 — Read');
    expect(screen.queryByText(/Kept/)).toBeNull();
    expect(screen.getByText('Read: 3 of 4, 1 to go')).toBeTruthy();
    await click('Undo');
    expect(api.logHabitAmount).toHaveBeenCalledWith(5, { amount: 2, mode: 'set' });
  });

  it('asks how much on a habit typed by hand, rather than guessing', async () => {
    await show({ habits: [habit({ goal: 4, entry_mode: 'manual' })] });
    await click('Log… — Read');
    expect(api.checkInHabit).not.toHaveBeenCalled();
    expect(screen.getByTestId('habit-amount-save')).toBeTruthy();
  });

  it('says so when a change did not save', async () => {
    api.updateMission.mockRejectedValue(new Error('Backend unreachable'));
    await show({ missions: [mission()] });
    await click('Complete "Lab report"');
    expect(screen.getByRole('status').textContent).toMatch(/unreachable/);
    expect(screen.queryByText(/^Done:/)).toBeNull();
  });
});

describe('what the brief claims', () => {
  it('does not say nothing is scheduled when it could not find out', async () => {
    api.getCalendarEvents.mockRejectedValue(new Error('500'));
    await show();
    expect(screen.queryByText('Nothing scheduled today')).toBeNull();
    expect(screen.getByText('The calendar did not load.')).toBeTruthy();
  });

  it('says how many it left out', async () => {
    const { onGo } = await show({ missions: Array.from({ length: 8 }, (_, i) => mission({ id: i + 1, title: `m${i}` })) });
    await click('3 more in Missions');
    expect(onGo).toHaveBeenCalledWith('missions');
  });

  it('shows how a line was read before it is saved', async () => {
    const { onCapture } = await show();
    fireEvent.change(screen.getByLabelText('Add a mission'), { target: { value: 'Call the bank tomorrow' } });
    expect(screen.getByTestId('capture-reading').textContent).toBe('Call the bank · tomorrow');
    await click('Add it');
    expect(onCapture).toHaveBeenCalledWith(expect.objectContaining({ title: 'Call the bank', due_date: due(1).slice(0, 10) }));
  });
});

describe('what a typed line could mean', () => {
  const build = (query, over = {}) => buildCommands({
    query, places: [{ id: 'missions', label: 'Missions', also: ['Tasks'] }], missions: [mission()],
    habits: [habit()], notes: [], materials: [], ...over,
  });

  it('offers the thing that exists before making another', () => {
    expect(build('lab').map((c) => c.key)).toEqual(['mission-1', 'add', 'ask']);
  });
  it('knows a screen by its other names', () => expect(build('task')[0].id).toBe('missions'));
  it('does not find what is finished', () => {
    expect(build('lab', { missions: [mission({ status: 'completed' })] }).map((c) => c.key)).toEqual(['add', 'ask']);
  });
  it('starts focus on something by name', () => {
    expect(build('focus lab').map((c) => [c.kind, c.on, c.id])).toEqual([['focus', 'mission', 1]]);
  });
  it('and falls back to adding when there is no such thing', () => {
    expect(build('focus on zebras').map((c) => c.kind)).toEqual(['add', 'ask']);
  });
});

describe('an empty board', () => {
  it('offers three things to do, each of which starts it', async () => {
    const { onOpen, onGo } = await show();
    await click(/one small habit/i);
    expect(onOpen).toHaveBeenCalledWith('habit', 'new');
    await click(/work on something/i);
    expect(onGo).toHaveBeenCalledWith('focus');
    await click(/one thing you have to do/i);
    expect(screen.getByLabelText('Add a mission')).toHaveFocus();
  });

  it('stops offering once there is anything on it', async () => {
    await show({ habits: [habit()] });
    expect(screen.queryByText(/three ways to start/i)).toBeNull();
  });
});

describe('closing the day', () => {
  const at = async (hour, props) => {
    vi.useFakeTimers({ toFake: ['Date'], now: new Date(2026, 10, 20, hour) });
    try { return await show(props); } finally { vi.useRealTimers(); }
  };
  it('is offered in the evening', async () => {
    const { onGo } = await at(19, { habits: [habit()] });
    await click(/close the day/i);
    expect(onGo).toHaveBeenCalledWith('debrief');
  });
  it('is not offered in the morning, or on an empty board', async () => {
    await at(9, { habits: [habit()] });
    expect(screen.queryByText(/close the day/i)).toBeNull();
    // Yesterday is still worth a look before six, so the way there stays.
    expect(screen.getByRole('button', { name: /look back/i })).toBeTruthy();
    cleanup();
    await at(19);
    expect(screen.queryByText(/close the day/i)).toBeNull();
  });
});

import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import HabitDetailPanel from '../components/HabitDetailPanel';
import { api } from '../utils/api';

vi.mock('../utils/api', () => ({
  api: {
    getHabitHistory: vi.fn(),
    checkInHabit: vi.fn(),
    removeHabitCheckIn: vi.fn(),
  },
}));

const currentMonth = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
};

// `editable` is the server's, not the panel's — it turns on the user's own
// today, which the browser cannot know. The fixture mirrors the server's
// rule: anything up to today that is not a rest and not before the habit
// existed. Pass `editable` explicitly to pin a specific case.
const buildDays = (month, states = {}, editable = {}) => {
  const [year, m] = month.split('-').map(Number);
  const total = new Date(year, m, 0).getDate();
  return Array.from({ length: total }, (_, i) => {
    const date = `${month}-${String(i + 1).padStart(2, '0')}`;
    const state = states[date] || 'not_due';
    return {
      date,
      state,
      count: state === 'done' ? 1 : 0,
      editable: date in editable ? editable[date]
        : !['rested', 'before', 'upcoming'].includes(state),
    };
  });
};

const history = (over = {}) => ({
  habit_id: 3,
  name: '1 hour of thm training',
  month: '2026-11',
  days: buildDays('2026-11'),
  due_so_far: 12,
  done_this_month: 9,
  rested_this_month: 2,
  missed_this_month: 3,
  check_in_rate: 75,
  total_check_ins: 41,
  streak: 4,
  best_streak: 11,
  ...over,
});

const renderPanel = (over = {}, props = {}) => {
  api.getHabitHistory.mockResolvedValue(history(over));
  const onClose = vi.fn();
  render(<HabitDetailPanel habitId={3} habitName="1 hour of thm training" onClose={onClose} {...props} />);
  return { onClose };
};

beforeEach(() => {
  vi.clearAllMocks();
  api.getHabitHistory.mockResolvedValue(history());
});

describe('the month grid', () => {
  it('puts the first of the month under its real weekday, not the first column', async () => {
    renderPanel();
    const first = await screen.findByTestId('habit-day-2026-11-01');
    const column = Array.from(first.parentElement.children).indexOf(first);
    // 1 November 2026 is a Sunday, so it sits in the seventh Monday-first column.
    expect(column).toBe(6);
  });
});

describe('the five day states', () => {
  it('renders each state with its own marker so none can be confused', async () => {
    renderPanel({
      days: buildDays('2026-11', {
        '2026-11-01': 'done',
        '2026-11-02': 'rested',
        '2026-11-03': 'missed',
        '2026-11-04': 'not_due',
        '2026-11-05': 'upcoming',
      }),
    });

    expect((await screen.findByTestId('habit-day-2026-11-01')).getAttribute('data-state')).toBe('done');
    expect(screen.getByTestId('habit-day-2026-11-02').getAttribute('data-state')).toBe('rested');
    expect(screen.getByTestId('habit-day-2026-11-03').getAttribute('data-state')).toBe('missed');
    expect(screen.getByTestId('habit-day-2026-11-04').getAttribute('data-state')).toBe('not_due');
    expect(screen.getByTestId('habit-day-2026-11-05').getAttribute('data-state')).toBe('upcoming');
  });

  it('shows a rest as neutral, never as a failure or a miss', async () => {
    renderPanel({ days: buildDays('2026-11', { '2026-11-02': 'rested' }) });

    const rested = await screen.findByTestId('habit-day-2026-11-02');
    expect(rested.className).not.toMatch(/signal-late/);
    expect(rested.className).not.toMatch(/signal-self/);
    expect(rested.textContent).not.toMatch(/miss|fail|skip/i);
  });

  it('keeps a missed day visually distinct from a rest', async () => {
    renderPanel({
      days: buildDays('2026-11', {
        '2026-11-02': 'rested',
        '2026-11-03': 'missed',
      }),
    });

    const rested = await screen.findByTestId('habit-day-2026-11-02');
    const missed = screen.getByTestId('habit-day-2026-11-03');
    expect(rested.className).not.toBe(missed.className);
    expect(missed.className).toMatch(/signal-late/);
  });

  it('names every state in the legend', async () => {
    renderPanel();
    const legend = await screen.findByTestId('habit-legend');
    for (const label of ['Done', 'Rested', 'Missed', 'Not due', 'Upcoming', 'Not started yet']) {
      expect(legend.textContent).toContain(label);
    }
  });

  it('draws a day before the habit existed as nothing, never as a miss', async () => {
    // A habit added on the 21st used to paint the first twenty days red.
    renderPanel({
      days: buildDays('2026-11', {
        '2026-11-03': 'before',
        '2026-11-25': 'missed',
      }),
    });

    const before = await screen.findByTestId('habit-day-2026-11-03');
    const missed = screen.getByTestId('habit-day-2026-11-25');
    expect(before.getAttribute('data-state')).toBe('before');
    expect(before.className).not.toMatch(/signal-late/);
    expect(before.className).not.toBe(missed.className);
  });
});

describe('the figures', () => {
  it('renders a missing check-in rate as a dash, never as zero percent', async () => {
    renderPanel({ check_in_rate: null });
    expect(await screen.findByText('—')).toBeTruthy();
    expect(screen.queryByText('0%')).toBeNull();
  });

  it('shows the rate when the server has one', async () => {
    renderPanel({ check_in_rate: 75 });
    expect(await screen.findByText('75%')).toBeTruthy();
  });

  it('shows the month figures it was given', async () => {
    renderPanel({ done_this_month: 9, streak: 4, best_streak: 11, total_check_ins: 41 });
    const figures = await screen.findByTestId('habit-figures');
    expect(within(figures).getByText('9')).toBeTruthy();
    expect(within(figures).getByText('4')).toBeTruthy();
    expect(within(figures).getByText('11')).toBeTruthy();
    expect(within(figures).getByText('41')).toBeTruthy();
  });
});

describe('month navigation', () => {
  it('cannot page forward past the current month', async () => {
    renderPanel();
    await waitFor(() => expect(api.getHabitHistory).toHaveBeenCalled());
    const callsAfterLoad = api.getHabitHistory.mock.calls.length;

    const next = screen.getByRole('button', { name: 'Next month' });
    expect(next).toBeDisabled();

    fireEvent.click(next);
    await waitFor(() => expect(api.getHabitHistory).toHaveBeenCalledTimes(callsAfterLoad));
  });

  it('refetches when moving to the previous month', async () => {
    renderPanel();
    await waitFor(() => expect(api.getHabitHistory).toHaveBeenCalledWith(3, currentMonth()));

    fireEvent.click(screen.getByRole('button', { name: 'Previous month' }));
    await waitFor(() => expect(api.getHabitHistory).toHaveBeenCalledTimes(2));
    expect(api.getHabitHistory.mock.calls[1][0]).toBe(3);
    expect(api.getHabitHistory.mock.calls[1][1]).not.toBe(currentMonth());
  });
});

describe('when the record cannot be loaded', () => {
  it('shows a message instead of an empty box', async () => {
    api.getHabitHistory.mockRejectedValue(new Error('history unavailable'));
    render(<HabitDetailPanel habitId={3} habitName="1 hour of thm training" onClose={vi.fn()} />);

    expect(await screen.findByText('history unavailable')).toBeTruthy();
  });
});

describe('closing the panel', () => {
  it('calls onClose', () => {
    const { onClose } = renderPanel();
    fireEvent.click(screen.getByRole('button', { name: 'Close habit history' }));
    expect(onClose).toHaveBeenCalled();
  });
});


describe('changing month without the box collapsing', () => {
  it('keeps the month on screen while the next one loads', async () => {
    // It used to clear the data first, so the dialog shrank to the height of
    // one line of text and snapped back — which read as the thing breaking
    // every time an arrow was pressed.
    renderPanel();
    await screen.findByTestId('habit-day-2026-11-01');

    let release;
    api.getHabitHistory.mockReturnValue(new Promise((r) => { release = r; }));
    fireEvent.click(screen.getByRole('button', { name: 'Previous month' }));

    // Mid-flight: the old grid is still there, and the empty state is not.
    expect(screen.getByTestId('habit-month')).toBeTruthy();
    expect(screen.queryByText(/GATHERING THE RECORD/i)).toBeNull();

    release(history());
    await waitFor(() => expect(screen.getByTestId('habit-month').className).not.toMatch(/opacity-40/));
  });

  it('marks the month busy while it is being replaced', async () => {
    renderPanel();
    await screen.findByTestId('habit-month');

    api.getHabitHistory.mockReturnValue(new Promise(() => {}));
    fireEvent.click(screen.getByRole('button', { name: 'Previous month' }));

    expect(screen.getByTestId('habit-month').getAttribute('aria-busy')).toBe('true');
  });
});


describe('putting a past day right', () => {
  /**
   * He read four pages yesterday and again today, tapped today, and the
   * calendar said he had missed yesterday — with nothing he could do about
   * it. A record you cannot correct teaches that the record is not worth
   * keeping straight.
   */
  const month = currentMonth();
  const day = (n) => `${month}-${String(n).padStart(2, '0')}`;

  const open = async (states) => {
    api.getHabitHistory.mockResolvedValue({
      ...history(), month, days: buildDays(month, states),
    });
    api.checkInHabit.mockResolvedValue({});
    api.removeHabitCheckIn.mockResolvedValue({});
    render(<HabitDetailPanel habitId={3} onClose={() => {}} />);
    return screen.findByTestId('habit-month');
  };

  it('checks in a day it says was missed', async () => {
    await open({ [day(5)]: 'missed' });
    fireEvent.click(screen.getByTestId(`habit-day-${day(5)}`));
    await waitFor(() => expect(api.checkInHabit).toHaveBeenCalledWith(3, day(5)));
  });

  it('takes a check-in back, because a calendar you can tap you can mistap', async () => {
    await open({ [day(6)]: 'done' });
    fireEvent.click(screen.getByTestId(`habit-day-${day(6)}`));
    await waitFor(() => expect(api.removeHabitCheckIn).toHaveBeenCalledWith(3, day(6)));
  });

  it('reloads the month and tells the screen behind it', async () => {
    const onChanged = vi.fn();
    api.getHabitHistory.mockResolvedValue({
      ...history(), month, days: buildDays(month, { [day(5)]: 'missed' }),
    });
    api.checkInHabit.mockResolvedValue({});
    render(<HabitDetailPanel habitId={3} onClose={() => {}} onChanged={onChanged} />);
    await screen.findByTestId('habit-month');
    api.getHabitHistory.mockClear();

    fireEvent.click(screen.getByTestId(`habit-day-${day(5)}`));
    // The streak and the points moved, and both are on the screen behind.
    await waitFor(() => expect(onChanged).toHaveBeenCalled());
    expect(api.getHabitHistory).toHaveBeenCalled();
  });

  it('will not touch a day that is not a record of anything', async () => {
    await open({ [day(7)]: 'upcoming', [day(8)]: 'before', [day(9)]: 'rested' });
    for (const n of [7, 8, 9]) {
      const cell = screen.getByTestId(`habit-day-${day(n)}`);
      expect(cell.disabled).toBe(true);
      fireEvent.click(cell);
    }
    expect(api.checkInHabit).not.toHaveBeenCalled();
    expect(api.removeHabitCheckIn).not.toHaveBeenCalled();
  });

  it('says so rather than silently leaving the day as it was', async () => {
    api.getHabitHistory.mockResolvedValue({
      ...history(), month, days: buildDays(month, { [day(5)]: 'missed' }),
    });
    api.checkInHabit.mockRejectedValue(new Error('You cannot check in for a day that has not happened.'));
    render(<HabitDetailPanel habitId={3} onClose={() => {}} />);
    await screen.findByTestId('habit-month');
    fireEvent.click(screen.getByTestId(`habit-day-${day(5)}`));
    expect(await screen.findByText(/has not happened/)).toBeTruthy();
  });

  it('tells a screen reader which way the tap goes', async () => {
    await open({ [day(5)]: 'missed', [day(6)]: 'done' });
    expect(screen.getByTestId(`habit-day-${day(5)}`).getAttribute('aria-label'))
      .toMatch(/Check in for this day/);
    expect(screen.getByTestId(`habit-day-${day(6)}`).getAttribute('aria-label'))
      .toMatch(/Take this check-in back/);
  });
});


describe('today, which is the day most likely to be tapped', () => {
  /**
   * The 14th of December. He had done it that day, the square was grey and
   * dead, and the calendar gave him no way to say so. Today is `upcoming`
   * on purpose — a day still running is not yet a failure — and the panel
   * was deciding tappability from the state, so the one day that mattered
   * most fell through the gap between "done" and "missed".
   */
  const month = currentMonth();
  const today = new Date().toISOString().slice(0, 10);

  const open = async (editable) => {
    api.getHabitHistory.mockResolvedValue({
      ...history(), month,
      days: buildDays(month, { [today]: 'upcoming' }, editable),
    });
    api.checkInHabit.mockResolvedValue({});
    render(<HabitDetailPanel habitId={3} onClose={() => {}} />);
    return screen.findByTestId('habit-month');
  };

  it('can be checked in even though it is not yet a miss', async () => {
    await open({ [today]: true });
    fireEvent.click(screen.getByTestId(`habit-day-${today}`));
    await waitFor(() => expect(api.checkInHabit).toHaveBeenCalledWith(3, today));
  });

  it('is not called "Upcoming" to the person standing in it', async () => {
    await open({ [today]: true });
    const cell = screen.getByTestId(`habit-day-${today}`);
    expect(cell.getAttribute('aria-label')).toMatch(/Today, not yet checked in/);
    expect(cell.getAttribute('aria-label')).not.toMatch(/Upcoming/);
  });

  it('is marked out from the empty month ahead of it', async () => {
    await open({ [today]: true });
    // It looked identical to every day after it, which is no help to the
    // one person using this: the one standing in it.
    expect(screen.getByTestId(`habit-day-${today}`).className)
      .toMatch(/ring-signal-self/);
  });

  it('obeys the server, not the colour, when the day is shut', async () => {
    // Same state, server says no — a habit made tomorrow, a day off, a
    // clock the browser disagrees with. The panel does not argue.
    await open({ [today]: false });
    const cell = screen.getByTestId(`habit-day-${today}`);
    expect(cell.disabled).toBe(true);
    fireEvent.click(cell);
    await waitFor(() => expect(api.checkInHabit).not.toHaveBeenCalled());
  });
});

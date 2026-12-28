import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within, cleanup } from '@testing-library/react';
import HabitsPanel from '../components/HabitsPanel';
import { api } from '../utils/api';
import { addDays, dayKey, dayLabel } from '../utils/today';

vi.mock('../utils/api', () => ({
  api: {
    createHabit: vi.fn(),
    updateHabit: vi.fn(),
    deleteHabit: vi.fn(),
    checkInHabit: vi.fn(),
    restHabit: vi.fn(),
    unrestHabit: vi.fn(),
    getHabitHistory: vi.fn(),
    logHabitAmount: vi.fn(),
  },
}));

// The server never sends last_completed without the matching progress, so
// neither does this: a fixture that did would be testing a payload that
// cannot happen, and the panel trusts done_this_period over the date.
const habit = (over = {}) => ({
  done_this_period: over.last_completed ? 1 : 0,
  id: 1,
  name: 'Fifty press-ups',
  description: null,
  cue: null,
  minimum_viable: null,
  frequency: 'daily',
  due_today: true,
  schedule_label: 'every day',
  streak: 0,
  best_streak: 0,
  adherence_done: 0,
  adherence_window: 14,
  last_completed: null,
  focus_minutes: 0,
  target_date: null,
  times_target: 1,
  resting_today: false,
  ...over,
});

const renderPanel = (habits) => {
  const onRefreshHabits = vi.fn().mockResolvedValue(undefined);
  const onRefreshAccount = vi.fn().mockResolvedValue(undefined);
  render(
    <HabitsPanel habits={habits} onRefreshHabits={onRefreshHabits} onRefreshAccount={onRefreshAccount} />,
  );
  return { onRefreshHabits, onRefreshAccount };
};

// The form opens when it is asked for, so these ask for it.
const renderForm = () => {
  const r = renderPanel([]);
  fireEvent.click(screen.getByRole('button', { name: 'New habit' }));
  return r;
};
const pick = (item, name = 'Fifty press-ups') => {
  fireEvent.click(screen.getByRole('button', { name: `More for "${name}"` }));
  fireEvent.click(screen.getByRole('menuitem', { name: item }));
};

beforeEach(() => {
  vi.clearAllMocks();
  api.createHabit.mockResolvedValue({});
  api.updateHabit.mockResolvedValue({});
  api.deleteHabit.mockResolvedValue({});
  api.checkInHabit.mockResolvedValue({ name: 'Fifty press-ups' });
  api.logHabitAmount.mockResolvedValue({ name: 'Four pages', goal: 5, unit: 'pages', amount_this_period: 5 });
});

describe('the honest measure leads', () => {
  // The screen used to show only the consecutive run, plus an "ON FIRE" badge
  // above three — the chain framing this codebase bans, and the reason one
  // blameless missed day reads as total failure.
  // The longest run, both totals of minutes and the last date were on every
  // row every day. They are in the record, one tap away.
  it('says what is asked and the run, and leaves the rest to the record', () => {
    renderPanel([habit({ streak: 2, best_streak: 11, focus_minutes: 500, last_completed: '2026-11-02T08:00:00Z',
      done_this_period: 0 })]);
    expect(screen.getByTestId('habit-card-1').textContent).toBe('Fifty press-ups2 in a rowCheck in');
  });

  // Adherence still decides whether a gap is forgiven; it is just not a
  // figure on every card. On a habit made this morning it read "0 of your
  // last 14" — thirteen of those days being before the habit existed — so
  // the one number meant to be kinder than a chain opened by reporting a
  // fortnight of failure.
  it('does not print a fortnight of adherence on the card', () => {
    renderPanel([habit({ adherence_done: 9, adherence_window: 14 })]);
    expect(screen.queryByText(/of your last/i)).toBeNull();
  });

  it('has no "on fire" badge any more', () => {
    renderPanel([habit({ streak: 9 })]);
    expect(screen.queryByText(/on fire/i)).toBeNull();
  });
});

describe('keeping a habit', () => {
  it('checks in and says so', async () => {
    renderPanel([habit()]);
    fireEvent.click(screen.getByRole('button', { name: /check in/i }));
    await waitFor(() => expect(api.checkInHabit).toHaveBeenCalledWith(1));
    expect(await screen.findByRole('status')).toHaveTextContent('Kept "Fifty press-ups"');
  });

  // Kept habits used to disappear from the screen altogether, so you could
  // see only what you had not done.
  it('still shows what was already kept today', () => {
    renderPanel([habit({ last_completed: new Date().toISOString() })]);
    expect(screen.getByText(/^Kept \(1\)$/)).toBeTruthy();
    expect(screen.getByText('Fifty press-ups')).toBeTruthy();
  });

  it('offers no second check-in for one already kept', () => {
    renderPanel([habit({ last_completed: new Date().toISOString() })]);
    expect(screen.queryByRole('button', { name: /check in/i })).toBeNull();
  });

  it('counts a weekly habit kept three days ago as kept', () => {
    const threeDaysAgo = new Date(Date.now() - 3 * 86400000).toISOString();
    renderPanel([habit({ frequency: 'weekly', last_completed: threeDaysAgo })]);
    expect(screen.getByText(/^Kept \(1\)$/)).toBeTruthy();
  });
});

describe('the delete control', () => {
  it('names the habit it would remove', () => {
    renderPanel([habit()]);
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(false);
    pick('Delete');
    expect(confirmSpy.mock.calls[0][0]).toContain('"Fifty press-ups"');
    confirmSpy.mockRestore();
  });

  it('asks before removing the history with it', async () => {
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(false);
    renderPanel([habit()]);
    pick('Delete');
    expect(confirmSpy).toHaveBeenCalled();
    expect(api.deleteHabit).not.toHaveBeenCalled();
    confirmSpy.mockRestore();
  });
});

describe('the form', () => {
  it('creates with the trigger, which is the point of it', async () => {
    renderForm();
    fireEvent.change(screen.getByLabelText('What is it'), { target: { value: 'Stretch' } });
    fireEvent.change(screen.getByLabelText(/^Trigger/), { target: { value: 'After the kettle' } });
    fireEvent.click(screen.getByRole('button', { name: /start tracking/i }));
    await waitFor(() => expect(api.createHabit).toHaveBeenCalled());
    expect(api.createHabit.mock.calls[0][0]).toMatchObject({
      name: 'Stretch',
      cue: 'After the kettle',
      frequency: 'daily',
    });
  });

  it('says nothing is tracked rather than shouting it in caps', () => {
    renderPanel([]);
    expect(screen.getByText('Nothing tracked yet')).toBeTruthy();
  });
});


describe('the bad-day version', () => {
  // A target repeatedly missed is a target set too high for the days it has
  // to survive. Doing the small version still starts the cue and closes the
  // reward, which is the loop being built.
  it('is shown on the row when there is one', () => {
    renderPanel([habit({ minimum_viable: 'five of them' })]);
    expect(screen.getByText('On a bad day: five of them')).toBeTruthy();
  });

  it('is not invented when there is none', () => {
    renderPanel([habit()]);
    expect(screen.queryByText(/On a bad day/)).toBeNull();
  });

  it('can be set when creating the habit', async () => {
    renderForm();
    fireEvent.change(screen.getByLabelText('What is it'), { target: { value: 'Run' } });
    fireEvent.change(screen.getByLabelText(/^On a bad day/), { target: { value: 'put the shoes on' } });
    fireEvent.click(screen.getByRole('button', { name: /start tracking/i }));
    await waitFor(() => expect(api.createHabit).toHaveBeenCalled());
    expect(api.createHabit.mock.calls[0][0].minimum_viable).toBe('put the shoes on');
  });
});


describe('saying which days a habit is for', () => {
  // "If i choose every week, it's just guess? which day of the week?"
  // It was: nothing in the record knew, so a weekly habit sat in "still to
  // keep" all seven days until ticked once.
  it('offers a day picker once the schedule needs one', () => {
    renderForm();
    expect(screen.queryByRole('button', { name: 'Mon' })).toBeNull();
    fireEvent.change(screen.getByLabelText('How often'), { target: { value: 'weekly' } });
    // A labelled group, not a <label> wrapping seven buttons — inside one,
    // every button reports the same accessible name.
    expect(screen.getByRole('group', { name: 'Which days' })).toBeTruthy();
    for (const d of ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']) {
      expect(screen.getByRole('button', { name: d })).toBeTruthy();
    }
  });

  it('sends the chosen days', async () => {
    renderForm();
    fireEvent.change(screen.getByLabelText('What is it'), { target: { value: 'Gym' } });
    fireEvent.change(screen.getByLabelText('How often'), { target: { value: 'weekly' } });
    fireEvent.click(screen.getByRole('button', { name: 'Mon' }));
    fireEvent.click(screen.getByRole('button', { name: 'Thu' }));
    fireEvent.click(screen.getByRole('button', { name: /start tracking/i }));
    await waitFor(() => expect(api.createHabit).toHaveBeenCalled());
    expect(api.createHabit.mock.calls[0][0].weekdays).toBe('0,3');
  });

  it('asks for a date when the habit is monthly', () => {
    renderForm();
    fireEvent.change(screen.getByLabelText('How often'), { target: { value: 'monthly' } });
    expect(screen.getByLabelText(/^Which date/)).toBeTruthy();
  });

  it('asks for a number of days when the habit is an interval', async () => {
    renderForm();
    fireEvent.change(screen.getByLabelText('What is it'), { target: { value: 'Plants' } });
    fireEvent.change(screen.getByLabelText('How often'), { target: { value: 'interval' } });
    fireEvent.change(screen.getByLabelText(/^Every how many days/), { target: { value: '3' } });
    fireEvent.click(screen.getByRole('button', { name: /start tracking/i }));
    await waitFor(() => expect(api.createHabit).toHaveBeenCalled());
    expect(api.createHabit.mock.calls[0][0].interval_days).toBe(3);
  });

  it('shows the schedule on the row instead of a bare frequency word', () => {
    renderPanel([habit({ frequency: 'weekly', schedule_label: 'every Mon, Thu' })]);
    expect(screen.getByText('every Mon, Thu')).toBeTruthy();
  });

  it('keeps a habit that is not due today out of "still to keep"', () => {
    renderPanel([habit({ due_today: false, schedule_label: 'every Mon, Thu' })]);
    expect(screen.getByText(/^Not due today \(1\)$/)).toBeTruthy();
    expect(screen.getByText('Nothing left to keep today')).toBeTruthy();
    // And is not called kept, which is what the row used to say.
    expect(screen.queryByText(/^kept$/i)).toBeNull();
  });

  it('still shows an unscheduled habit as due, so nothing vanishes', () => {
    renderPanel([habit()]);
    expect(screen.queryByText(/^Not due today/)).toBeNull();
    expect(screen.getByRole('button', { name: /check in/i })).toBeTruthy();
  });
});

describe('Three times a week', () => {
  it('shows how far through the week they are', () => {
    renderPanel([habit({
      frequency: 'weekly', schedule_label: 'once a week',
      times_target: 3, done_this_period: 2,
    })]);
    expect(screen.getByText(/2 of 3 this week/i)).toBeInTheDocument();
  });

  it('says nothing extra for an ordinary habit', () => {
    renderPanel([habit()]);
    expect(screen.queryByText(/of 1 today/i)).not.toBeInTheDocument();
  });

  it('two of three is not a kept week', () => {
    renderPanel([habit({
      frequency: 'weekly', times_target: 3, done_this_period: 2,
    })]);
    expect(screen.getByRole('button', { name: /check in/i })).toBeInTheDocument();
  });

  it('three of three is', () => {
    renderPanel([habit({
      frequency: 'weekly', times_target: 3, done_this_period: 3,
    })]);
    expect(screen.queryByRole('button', { name: /check in/i })).not.toBeInTheDocument();
  });

  it('submits a count and no weekdays, never both', async () => {
    api.createHabit.mockResolvedValue({ name: 'Gym' });
    renderForm();
    fireEvent.change(screen.getByPlaceholderText(/fifty press-ups/i),
      { target: { value: 'Gym' } });
    fireEvent.change(screen.getByLabelText(/how often/i),
      { target: { value: 'weekly' } });
    fireEvent.click(screen.getByRole('button', { name: /n times a week/i }));
    fireEvent.change(screen.getByLabelText(/how many times a week/i),
      { target: { value: '3' } });
    fireEvent.click(screen.getByRole('button', { name: /^start tracking$/i }));

    await waitFor(() => expect(api.createHabit).toHaveBeenCalled());
    const sent = api.createHabit.mock.calls[0][0];
    expect(sent.times_per_period).toBe(3);
    expect(sent.weekdays).toBeNull();
  });

  it('drops days already picked when you change your mind', async () => {
    // The real path to sending both: tick Monday, decide you would rather
    // say "three times", submit. The server returns 400 for that, and
    // rightly — naming the days already says how many.
    api.createHabit.mockResolvedValue({ name: 'Gym' });
    renderForm();
    fireEvent.change(screen.getByPlaceholderText(/fifty press-ups/i),
      { target: { value: 'Gym' } });
    fireEvent.change(screen.getByLabelText(/how often/i),
      { target: { value: 'weekly' } });
    fireEvent.click(screen.getByRole('button', { name: /^mon$/i }));
    fireEvent.click(screen.getByRole('button', { name: /^thu$/i }));
    fireEvent.click(screen.getByRole('button', { name: /n times a week/i }));
    fireEvent.change(screen.getByLabelText(/how many times a week/i),
      { target: { value: '3' } });
    fireEvent.click(screen.getByRole('button', { name: /^start tracking$/i }));

    await waitFor(() => expect(api.createHabit).toHaveBeenCalled());
    const sent = api.createHabit.mock.calls[0][0];
    expect(sent.times_per_period).toBe(3);
    expect(sent.weekdays).toBeNull();
  });

  it('and drops a count already typed when you change back', async () => {
    api.createHabit.mockResolvedValue({ name: 'Gym' });
    renderForm();
    fireEvent.change(screen.getByPlaceholderText(/fifty press-ups/i),
      { target: { value: 'Gym' } });
    fireEvent.change(screen.getByLabelText(/how often/i),
      { target: { value: 'weekly' } });
    fireEvent.click(screen.getByRole('button', { name: /n times a week/i }));
    fireEvent.change(screen.getByLabelText(/how many times a week/i),
      { target: { value: '5' } });
    fireEvent.click(screen.getByRole('button', { name: /certain days/i }));
    fireEvent.click(screen.getByRole('button', { name: /^mon$/i }));
    fireEvent.click(screen.getByRole('button', { name: /^start tracking$/i }));

    await waitFor(() => expect(api.createHabit).toHaveBeenCalled());
    const sent = api.createHabit.mock.calls[0][0];
    expect(sent.weekdays).toBe('0');
    expect(sent.times_per_period).toBeNull();
  });

  it('still submits weekdays and no count in the other mode', async () => {
    api.createHabit.mockResolvedValue({ name: 'Gym' });
    renderForm();
    fireEvent.change(screen.getByPlaceholderText(/fifty press-ups/i),
      { target: { value: 'Gym' } });
    fireEvent.change(screen.getByLabelText(/how often/i),
      { target: { value: 'weekly' } });
    fireEvent.click(screen.getByRole('button', { name: /^mon$/i }));
    fireEvent.click(screen.getByRole('button', { name: /^start tracking$/i }));

    await waitFor(() => expect(api.createHabit).toHaveBeenCalled());
    const sent = api.createHabit.mock.calls[0][0];
    expect(sent.weekdays).toBe('0');
    expect(sent.times_per_period).toBeNull();
  });
});

describe('Resting is not failing', () => {
  it('says so on the row', () => {
    renderPanel([habit({ resting_today: true })]);
    expect(screen.getByText(/resting today/i)).toBeInTheDocument();
  });

  it('never calls it skipping', () => {
    renderPanel([habit({ resting_today: true })]);
    expect(document.body.textContent).not.toMatch(/skip/i);
  });

  it('still offers the check-in, because they may change their mind', () => {
    renderPanel([habit({ resting_today: true })]);
    expect(screen.getByRole('button', { name: /check in/i })).toBeInTheDocument();
  });

  it('takes a rest day', async () => {
    api.restHabit.mockResolvedValue({ resting: true });
    const { onRefreshHabits } = renderPanel([habit({ id: 7 })]);
    pick('Rest today');
    await waitFor(() => expect(api.restHabit).toHaveBeenCalledWith(7, {}));
    await waitFor(() => expect(onRefreshHabits).toHaveBeenCalled());
  });

  it('comes back off one', async () => {
    api.unrestHabit.mockResolvedValue({ was_resting: true });
    renderPanel([habit({ id: 9, resting_today: true })]);
    pick('Back on today');
    await waitFor(() => expect(api.unrestHabit).toHaveBeenCalledWith(9));
  });

  it('reports a failure rather than swallowing it', async () => {
    api.restHabit.mockRejectedValue(new Error('nope'));
    renderPanel([habit({ id: 3 })]);
    pick('Rest today');
    expect(await screen.findByText(/nope/i)).toBeInTheDocument();
  });
});

describe('Focus on this', () => {
  const withFocus = (habits, props = {}) => {
    const onFocusOn = vi.fn();
    const onRefreshHabits = vi.fn().mockResolvedValue(undefined);
    render(
      <HabitsPanel
        habits={habits}
        onRefreshHabits={onRefreshHabits}
        onRefreshAccount={vi.fn().mockResolvedValue(undefined)}
        onFocusOn={onFocusOn}
        {...props}
      />,
    );
    return { onFocusOn, onRefreshHabits };
  };

  it('hands back the habit id', () => {
    const { onFocusOn } = withFocus([habit({ id: 12 })]);
    pick('Focus on it');
    expect(onFocusOn).toHaveBeenCalledWith(12);
  });

  it('is there on a habit that is not due today', () => {
    // Three groups render HabitRow. Missing the prop on one of them would
    // make the button vanish from a whole section, silently.
    withFocus([habit({ due_today: false })]);
    pick('Focus on it');
  });

  it('is there on one already kept today', () => {
    withFocus([habit({ last_completed: new Date().toISOString() })]);
    pick('Focus on it');
  });

  it('is absent when nothing is wired to it', () => {
    renderPanel([habit()]);
    fireEvent.click(screen.getByRole('button', { name: /^more for/i }));
    expect(screen.queryByRole('menuitem', { name: /focus/i })).toBeNull();
  });

  // The calendar chip was made to mean "focus" and stopped meaning anything
  // else. These two say that did not happen here.
  it('did not take over the check-in', async () => {
    api.checkInHabit.mockResolvedValue({ name: 'Fifty press-ups' });
    const { onFocusOn } = withFocus([habit({ id: 12 })]);
    fireEvent.click(screen.getByRole('button', { name: /check in/i }));
    await waitFor(() => expect(api.checkInHabit).toHaveBeenCalledWith(12));
    expect(onFocusOn).not.toHaveBeenCalled();
  });

  it('did not take over the rest day', async () => {
    api.restHabit.mockResolvedValue({ resting: true });
    const { onFocusOn } = withFocus([habit({ id: 12 })]);
    pick('Rest today');
    await waitFor(() => expect(api.restHabit).toHaveBeenCalledWith(12, {}));
    expect(onFocusOn).not.toHaveBeenCalled();
  });
});

describe('Time spent on a habit', () => {
  it('shows what went into it this period', () => {
    renderPanel([habit({ focus_minutes_period: 26, frequency: 'daily' })]);
    expect(screen.getByText('26m today')).toBeInTheDocument();
  });

  it('says it in the habit\'s own period, not always "today"', () => {
    renderPanel([habit({ focus_minutes_period: 45, frequency: 'weekly' })]);
    expect(screen.getByText(/45m this week/)).toBeInTheDocument();
  });

  it('shows nothing when nothing has gone into it yet', () => {
    renderPanel([habit({ focus_minutes_period: 0, focus_minutes: 0 })]);
    expect(screen.queryByText(/m today/)).not.toBeInTheDocument();
  });

  it('keeps the lifetime total in the record, off the row', async () => {
    api.getHabitHistory.mockResolvedValue({
      habit_id: 1, name: 'x', month: '2026-11', days: [{ date: '2026-11-01', state: 'done', count: 1, editable: true }],
      due_so_far: 1, done_this_month: 1, rested_this_month: 0, missed_this_month: 0,
      check_in_rate: 100, total_check_ins: 1, streak: 1, best_streak: 1,
    });
    renderPanel([habit({ focus_minutes: 500, focus_minutes_period: 26 })]);
    expect(screen.queryByText(/500/)).toBeNull();
    fireEvent.click(screen.getByLabelText('Open the record for "Fifty press-ups"'));
    expect(await screen.findByText(/500 minutes of focus/)).toBeInTheDocument();
  });

  it('a period total with no lifetime total still shows', () => {
    renderPanel([habit({ focus_minutes_period: 12, focus_minutes: 0 })]);
    expect(screen.getByText('12m today')).toBeInTheDocument();
    expect(screen.queryByText(/all told/)).not.toBeInTheDocument();
  });
});

// --- the record behind the row (Phase 25 wiring) ---------------------------
// The panel itself is covered in HabitDetailPanel.test.jsx; what is tested
// here is that there is a way to REACH it, and a way back. A component
// nothing renders is just a file.

describe('opening a habit record from its card', () => {
  const history = {
    habit_id: 1, name: 'Fifty press-ups', month: '2026-11',
    days: [{ date: '2026-11-01', state: 'done', count: 1 }],
    due_so_far: 1, done_this_month: 1, rested_this_month: 0,
    missed_this_month: 0, check_in_rate: 100, total_check_ins: 1,
    streak: 1, best_streak: 1,
  };

  it('opens the record for that habit and closes again', async () => {
    api.getHabitHistory.mockResolvedValue(history);
    render(<HabitsPanel habits={[habit()]} onRefreshHabits={vi.fn()} onRefreshAccount={vi.fn()} />);

    fireEvent.click(screen.getByLabelText('Open the record for "Fifty press-ups"'));

    await waitFor(() => expect(api.getHabitHistory).toHaveBeenCalledWith(1, expect.any(String)));
    const close = await screen.findByLabelText(/close/i);
    fireEvent.click(close);
    await waitFor(() => expect(screen.queryByText(/check-in rate/i)).toBeNull());
  });

  it('asks for the record of the habit whose card was clicked', async () => {
    api.getHabitHistory.mockResolvedValue(history);
    const two = [habit(), { ...habit(), id: 2, name: 'Read a page' }];
    render(<HabitsPanel habits={two} onRefreshHabits={vi.fn()} onRefreshAccount={vi.fn()} />);

    fireEvent.click(screen.getByLabelText('Open the record for "Read a page"'));
    await waitFor(() => expect(api.getHabitHistory).toHaveBeenCalledWith(2, expect.any(String)));
  });

  it('is a real button, so the keyboard opens it too', () => {
    renderPanel([habit()]);
    expect(screen.getByLabelText('Open the record for "Fifty press-ups"').tagName).toBe('BUTTON');
  });

  it('opens as a dialog over the page, not a panel below it', async () => {
    // It used to render underneath everything, so the click looked like it
    // had done nothing and the record was only found by scrolling.
    api.getHabitHistory.mockResolvedValue(history);
    render(<HabitsPanel habits={[habit()]} onRefreshHabits={vi.fn()} onRefreshAccount={vi.fn()} />);

    fireEvent.click(screen.getByLabelText('Open the record for "Fifty press-ups"'));
    const dialog = await screen.findByTestId('habit-detail-dialog');
    expect(dialog.getAttribute('role')).toBe('dialog');
    expect(dialog.getAttribute('aria-modal')).toBe('true');
  });

  it('closes on Escape', async () => {
    api.getHabitHistory.mockResolvedValue(history);
    render(<HabitsPanel habits={[habit()]} onRefreshHabits={vi.fn()} onRefreshAccount={vi.fn()} />);

    fireEvent.click(screen.getByLabelText('Open the record for "Fifty press-ups"'));
    await screen.findByTestId('habit-detail-dialog');
    fireEvent.keyDown(window, { key: 'Escape' });
    await waitFor(() => expect(screen.queryByTestId('habit-detail-dialog')).toBeNull());
  });

  it('does not open the record when a control on the card is used', async () => {
    // Checking in, resting or deleting must stop at the button. A delete
    // that also opens a dialog over the thing it just removed is the worst
    // version of this.
    api.getHabitHistory.mockResolvedValue(history);
    api.checkInHabit.mockResolvedValue({});
    render(<HabitsPanel habits={[habit()]} onRefreshHabits={vi.fn()} onRefreshAccount={vi.fn()} />);

    fireEvent.click(screen.getByRole('button', { name: /check in/i }));
    await waitFor(() => expect(api.checkInHabit).toHaveBeenCalled());
    expect(api.getHabitHistory).not.toHaveBeenCalled();
    expect(screen.queryByTestId('habit-detail-dialog')).toBeNull();
  });
});


// --- Phase 24: a habit that counts rather than ticks ------------------
//
// The rule the whole feature rests on: partial progress is real in the
// record and worth nothing in the score. The screen must never say a day
// is kept before the goal is reached, and must still SHOW the partial.

const counting = (over = {}) => habit({
  id: 7,
  name: 'Four pages',
  goal: 5,
  step: 1,
  unit: 'pages',
  entry_mode: 'auto',
  amount_this_period: 0,
  ...over,
});

describe('a habit that counts', () => {
  it('shows how far into the goal it is, short of it', () => {
    renderPanel([counting({ amount_this_period: 2 })]);
    expect(screen.getByTestId('habit-amount-7').textContent).toContain('2 of 5 pages');
  });

  it('does not call a partial day kept', () => {
    renderPanel([counting({ amount_this_period: 4 })]);
    expect(screen.queryByText(/^kept$/i)).toBeNull();
  });

  it('the button says what a tap adds, not "check in"', () => {
    renderPanel([counting()]);
    expect(screen.getByTestId('habit-checkin-7').textContent).toContain('+1');
  });

  it('"all at once" offers the whole goal in one tap', () => {
    renderPanel([counting({ entry_mode: 'all' })]);
    expect(screen.getByTestId('habit-checkin-7').textContent).toContain('+5');
  });

  it('a plain habit still just says Check in', () => {
    renderPanel([habit()]);
    expect(screen.getByTestId('habit-checkin-1').textContent).toMatch(/check in/i);
  });

  it('a tap logs an amount rather than a check-in', async () => {
    renderPanel([counting()]);
    fireEvent.click(screen.getByTestId('habit-checkin-7'));
    await waitFor(() => expect(api.checkInHabit).toHaveBeenCalledWith(7));
  });

  it('a TAP short of the goal does not say kept either', async () => {
    // Found in the browser at three of four pages: the tap goes through
    // check-in, whose reply is identical to the amount path's, and only
    // the message still said "Kept". The one sentence this feature must
    // never produce.
    api.checkInHabit.mockResolvedValue({
      name: 'Four pages', goal: 4, unit: 'pages', amount_this_period: 3,
    });
    renderPanel([counting({ goal: 4, amount_this_period: 2 })]);
    fireEvent.click(screen.getByTestId('habit-checkin-7'));
    expect(await screen.findByText(/3 of 4 pages — 1 to go/)).toBeTruthy();
    expect(screen.queryByText(/Kept/)).toBeNull();
  });

  it('a tap that reaches the goal does say kept', async () => {
    api.checkInHabit.mockResolvedValue({
      name: 'Four pages', goal: 4, unit: 'pages', amount_this_period: 4,
    });
    renderPanel([counting({ goal: 4, amount_this_period: 3 })]);
    fireEvent.click(screen.getByTestId('habit-checkin-7'));
    expect(await screen.findByText(/Kept "Four pages"/)).toBeTruthy();
  });

  it('says where the total stands, not that it is done', async () => {
    api.logHabitAmount.mockResolvedValue({
      name: 'Four pages', goal: 5, unit: 'pages', amount_this_period: 2,
    });
    renderPanel([counting({ entry_mode: 'manual' })]);
    fireEvent.click(screen.getByTestId('habit-checkin-7'));
    fireEvent.change(await screen.findByTestId('habit-amount-input'), { target: { value: '2' } });
    fireEvent.click(screen.getByTestId('habit-amount-save'));
    expect(await screen.findByText(/2 of 5 pages — 3 to go/)).toBeTruthy();
  });

  it('and does say kept once the goal is reached', async () => {
    renderPanel([counting({ entry_mode: 'manual' })]);
    fireEvent.click(screen.getByTestId('habit-checkin-7'));
    fireEvent.change(await screen.findByTestId('habit-amount-input'), { target: { value: '5' } });
    fireEvent.click(screen.getByTestId('habit-amount-save'));
    expect(await screen.findByText(/Kept "Four pages"/)).toBeTruthy();
  });

  it('the box opens on "total is", prefilled, so a wrong number is correctable', async () => {
    renderPanel([counting({ entry_mode: 'manual', amount_this_period: 50 })]);
    fireEvent.click(screen.getByTestId('habit-checkin-7'));
    const input = await screen.findByTestId('habit-amount-input');
    expect(input.value).toBe('50');
    fireEvent.change(input, { target: { value: '5' } });
    fireEvent.click(screen.getByTestId('habit-amount-save'));
    await waitFor(() => expect(api.logHabitAmount).toHaveBeenCalledWith(7, {
      amount: 5, mode: 'set',
    }));
  });

  it('refuses a negative amount before it reaches the server', async () => {
    renderPanel([counting({ entry_mode: 'manual' })]);
    fireEvent.click(screen.getByTestId('habit-checkin-7'));
    fireEvent.change(await screen.findByTestId('habit-amount-input'), { target: { value: '-3' } });
    fireEvent.click(screen.getByTestId('habit-amount-save'));
    expect(await screen.findByTestId('habit-amount-error')).toBeTruthy();
    expect(api.logHabitAmount).not.toHaveBeenCalled();
  });
});

describe('asking for a goal when making one', () => {
  it('is off unless asked for', () => {
    renderForm();
    expect(screen.queryByTestId('habit-goal')).toBeNull();
  });

  it('sends the goal as a set', async () => {
    renderForm();
    fireEvent.change(screen.getByPlaceholderText(/fifty press-ups|read|what/i) || screen.getAllByRole('textbox')[0],
      { target: { value: 'Four pages' } });
    fireEvent.click(screen.getByTestId('habit-counts'));
    fireEvent.change(screen.getByTestId('habit-goal'), { target: { value: '5' } });
    fireEvent.change(screen.getByTestId('habit-unit'), { target: { value: 'pages' } });
    fireEvent.change(screen.getByTestId('habit-step'), { target: { value: '1' } });
    fireEvent.submit(screen.getByTestId('habit-goal').closest('form'));
    await waitFor(() => expect(api.createHabit).toHaveBeenCalled());
    const sent = api.createHabit.mock.calls[0][0];
    expect(sent.goal).toBe(5);
    expect(sent.unit).toBe('pages');
    expect(sent.step).toBe(1);
    expect(sent.entry_mode).toBe('auto');
  });

  it('sends no goal fields at all when it is left off', async () => {
    renderForm();
    fireEvent.change(screen.getAllByRole('textbox')[0], { target: { value: 'Plain' } });
    fireEvent.submit(screen.getAllByRole('textbox')[0].closest('form'));
    await waitFor(() => expect(api.createHabit).toHaveBeenCalled());
    const sent = api.createHabit.mock.calls[0][0];
    expect('goal' in sent).toBe(false);
    expect('unit' in sent).toBe(false);
  });
});

describe('a habit that has reached its end date', () => {
  it('is grouped as finished, not as still to keep', () => {
    // An end date that is only displayed is a promise the app does not keep:
    // the habit went on demanding its day forever while the label above it
    // still said "until" a date in the past.
    render(<HabitsPanel habits={[habit({ id: 9, name: 'Until the exam',
                                         is_over: true, due_today: false })]}
                        onRefreshHabits={() => {}} />);
    expect(screen.getByTestId('habits-finished')).toHaveTextContent('Finished (1)');
    expect(screen.getByText('Nothing left to keep today')).toBeInTheDocument();
  });

  it('is not counted among the habits being tracked', () => {
    render(<HabitsPanel habits={[
      habit({ id: 9, name: 'Over', is_over: true, due_today: false }),
      habit({ id: 10, name: 'Live' }),
    ]} onRefreshHabits={() => {}} />);
    expect(screen.getByText('still to keep').textContent).toMatch(/^1 /);
  });

  it('appears once, not in a live group as well', () => {
    // Taken out of the live groups, not merely added to a new one: it was
    // landing in "not due today" too, which reads as back tomorrow.
    render(<HabitsPanel habits={[habit({ id: 9, name: 'Until the exam',
                                        is_over: true, due_today: false })]}
                        onRefreshHabits={() => {}} />);
    expect(screen.getAllByText('Until the exam')).toHaveLength(1);
    expect(screen.queryByText(/Not due today/i)).not.toBeInTheDocument();
  });

  it('says plainly that nothing was taken away', () => {
    render(<HabitsPanel habits={[habit({ id: 9, is_over: true, due_today: false })]}
                        onRefreshHabits={() => {}} />);
    expect(screen.getByTestId('habits-finished'))
      .toHaveTextContent(/everything they earned is kept/i);
  });

  it('leaves a habit with no end date alone', () => {
    render(<HabitsPanel habits={[habit({ id: 9 })]} onRefreshHabits={() => {}} />);
    expect(screen.queryByTestId('habits-finished')).not.toBeInTheDocument();
  });
});

// Every choice made when a habit was created could only be unmade by
// deleting it — and a habit linked to a book cannot be deleted without
// unlinking first, so the run went with it. The server could always change
// any of this; the website only ever sent the end date.
describe('changing a habit you already keep', () => {
  // The "New ritual" form on the same page asks the same questions, so
  // every query below is scoped to the dialog rather than the document.
  const open = (over = {}) => {
    const r = renderPanel([habit(over)]);
    pick('Edit');
    return { ...r, dialog: screen.getByTestId('habit-edit-dialog') };
  };

  it('opens on the values the habit already has', () => {
    const { dialog } = open({ cue: 'After I wake', minimum_viable: 'Ten',
      frequency: 'interval', interval_days: 3, description: 'Shoulders' });
    expect(within(dialog).getByLabelText('Habit name')).toHaveValue('Fifty press-ups');
    expect(within(dialog).getByLabelText(/trigger/i)).toHaveValue('After I wake');
    expect(within(dialog).getByLabelText(/on a bad day/i)).toHaveValue('Ten');
    expect(within(dialog).getByLabelText(/how often/i)).toHaveValue('interval');
    expect(within(dialog).getByLabelText(/every how many days/i)).toHaveValue(3);
    expect(within(dialog).getByLabelText(/notes/i)).toHaveValue('Shoulders');
  });

  it('opens a counting habit on its own counting choices', () => {
    const { dialog } = open({ goal: 19, unit: 'pages', step: 1, entry_mode: 'manual' });
    expect(screen.getByTestId('habit-edit-goal')).toHaveValue(19);
    expect(screen.getByTestId('habit-edit-unit')).toHaveValue('pages');
    expect(within(dialog).getByRole('button', { name: 'Type it' }))
      .toHaveAttribute('aria-pressed', 'true');
  });

  it('saves the change and refreshes', async () => {
    const { onRefreshHabits } = open({ goal: 19, unit: 'pages', step: 19 });
    fireEvent.change(screen.getByTestId('habit-edit-step'), { target: { value: '1' } });
    fireEvent.click(screen.getByTestId('habit-edit-save'));

    await waitFor(() => expect(api.updateHabit).toHaveBeenCalled());
    const [id, body] = api.updateHabit.mock.calls[0];
    expect(id).toBe(1);
    expect(body.step).toBe(1);
    expect(body.goal).toBe(19);
    await waitFor(() => expect(onRefreshHabits).toHaveBeenCalled());
  });

  // Every Optional on the server means "leave this alone", so a field the
  // person emptied has to travel as the value that clears it. Sending null
  // would quietly do nothing and the trigger would still be there.
  it('sends the empty string for a trigger that was cleared', async () => {
    const { dialog } = open({ cue: 'After I wake' });
    fireEvent.change(within(dialog).getByLabelText(/trigger/i), { target: { value: '' } });
    fireEvent.click(screen.getByTestId('habit-edit-save'));

    await waitFor(() => expect(api.updateHabit).toHaveBeenCalled());
    expect(api.updateHabit.mock.calls[0][1].cue).toBe('');
  });

  it('sends zero to turn a counting habit back into a tick', async () => {
    open({ goal: 19, unit: 'pages', step: 1 });
    fireEvent.click(screen.getByTestId('habit-edit-counts'));
    fireEvent.click(screen.getByTestId('habit-edit-save'));

    await waitFor(() => expect(api.updateHabit).toHaveBeenCalled());
    expect(api.updateHabit.mock.calls[0][1].goal).toBe(0);
  });

  // Switching away from "N times a week" must clear the number, or the
  // server keeps the old one and refuses both answers at once.
  it('clears the number of times when days are chosen instead', async () => {
    const { dialog } = open({ frequency: 'weekly', times_per_period: 3 });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Certain days' }));
    fireEvent.click(within(dialog).getByRole('button', { name: 'Mon' }));
    fireEvent.click(screen.getByTestId('habit-edit-save'));

    await waitFor(() => expect(api.updateHabit).toHaveBeenCalled());
    const body = api.updateHabit.mock.calls[0][1];
    expect(body.weekdays).toBe('0');
    expect(body.times_per_period).toBe(1);
  });

  // Two different promises, and the form must open on the one that was
  // made. A habit kept three times a week opening on "certain days" shows
  // the wrong question, with no days ticked under it.
  it('opens a weekly habit on the promise it actually made', () => {
    const times = open({ frequency: 'weekly', times_per_period: 3 }).dialog;
    expect(within(times).getByRole('button', { name: 'N times a week' }))
      .toHaveAttribute('aria-pressed', 'true');
    expect(within(times).getByLabelText(/how many times a week/i)).toHaveValue(3);
    cleanup();

    const days = open({ frequency: 'weekly', weekdays: '0,3' }).dialog;
    expect(within(days).getByRole('button', { name: 'Certain days' }))
      .toHaveAttribute('aria-pressed', 'true');
    expect(within(days).getByRole('button', { name: 'Mon' }))
      .toHaveAttribute('aria-pressed', 'true');
    expect(within(days).getByRole('button', { name: 'Thu' }))
      .toHaveAttribute('aria-pressed', 'true');
    expect(within(days).getByRole('button', { name: 'Tue' }))
      .toHaveAttribute('aria-pressed', 'false');
  });

  // "".split(',') is [""], and Number("") is 0, so a weekly habit with no
  // chosen days opened with Monday already ticked — and saving it would
  // have quietly committed a day the person never picked.
  it('opens a weekly habit with no chosen days with none ticked', () => {
    const { dialog } = open({ frequency: 'weekly', weekdays: null });
    for (const day of ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']) {
      expect(within(dialog).getByRole('button', { name: day }))
        .toHaveAttribute('aria-pressed', 'false');
    }
  });

  it('clears the days when a number of times is chosen instead', async () => {
    const { dialog } = open({ frequency: 'weekly', weekdays: '0,3' });
    fireEvent.click(within(dialog).getByRole('button', { name: 'N times a week' }));
    fireEvent.click(screen.getByTestId('habit-edit-save'));

    await waitFor(() => expect(api.updateHabit).toHaveBeenCalled());
    expect(api.updateHabit.mock.calls[0][1].weekdays).toBe('');
  });

  // The server refuses to change the unit of a habit that is working
  // through a book. Offering the choice anyway would be a form that lies.
  it('will not let a linked habit stop counting what the book counts', () => {
    open({ goal: 19, unit: 'pages', step: 1, working_through: 'Nightfall' });
    expect(screen.queryByTestId('habit-edit-counts')).toBeNull();
    expect(screen.queryByTestId('habit-edit-unit')).toBeNull();
    expect(screen.getByTestId('habit-edit-unit-fixed')).toHaveTextContent('pages');
    expect(screen.getByTestId('habit-edit-dialog')).toHaveTextContent(/Nightfall/);
  });

  it('shows the server sentence when it refuses', async () => {
    const refusal = "'Read' is working through 'Nightfall', which is counted in pages.";
    api.updateHabit.mockRejectedValue(new Error(refusal));
    open();
    fireEvent.click(screen.getByTestId('habit-edit-save'));
    expect(await screen.findByTestId('habit-edit-error')).toHaveTextContent(refusal);
  });

  it('says plainly that a new goal does not rewrite the past', () => {
    open({ goal: 19, unit: 'pages' });
    expect(screen.getByTestId('habit-edit-dialog'))
      .toHaveTextContent(/keep what they earned/i);
  });
});

describe('an end date', () => {
  const open = (over) => { const r = renderPanel([habit(over)]); pick('Edit'); return r; };

  it('is set from the edit form', async () => {
    open();
    fireEvent.click(screen.getByRole('button', { name: 'On a date' }));
    fireEvent.change(screen.getByLabelText('End date'), { target: { value: '2027-03-01' } });
    fireEvent.click(screen.getByTestId('habit-edit-save'));
    await waitFor(() => expect(api.updateHabit.mock.calls[0][1].target_date).toBe('2027-03-01'));
  });

  // Taking it off used to be read as "leave it alone", so a date could
  // never be removed.
  it('is taken off by choosing no end, and left alone otherwise', async () => {
    open({ target_date: '2027-03-01T00:00:00Z' });
    fireEvent.click(screen.getByTestId('habit-edit-save'));
    await waitFor(() => expect(api.updateHabit).toHaveBeenCalledTimes(1));
    expect(api.updateHabit.mock.calls[0][1]).not.toHaveProperty('target_date');
    await waitFor(() => expect(screen.queryByTestId('habit-edit-dialog')).toBeNull());

    pick('Edit');
    fireEvent.click(screen.getByRole('button', { name: 'No end' }));
    fireEvent.click(screen.getByTestId('habit-edit-save'));
    await waitFor(() => expect(api.updateHabit).toHaveBeenCalledTimes(2));
    expect(api.updateHabit.mock.calls[1][1].target_date).toBeNull();
  });

  const inDays = (n) => dayKey(addDays(new Date(), n));
  const make = () => fireEvent.click(screen.getByRole('button', { name: 'Start tracking' }));

  it('can be given as a number of days when making one, today being day 1', async () => {
    renderForm();
    fireEvent.change(screen.getByLabelText('Habit name'), { target: { value: 'Read' } });
    fireEvent.click(screen.getByRole('button', { name: 'For days' }));
    fireEvent.change(screen.getByLabelText('For how many days'), { target: { value: '15' } });
    expect(screen.getByTestId('habit-end-hint')).toHaveTextContent(`Last day: ${dayLabel(inDays(14))}`);
    make();
    await waitFor(() => expect(api.createHabit.mock.calls[0][0].target_date).toBe(inDays(14)));
  });

  it('can be a date when making one, and is not sent when there is none', async () => {
    renderForm();
    fireEvent.change(screen.getByLabelText('Habit name'), { target: { value: 'Read' } });
    fireEvent.click(screen.getByRole('button', { name: 'On a date' }));
    fireEvent.change(screen.getByLabelText('End date'), { target: { value: inDays(3) } });
    make();
    await waitFor(() => expect(api.createHabit.mock.calls[0][0].target_date).toBe(inDays(3)));
    cleanup();

    renderForm();
    fireEvent.change(screen.getByLabelText('Habit name'), { target: { value: 'Read' } });
    make();
    await waitFor(() => expect(api.createHabit).toHaveBeenCalledTimes(2));
    expect(api.createHabit.mock.calls[1][0]).not.toHaveProperty('target_date');
  });

  // Saving "for ___ days" as "for ever" would drop what they had just asked.
  it('will not save a number of days that is not one', () => {
    renderForm();
    fireEvent.change(screen.getByLabelText('Habit name'), { target: { value: 'Read' } });
    fireEvent.click(screen.getByRole('button', { name: 'For days' }));
    for (const bad of ['', '0', '-3', '1.5']) {
      fireEvent.change(screen.getByLabelText('For how many days'), { target: { value: bad } });
      expect(screen.getByRole('button', { name: 'Start tracking' })).toBeDisabled();
    }
  });

  it('can be extended by a number of days from the edit form', async () => {
    open({ target_date: '2027-03-01T00:00:00Z' });
    fireEvent.click(screen.getByRole('button', { name: 'For days' }));
    fireEvent.change(screen.getByLabelText('For how many days'), { target: { value: '1' } });
    fireEvent.click(screen.getByTestId('habit-edit-save'));
    await waitFor(() => expect(api.updateHabit.mock.calls[0][1].target_date).toBe(inDays(0)));
  });
});

describe('making one', () => {
  it('closes and says so', async () => {
    const { onRefreshHabits } = renderForm();
    fireEvent.change(screen.getByLabelText('What is it'), { target: { value: 'Stretch' } });
    fireEvent.click(screen.getByRole('button', { name: /start tracking/i }));
    expect(await screen.findByRole('status')).toHaveTextContent('Tracking "Stretch"');
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(onRefreshHabits).toHaveBeenCalled();
  });

  it('keeps what was typed when it does not save', async () => {
    api.createHabit.mockRejectedValue(new Error('No signal'));
    renderForm();
    fireEvent.change(screen.getByLabelText('What is it'), { target: { value: 'Stretch' } });
    fireEvent.click(screen.getByRole('button', { name: /start tracking/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent('No signal');
    expect(screen.getByLabelText('What is it')).toHaveValue('Stretch');
  });

  it('opens straight away when home asked for a new one', () => {
    render(<HabitsPanel habits={[]} openHabit={{ id: 'new', at: 1 }} onRefreshHabits={vi.fn()} onRefreshAccount={vi.fn()} />);
    expect(screen.getByRole('dialog', { name: 'New habit' })).toBeTruthy();
  });
});

describe('correcting a number on a weekly goal', () => {
  it('opens on what today holds, not on the week', async () => {
    renderPanel([habit({
      frequency: 'weekly', goal: 20, unit: 'pages', entry_mode: 'manual',
      amount_this_period: 7, amount_today: 2,
    })]);
    pick('Type an amount');
    expect(screen.getByTestId('habit-amount-input').value).toBe('2');
    expect(screen.getByTestId('habit-amount-dialog')).toHaveTextContent('7 of 20 pages so far');
    expect(screen.getByTestId('habit-amount-dialog')).toHaveTextContent(/just for today/i);
  });
});

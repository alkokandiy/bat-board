import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, act } from '@testing-library/react';
import App from '../App';
import { api } from '../utils/api';

vi.mock('../utils/api', () => ({
  api: {
    getAccount: vi.fn(),
    getMissions: vi.fn(),
    getHabits: vi.fn(),
    getLogs: vi.fn(),
    refreshToken: vi.fn(),
    logout: vi.fn(),
    register: vi.fn(),
    login: vi.fn(),
    startFocusSession: vi.fn(),
    endFocusSession: vi.fn(),
    getFinanceSettings: vi.fn(),
    getSuggestedFocusMinutes: vi.fn(),
    getActiveFocusSession: vi.fn(),
    // The Focus page draws the day's strip below the timer, so reaching it
    // calls this. Mocked here rather than made optional in the component:
    // a strip that quietly tolerates a missing API is one that shows an
    // empty day when the request is actually broken.
    getFocusDay: vi.fn(),
  },
}));

const goToFocusView = async () => {
  await act(async () => {
    fireEvent.click(screen.getAllByRole('button', { name: /focus/i })[0]);
  });
};

// Reaching zero no longer ends a session — the clock keeps counting past
// the bell and finishing is a deliberate act.
const clickFinish = async () => {
  await act(async () => {
    fireEvent.click(screen.getByTitle(/end this session and log the time/i));
  });
};

const clickFinishWithOvertime = async () => {
  await act(async () => {
    fireEvent.click(screen.getByTitle(/count the time worked after the bell/i));
  });
};

const clickEnterFocus = async () => {
  await act(async () => {
    fireEvent.click(screen.getByText('ENTER FOCUS'));
  });
};

const setSessionLength = async (minutes) => {
  await act(async () => {
    fireEvent.change(screen.getByRole('spinbutton'), { target: { value: String(minutes) } });
  });
};

describe('App focus session state machine', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.clearAllMocks();
    localStorage.clear();
    localStorage.setItem('bat_access_token', 'test-token');
    api.getAccount.mockResolvedValue({ username: 'tester', points: 0, bat_level: 'Bronze' });
    api.getMissions.mockResolvedValue([]);
    api.getHabits.mockResolvedValue([]);
    api.getLogs.mockResolvedValue([]);
    api.refreshToken.mockResolvedValue({});
    api.startFocusSession.mockResolvedValue({ id: 101 });
    api.endFocusSession.mockResolvedValue({});
    api.getSuggestedFocusMinutes.mockResolvedValue({ minutes: 30, basis: 'default', sessions: 0 });
    api.getActiveFocusSession.mockResolvedValue({ active: false });
    api.getFinanceSettings.mockResolvedValue({ finance_enabled: false, main_currency: null, period_start_day: 1 });
    api.getFocusDay.mockResolvedValue({
      date: '2026-11-20', now_minute: null, total_minutes: 0, sessions: [],
    });
  });

  afterEach(() => {
    vi.useRealTimers();
    document.body.innerHTML = '';
  });

  it('persists exactly one session, with the full configured duration', async () => {
    render(<App />);
    await act(async () => {});
    await goToFocusView();
    await clickEnterFocus();
    expect(api.startFocusSession).toHaveBeenCalledTimes(1);

    await act(async () => {
      vi.advanceTimersByTime(25 * 60 * 1000);
    });
    // The bell has gone and nothing has been logged: the session is still
    // open, which is the whole point.
    expect(api.endFocusSession).not.toHaveBeenCalled();

    await clickFinish();
    expect(api.startFocusSession).toHaveBeenCalledTimes(1);
    expect(api.endFocusSession).toHaveBeenCalledTimes(1);
    expect(api.endFocusSession).toHaveBeenCalledWith(101, { duration_minutes: 25 });
  });

  it('keeps a single backend row across pause/resume cycles', async () => {
    render(<App />);
    await act(async () => {});
    await goToFocusView();
    await clickEnterFocus();
    expect(api.startFocusSession).toHaveBeenCalledTimes(1);

    for (let i = 0; i < 3; i++) {
      await act(async () => {
        fireEvent.click(screen.getByText('PAUSE'));
      });
      await act(async () => {
        fireEvent.click(screen.getByText('RESUME'));
      });
    }

    expect(api.startFocusSession).toHaveBeenCalledTimes(1);
    expect(api.endFocusSession).not.toHaveBeenCalled();
  });

  it('records the actual elapsed wall-clock time for a short 5-minute session', async () => {
    render(<App />);
    await act(async () => {});
    await goToFocusView();
    await setSessionLength(5);
    await clickEnterFocus();
    expect(api.startFocusSession).toHaveBeenCalledTimes(1);

    await act(async () => {
      vi.advanceTimersByTime(5 * 60 * 1000);
    });
    await clickFinish();

    expect(api.endFocusSession).toHaveBeenCalledTimes(1);
    expect(api.endFocusSession).toHaveBeenCalledWith(101, { duration_minutes: 5 });
  });

  it('does not credit time spent paused', async () => {
    render(<App />);
    await act(async () => {});
    await goToFocusView();
    await clickEnterFocus();

    await act(async () => {
      vi.advanceTimersByTime(10 * 60 * 1000);
    });
    await act(async () => {
      fireEvent.click(screen.getByText('PAUSE'));
    });
    await act(async () => {
      vi.advanceTimersByTime(60 * 60 * 1000); // an hour away from the desk
    });
    await act(async () => {
      fireEvent.click(screen.getByText('RESUME'));
    });
    await act(async () => {
      vi.advanceTimersByTime(15 * 60 * 1000);
    });
    await clickFinish();

    expect(api.endFocusSession).toHaveBeenCalledTimes(1);
    expect(api.endFocusSession).toHaveBeenCalledWith(101, { duration_minutes: 25 });
  });

  it('records the selected timer mode when the session starts', async () => {
    render(<App />);
    await act(async () => {});
    await goToFocusView();
    await act(async () => {
      fireEvent.click(screen.getAllByTitle('Bat-Signal')[0]);
    });
    await clickEnterFocus();

    expect(api.startFocusSession).toHaveBeenCalledTimes(1);
    expect(api.startFocusSession).toHaveBeenCalledWith({ mode: 'signal' });
  });

  it('defaults to normal and keeps the mode recorded at start when switching mid-session', async () => {
    render(<App />);
    await act(async () => {});
    await goToFocusView();
    await clickEnterFocus();
    expect(api.startFocusSession).toHaveBeenCalledWith({ mode: 'normal' });

    await act(async () => {
      fireEvent.click(screen.getAllByTitle('Batmobile')[0]);
    });
    await act(async () => {
      vi.advanceTimersByTime(5 * 60 * 1000);
    });
    // The session was started once, with the mode at start; nothing re-sends it.
    expect(api.startFocusSession).toHaveBeenCalledTimes(1);
    expect(api.endFocusSession).not.toHaveBeenCalledWith(101, expect.objectContaining({ mode: expect.anything() }));
  });

  it('keeps the chosen mode when entering focus mode (the timer remounts)', async () => {
    render(<App />);
    await act(async () => {});
    await goToFocusView();
    await act(async () => {
      fireEvent.click(screen.getAllByTitle('Flip Clock')[0]);
    });
    await clickEnterFocus();
    // Focus mode renders a fresh timer; the mode button state must carry over.
    await act(async () => {
      fireEvent.click(screen.getByText('PAUSE'));
    });
    expect(api.startFocusSession).toHaveBeenCalledWith({ mode: 'flip' });
  });
});


describe('Focus on this, from the mission list', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.clearAllMocks();
    localStorage.clear();
    localStorage.setItem('bat_access_token', 'test-token');
    api.getAccount.mockResolvedValue({ username: 'tester', points: 0, bat_level: 'Bronze' });
    api.getMissions.mockResolvedValue([
      { id: 9, title: 'Pay the invoice', priority: 'high', status: 'pending',
        is_pinned: false, is_dismissed: false, focus_minutes: 0 },
    ]);
    api.getHabits.mockResolvedValue([]);
    api.getLogs.mockResolvedValue([]);
    api.refreshToken.mockResolvedValue({});
    api.startFocusSession.mockResolvedValue({ id: 101 });
    api.endFocusSession.mockResolvedValue({});
    api.getSuggestedFocusMinutes.mockResolvedValue({ minutes: 30, basis: 'default', sessions: 0 });
    api.getActiveFocusSession.mockResolvedValue({ active: false });
    api.getFinanceSettings.mockResolvedValue({ finance_enabled: false, main_currency: null, period_start_day: 1 });
    api.getFocusDay.mockResolvedValue({
      date: '2026-11-20', now_minute: null, total_minutes: 0, sessions: [],
    });
  });

  afterEach(() => {
    vi.useRealTimers();
    document.body.innerHTML = '';
  });

  const goToMissions = async () => {
    await act(async () => {
      fireEvent.click(screen.getAllByRole('button', { name: /missions/i })[0]);
    });
  };

  it('lands on the timer with that mission already the target', async () => {
    // The whole point: choosing what to work on and starting to work on it
    // were two screens apart, and the gap is where the intention went.
    render(<App />);
    await act(async () => {});
    await goToMissions();

    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /focus on "pay the invoice"/i }));
    });

    // The focus screen, and the target already chosen.
    expect(screen.getByRole('button', { name: /focus target/i }))
      .toHaveTextContent('Pay the invoice');
  });

  it('replaces a habit target rather than holding both', async () => {
    // "One target per session — a mission or a habit" is stated on the
    // screen. Setting the mission without clearing the habit would send
    // both ids and quietly break that promise.
    api.getHabits.mockResolvedValue([
      { id: 3, name: 'Fifty press-ups', frequency: 'daily', streak: 0,
        best_streak: 0, due_today: true, times_target: 1, done_this_period: 0 },
    ]);
    render(<App />);
    await act(async () => {});
    await act(async () => {
      fireEvent.click(screen.getAllByRole('button', { name: /focus/i })[0]);
    });

    // Choose the habit as the target first.
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /focus target/i }));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole('option', { name: /fifty press-ups/i }));
    });
    expect(screen.getByRole('button', { name: /focus target/i }))
      .toHaveTextContent('Fifty press-ups');

    // Now pick a mission from the list instead.
    await goToMissions();
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /focus on "pay the invoice"/i }));
    });
    await act(async () => {
      fireEvent.click(screen.getByText('ENTER FOCUS'));
    });

    const sent = api.startFocusSession.mock.calls[0][0];
    expect(sent.mission_id).toBe(9);
    expect(sent.habit_id).toBeUndefined();
  });

  it('starts the session against that mission', async () => {
    render(<App />);
    await act(async () => {});
    await goToMissions();
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /focus on "pay the invoice"/i }));
    });
    await act(async () => {
      fireEvent.click(screen.getByText('ENTER FOCUS'));
    });
    expect(api.startFocusSession).toHaveBeenCalledWith(
      expect.objectContaining({ mission_id: 9 }),
    );
  });

});

describe('Focus on this, from the habit list', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.clearAllMocks();
    localStorage.clear();
    localStorage.setItem('bat_access_token', 'test-token');
    api.getAccount.mockResolvedValue({ username: 'tester', points: 0, bat_level: 'Bronze' });
    api.getMissions.mockResolvedValue([
      { id: 9, title: 'Pay the invoice', priority: 'high', status: 'pending',
        is_pinned: false, is_dismissed: false, focus_minutes: 0 },
    ]);
    api.getHabits.mockResolvedValue([
      { id: 3, name: 'Fifty press-ups', frequency: 'daily', streak: 0, best_streak: 0,
        due_today: true, times_target: 1, done_this_period: 0, resting_today: false,
        adherence_done: 0, adherence_window: 14, focus_minutes: 0 },
    ]);
    api.getLogs.mockResolvedValue([]);
    api.refreshToken.mockResolvedValue({});
    api.startFocusSession.mockResolvedValue({ id: 101 });
    api.endFocusSession.mockResolvedValue({});
    api.getSuggestedFocusMinutes.mockResolvedValue({ minutes: 30, basis: 'default', sessions: 0 });
    api.getActiveFocusSession.mockResolvedValue({ active: false });
    api.getFinanceSettings.mockResolvedValue({ finance_enabled: false, main_currency: null, period_start_day: 1 });
    api.getFocusDay.mockResolvedValue({
      date: '2026-11-20', now_minute: null, total_minutes: 0, sessions: [],
    });
  });

  afterEach(() => {
    vi.useRealTimers();
    document.body.innerHTML = '';
  });

  const goTo = async (name) => {
    await act(async () => {
      fireEvent.click(screen.getAllByRole('button', { name })[0]);
    });
  };

  it('lands on the timer with that habit already the target', async () => {
    render(<App />);
    await act(async () => {});
    await goTo(/habits/i);
    fireEvent.click(screen.getByRole('button', { name: 'More for "Fifty press-ups"' }));
    await act(async () => {
      fireEvent.click(screen.getByRole('menuitem', { name: 'Focus on it' }));
    });
    expect(screen.getByRole('button', { name: /focus target/i }))
      .toHaveTextContent('Fifty press-ups');
  });

  it('starts the session against that habit', async () => {
    render(<App />);
    await act(async () => {});
    await goTo(/habits/i);
    fireEvent.click(screen.getByRole('button', { name: 'More for "Fifty press-ups"' }));
    await act(async () => {
      fireEvent.click(screen.getByRole('menuitem', { name: 'Focus on it' }));
    });
    await act(async () => {
      fireEvent.click(screen.getByText('ENTER FOCUS'));
    });
    const sent = api.startFocusSession.mock.calls[0][0];
    expect(sent.habit_id).toBe(3);
    expect(sent.mission_id).toBeUndefined();
  });

  it('replaces a mission target rather than holding both', async () => {
    // The mirror of the mission case. "One target per session" has to hold
    // whichever direction you switch.
    render(<App />);
    await act(async () => {});
    await goTo(/missions/i);
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /focus on "pay the invoice"/i }));
    });
    await goTo(/habits/i);
    fireEvent.click(screen.getByRole('button', { name: 'More for "Fifty press-ups"' }));
    await act(async () => {
      fireEvent.click(screen.getByRole('menuitem', { name: 'Focus on it' }));
    });
    await act(async () => {
      fireEvent.click(screen.getByText('ENTER FOCUS'));
    });
    const sent = api.startFocusSession.mock.calls[0][0];
    expect(sent.habit_id).toBe(3);
    expect(sent.mission_id).toBeUndefined();
  });
});

describe('Picking the clock back up after a reload or a re-login', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.clearAllMocks();
    localStorage.clear();
    localStorage.setItem('bat_access_token', 'test-token');
    api.getAccount.mockResolvedValue({ username: 'tester', points: 0, bat_level: 'Bronze' });
    api.getMissions.mockResolvedValue([
      { id: 9, title: 'Pay the invoice', priority: 'high', status: 'pending',
        is_pinned: false, is_dismissed: false, focus_minutes: 0 },
    ]);
    api.getHabits.mockResolvedValue([]);
    api.getLogs.mockResolvedValue([]);
    api.refreshToken.mockResolvedValue({});
    api.startFocusSession.mockResolvedValue({ id: 101 });
    api.endFocusSession.mockResolvedValue({});
    api.getSuggestedFocusMinutes.mockResolvedValue({ minutes: 30, basis: 'default', sessions: 0 });
    api.getActiveFocusSession.mockResolvedValue({ active: false });
    api.getFinanceSettings.mockResolvedValue({ finance_enabled: false, main_currency: null, period_start_day: 1 });
    api.getFocusDay.mockResolvedValue({
      date: '2026-11-20', now_minute: null, total_minutes: 0, sessions: [],
    });
  });

  afterEach(() => {
    vi.useRealTimers();
    document.body.innerHTML = '';
  });

  const running = (over = {}) => ({
    active: true, id: 77, planned_minutes: 25,
    elapsed_seconds: 360, remaining_seconds: 25 * 60 - 360,
    mission_id: null, habit_id: null, mode: 'normal', ...over,
  });

  it('comes back with the time that is actually left', async () => {
    api.getActiveFocusSession.mockResolvedValue(running());
    render(<App />);
    await act(async () => {});
    await goToFocusView();
    // 25 minutes planned, six gone: nineteen left, not twenty-five.
    // getAllBy: the big digits and the REMAINING line both say it.
    expect(screen.getAllByText(/19:00/).length).toBeGreaterThan(0);
    expect(screen.queryByText(/25:00/)).toBeNull();
  });

  it('does NOT start counting on its own', async () => {
    // The first version of this set the clock running on restore, so merely
    // opening the board started a countdown nobody had pressed anything to
    // begin — on a row usually left open by the very bug being fixed.
    api.getActiveFocusSession.mockResolvedValue(running());
    render(<App />);
    await act(async () => {});
    await goToFocusView();
    await act(async () => { vi.advanceTimersByTime(30 * 1000); });
    expect(screen.getAllByText(/19:00/).length).toBeGreaterThan(0);
    expect(screen.queryByText(/18:30/)).toBeNull();
  });

  it('says a session was left running, rather than just sitting there', async () => {
    api.getActiveFocusSession.mockResolvedValue(running());
    render(<App />);
    await act(async () => {});
    await goToFocusView();
    expect(screen.getByText(/session was left running/i)).toBeTruthy();
    expect(screen.getByText(/19 min left/i)).toBeTruthy();
  });

  it('ignores a timed session whose clock already ran out', async () => {
    // That is a row waiting for the cron tick to close and credit, not
    // something to pick up: resuming it shows a dead timer at 00:00.
    api.getActiveFocusSession.mockResolvedValue(
      running({ elapsed_seconds: 40 * 60, remaining_seconds: 0 }));
    render(<App />);
    await act(async () => {});
    await goToFocusView();
    expect(screen.queryByText(/session was left running/i)).toBeNull();
    // The default session length, not a second literal of its own: the
    // clock and the length are one number, and this test asserted the bug
    // that let them be two.
    expect(screen.getAllByText(/30:00/).length).toBeGreaterThan(0);
  });

  it('restores the length too, so the progress bar is not frozen', async () => {
    // The bar is drawn from timeLeft over length. Restoring one without the
    // other left it stuck at full while the digits counted down — which is
    // exactly what a re-login looked like.
    api.getActiveFocusSession.mockResolvedValue(running());
    render(<App />);
    await act(async () => {});
    await goToFocusView();
    expect(screen.getByRole('spinbutton').value).toBe('25');
    expect(screen.getByText(/24% · 19:00 REMAINING/i)).toBeTruthy();
  });

  it('remembers what the session was on', async () => {
    api.getActiveFocusSession.mockResolvedValue(running({ mission_id: 9 }));
    render(<App />);
    await act(async () => {});
    await goToFocusView();
    expect(screen.getByRole('button', { name: /focus target/i }))
      .toHaveTextContent('Pay the invoice');
  });

  it('credits the time that really elapsed, not what this tab watched', async () => {
    // The tab was shut for six of the twenty-five minutes. When the clock
    // runs out, the whole session must be logged — not the nineteen this
    // tab happened to be present for.
    api.getActiveFocusSession.mockResolvedValue(running());
    render(<App />);
    await act(async () => {});
    await goToFocusView();

    // Carry on with it — which resumes THIS row, not a new one.
    await clickEnterFocus();
    expect(api.startFocusSession).not.toHaveBeenCalled();

    await act(async () => {
      vi.advanceTimersByTime(19 * 60 * 1000);
    });
    await clickFinish();

    expect(api.endFocusSession).toHaveBeenCalledWith(77, { duration_minutes: 25 });
  });

  it('starts no session of its own when one is already running', async () => {
    api.getActiveFocusSession.mockResolvedValue(running());
    render(<App />);
    await act(async () => {});
    await goToFocusView();
    expect(api.startFocusSession).not.toHaveBeenCalled();
  });

  it('boots normally when nothing is running', async () => {
    render(<App />);
    await act(async () => {});
    await goToFocusView();
    expect(screen.getByText('ENTER FOCUS')).toBeTruthy();
  });

  it('still boots if the lookup fails', async () => {
    api.getActiveFocusSession.mockRejectedValue(new Error('down'));
    render(<App />);
    await act(async () => {});
    await goToFocusView();
    expect(screen.getByText('ENTER FOCUS')).toBeTruthy();
  });
});

describe('Staying signed in', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.clearAllMocks();
    localStorage.clear();
    localStorage.setItem('bat_access_token', 'test-token');
    api.getAccount.mockResolvedValue({ username: 'tester', points: 0, bat_level: 'Bronze' });
    api.getMissions.mockResolvedValue([]);
    api.getHabits.mockResolvedValue([]);
    api.getLogs.mockResolvedValue([]);
    api.refreshToken.mockResolvedValue({});
    api.getSuggestedFocusMinutes.mockResolvedValue({ minutes: 30, basis: 'default', sessions: 0 });
    api.getActiveFocusSession.mockResolvedValue({ active: false });
    api.getFinanceSettings.mockResolvedValue({ finance_enabled: false, main_currency: null, period_start_day: 1 });
    api.getFocusDay.mockResolvedValue({
      date: '2026-11-20', now_minute: null, total_minutes: 0, sessions: [],
    });
  });

  afterEach(() => {
    vi.useRealTimers();
    document.body.innerHTML = '';
  });

  const becomeVisible = async () => {
    Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true });
    await act(async () => { document.dispatchEvent(new Event('visibilitychange')); });
  };

  it('refreshes when the tab is looked at again', async () => {
    // An interval is throttled in a background tab and does not run at all
    // while the machine sleeps, so a tab left open overnight came back with
    // a token that expired hours ago.
    render(<App />);
    await act(async () => {});
    api.refreshToken.mockClear();
    await act(async () => { vi.advanceTimersByTime(6 * 60 * 1000); });
    await becomeVisible();
    expect(api.refreshToken).toHaveBeenCalledTimes(1);
  });

  it('does not refresh on every tab switch', async () => {
    // /auth/refresh allows ten a minute; switching tabs is constant.
    render(<App />);
    await act(async () => {});
    api.refreshToken.mockClear();
    await act(async () => { vi.advanceTimersByTime(6 * 60 * 1000); });
    await becomeVisible();
    await becomeVisible();
    await becomeVisible();
    expect(api.refreshToken).toHaveBeenCalledTimes(1);
  });

  it('ignores the tab being hidden', async () => {
    render(<App />);
    await act(async () => {});
    api.refreshToken.mockClear();
    await act(async () => { vi.advanceTimersByTime(6 * 60 * 1000); });
    Object.defineProperty(document, 'visibilityState', { value: 'hidden', configurable: true });
    await act(async () => { document.dispatchEvent(new Event('visibilitychange')); });
    expect(api.refreshToken).not.toHaveBeenCalled();
  });

  it('a failed refresh does not take the board down', async () => {
    api.refreshToken.mockRejectedValue(new Error('expired'));
    render(<App />);
    await act(async () => {});
    await act(async () => { vi.advanceTimersByTime(6 * 60 * 1000); });
    await becomeVisible();
    expect(screen.queryByText(/The board did not load/i)).toBeNull();
  });
});

describe('Working past the bell', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.clearAllMocks();
    localStorage.clear();
    localStorage.setItem('bat_access_token', 'test-token');
    api.getAccount.mockResolvedValue({ username: 'tester', points: 0, bat_level: 'Bronze' });
    api.getMissions.mockResolvedValue([]);
    api.getHabits.mockResolvedValue([]);
    api.getLogs.mockResolvedValue([]);
    api.refreshToken.mockResolvedValue({});
    api.startFocusSession.mockResolvedValue({ id: 101 });
    api.endFocusSession.mockResolvedValue({});
    api.getSuggestedFocusMinutes.mockResolvedValue({ minutes: 30, basis: 'default', sessions: 0 });
    api.getActiveFocusSession.mockResolvedValue({ active: false });
    api.getFinanceSettings.mockResolvedValue({ finance_enabled: false, main_currency: null, period_start_day: 1 });
    api.getFocusDay.mockResolvedValue({
      date: '2026-11-20', now_minute: null, total_minutes: 0, sessions: [],
    });
  });

  afterEach(() => {
    vi.useRealTimers();
    document.body.innerHTML = '';
  });

  // What the clock starts at before their own median lands. The bell is
  // at this, not at 25: those were separate numbers until the screen was
  // caught showing a length of 21 beside a clock reading 25:00.
  const DEFAULT_MINUTES = 30;

  const run = async (minutes) => {
    render(<App />);
    await act(async () => {});
    await goToFocusView();
    await clickEnterFocus();
    await act(async () => { vi.advanceTimersByTime(minutes * 60 * 1000); });
  };

  it('the clock does not stop at zero', async () => {
    // It used to end the session the instant it hit zero, so every minute
    // worked after the ding was thrown away.
    await run(35);
    expect(api.endFocusSession).not.toHaveBeenCalled();
  });

  it('counts the overtime, and says so', async () => {
    await run(DEFAULT_MINUTES + 9);
    expect(screen.getByText(/\+09:0\d OVER/)).toBeTruthy();
  });

  it('finishing normally credits the planned time only', async () => {
    // Never assumed: a timer left running on a closed laptop would
    // otherwise invent hours.
    await run(DEFAULT_MINUTES + 40);
    await clickFinish();
    expect(api.endFocusSession).toHaveBeenCalledWith(101, { duration_minutes: DEFAULT_MINUTES });
  });

  it('one tap credits the overtime as well', async () => {
    await run(DEFAULT_MINUTES + 10);
    await clickFinishWithOvertime();
    expect(api.endFocusSession).toHaveBeenCalledWith(101, { duration_minutes: DEFAULT_MINUTES + 10 });
  });

  it('the overtime button names the minutes it would add', async () => {
    await run(DEFAULT_MINUTES + 12);
    expect(screen.getByText(/FINISH \+12M/)).toBeTruthy();
  });

  it('no overtime button before the bell', async () => {
    await run(10);
    expect(screen.queryByTitle(/count the time worked after the bell/i)).toBeNull();
  });

  it('the countdown rests at zero rather than going negative', async () => {
    await run(25 + 5);
    expect(screen.queryByText(/-0/)).toBeNull();
    expect(screen.getAllByText(/00:00/).length).toBeGreaterThan(0);
  });

  it('a later session starts clean, with no overtime carried over', async () => {
    await run(25 + 8);
    await clickFinishWithOvertime();
    api.startFocusSession.mockResolvedValue({ id: 102 });
    await clickEnterFocus();
    await act(async () => { vi.advanceTimersByTime(3 * 60 * 1000); });
    expect(screen.queryByTitle(/count the time worked after the bell/i)).toBeNull();
  });

  it('time spent paused is still not credited, overtime or not', async () => {
    render(<App />);
    await act(async () => {});
    await goToFocusView();
    await clickEnterFocus();
    await act(async () => { vi.advanceTimersByTime(25 * 60 * 1000); });
    await act(async () => { fireEvent.click(screen.getByText('PAUSE')); });
    await act(async () => { vi.advanceTimersByTime(60 * 60 * 1000); });
    await act(async () => { fireEvent.click(screen.getByText('RESUME')); });
    await act(async () => { vi.advanceTimersByTime(6 * 60 * 1000); });
    await clickFinishWithOvertime();
    // 25 planned + 6 worked after the bell. The hour away is not work.
    expect(api.endFocusSession).toHaveBeenCalledWith(101, { duration_minutes: 31 });
  });
});

describe('When the board cannot boot', () => {
  it('offers a way out, not only a retry that cannot work', async () => {
    // A stored credential the server refuses puts the same wall up on
    // every attempt; with only Retry there is no route back to the login
    // screen to get a working one.
    const refused = new Error('Could not refresh the session (422).');
    api.getAccount.mockRejectedValue(refused);
    api.getMissions.mockRejectedValue(refused);
    api.getHabits.mockRejectedValue(refused);
    render(<App />);
    expect(await screen.findByText(/The board did not load/i)).toBeTruthy();
    const out = screen.getByRole('button', { name: /sign out/i });
    fireEvent.click(out);
    expect(api.logout).toHaveBeenCalled();
  });
});


// --- the day's strip on the Focus page (Phase 23 wiring) -------------------

describe('the day strip under the timer', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.clearAllMocks();
    localStorage.clear();
    localStorage.setItem('bat_access_token', 'test-token');
    api.getAccount.mockResolvedValue({ username: 'tester', points: 0, bat_level: 'Bronze' });
    api.getMissions.mockResolvedValue([]);
    api.getHabits.mockResolvedValue([]);
    api.getLogs.mockResolvedValue([]);
    api.refreshToken.mockResolvedValue({});
    api.getSuggestedFocusMinutes.mockResolvedValue({ minutes: 30, basis: 'default', sessions: 0 });
    api.getActiveFocusSession.mockResolvedValue({ active: false });
    api.getFinanceSettings.mockResolvedValue({ finance_enabled: false, main_currency: null, period_start_day: 1 });
    api.getFocusDay.mockResolvedValue({
      date: '2026-11-20', now_minute: 600, total_minutes: 45,
      sessions: [{
        id: 3, type: 'mission', name: 'Read Kahf surah',
        start_minute: 540, end_minute: 585, minutes: 45,
        mode: null, logged_manually: false, running: false,
      }],
    });
  });

  afterEach(() => {
    vi.useRealTimers();
    document.body.innerHTML = '';
  });

  it('draws the day beneath the timer, not only inside Stats', async () => {
    await act(async () => { render(<App />); });
    await goToFocusView();
    await act(async () => { await Promise.resolve(); });

    expect(api.getFocusDay).toHaveBeenCalled();
    expect(screen.getByTestId('focus-track')).toBeTruthy();
    expect(screen.getByTestId('focus-block-3')).toBeTruthy();
  });
});

// --- The length and the clock are one number --------------------------
//
// The Focus screen showed "21" in Session Length beside a clock reading
// 25:00. Both were right about different things: the length started at 30
// and was overwritten by the user's own median, while the countdown was
// initialised from a separate literal 25 and never heard about either.
//
// And the field clamped on every keystroke, so going from 25 to 40 was
// impossible by typing: the box had to pass through "4", which was snapped
// to the 5-minute floor before the second digit could land.

describe('the session length and the clock agree', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    api.getAccount.mockResolvedValue({ id: 1, username: 'u', points: 0, bat_level: 1 });
    api.getMissions.mockResolvedValue([]);
    api.getHabits.mockResolvedValue([]);
    api.getLogs.mockResolvedValue([]);
    api.refreshToken.mockResolvedValue({});
    api.startFocusSession.mockResolvedValue({ id: 101 });
    api.endFocusSession.mockResolvedValue({});
    api.getActiveFocusSession.mockResolvedValue({ active: false });
    api.getFinanceSettings.mockResolvedValue({
      finance_enabled: false, main_currency: null, period_start_day: 1,
    });
    api.getFocusDay.mockResolvedValue({
      date: '2026-11-20', now_minute: null, total_minutes: 0, sessions: [],
    });
  });

  afterEach(() => {
    vi.useRealTimers();
    document.body.innerHTML = '';
  });

  const open = async (suggestion) => {
    api.getSuggestedFocusMinutes.mockResolvedValue(suggestion);
    render(<App />);
    await act(async () => {});
    await goToFocusView();
  };

  it('their own median sets the clock, not just the box', async () => {
    await open({ minutes: 21, basis: 'history', sessions: 30 });
    expect(screen.getByTestId('focus-session-length').value).toBe('21');
    expect(screen.getAllByText(/21:00/).length).toBeGreaterThan(0);
    expect(screen.queryByText(/25:00/)).toBeNull();
  });

  it('with no history, both show the same default', async () => {
    await open({ minutes: 30, basis: 'default', sessions: 0 });
    expect(screen.getByTestId('focus-session-length').value).toBe('30');
    expect(screen.getAllByText(/30:00/).length).toBeGreaterThan(0);
  });

  it('a number can be typed in full before anything is clamped', async () => {
    await open({ minutes: 25, basis: 'history', sessions: 9 });
    const box = screen.getByTestId('focus-session-length');
    // The old version turned this into "5" the instant the first digit
    // landed, and then into "5" again on the second.
    fireEvent.change(box, { target: { value: '' } });
    fireEvent.change(box, { target: { value: '4' } });
    expect(box.value).toBe('4');
    fireEvent.change(box, { target: { value: '40' } });
    fireEvent.blur(box);
    expect(screen.getByTestId('focus-session-length').value).toBe('40');
    expect(screen.getAllByText(/40:00/).length).toBeGreaterThan(0);
  });

  it('and the floor still holds once typing stops', async () => {
    await open({ minutes: 25, basis: 'history', sessions: 9 });
    const box = screen.getByTestId('focus-session-length');
    fireEvent.change(box, { target: { value: '2' } });
    expect(screen.getByTestId('focus-length-range')).toBeTruthy();
    fireEvent.blur(box);
    expect(screen.getByTestId('focus-session-length').value).toBe('5');
  });

  it('an emptied box goes back to what it was, not to the floor', async () => {
    await open({ minutes: 25, basis: 'history', sessions: 9 });
    const box = screen.getByTestId('focus-session-length');
    fireEvent.change(box, { target: { value: '' } });
    fireEvent.blur(box);
    expect(screen.getByTestId('focus-session-length').value).toBe('25');
  });

  it('escape abandons a half-typed number', async () => {
    await open({ minutes: 25, basis: 'history', sessions: 9 });
    const box = screen.getByTestId('focus-session-length');
    fireEvent.change(box, { target: { value: '4' } });
    fireEvent.keyDown(box, { key: 'Escape' });
    expect(screen.getByTestId('focus-session-length').value).toBe('25');
  });

  it('a median arriving late never resets a clock already running', async () => {
    let settle;
    api.getSuggestedFocusMinutes.mockReturnValue(
      new Promise((res) => { settle = res; }));
    render(<App />);
    await act(async () => {});
    await goToFocusView();
    await clickEnterFocus();
    await act(async () => { vi.advanceTimersByTime(60 * 1000); });
    await act(async () => { settle({ minutes: 21, basis: 'history', sessions: 30 }); });
    // 29:00 left, not 21:00: their median must not reach in and restart a
    // session they are sitting in.
    expect(screen.getAllByText(/29:00/).length).toBeGreaterThan(0);
  });
});

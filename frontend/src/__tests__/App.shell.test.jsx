import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, act, cleanup, waitFor } from '@testing-library/react';
import App from '../App';
import { api } from '../utils/api';

// Every method answers with nothing unless a test says otherwise.
vi.mock('../utils/api', () => ({
  api: new Proxy({}, {
    get(store, name) {
      if (!(name in store)) store[name] = vi.fn();
      return store[name];
    },
  }),
}));

const habit = { id: 1, name: 'Read', due_today: true, times_target: 1, done_this_period: 0 };
const today = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
};

beforeEach(() => {
  localStorage.clear();
  localStorage.setItem('bat_access_token', 'test-token');
  window.history.replaceState(null, '', '/');
  for (const name of ['getMissions', 'getHabits', 'getLogs', 'getLists', 'getSections', 'getNotes',
    'getMaterials', 'getCountdowns', 'getCalendarEvents', 'getAlfredSessions']) {
    api[name].mockReset().mockResolvedValue([]);
  }
  api.getAccount.mockReset().mockResolvedValue({ username: 'tester', points: 0, bat_level: 'The Recruit' });
  api.getFinanceSettings.mockReset().mockResolvedValue({ finance_enabled: false });
  api.getActiveFocusSession.mockResolvedValue({ active: false });
  api.getSuggestedFocusMinutes.mockResolvedValue({ minutes: 30, basis: 'default', sessions: 0 });
  api.createMission.mockReset().mockResolvedValue({ id: 9 });
});
afterEach(cleanup);

const boot = async () => { await act(async () => { render(<App />); }); };
const ctrlK = () => fireEvent.keyDown(document.body, { key: 'k', ctrlKey: true });

describe('one failed request is not a dead app', () => {
  it('shows what loaded and names what did not', async () => {
    api.getAccount.mockRejectedValue(new Error('500'));
    api.getHabits.mockResolvedValue([habit]);
    await boot();
    expect(screen.getByRole('alert').textContent).toMatch(/Could not load your profile/);
    expect(screen.getByRole('button', { name: /Keep — Read/ })).toBeTruthy();
    expect(screen.queryByText(/The board did not load/)).toBeNull();
  });

  it('clears the notice once the retry works', async () => {
    api.getMissions.mockRejectedValueOnce(new Error('500'));
    await boot();
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Try again' })); });
    await waitFor(() => expect(screen.queryByText(/Could not load/)).toBeNull());
  });

  it('an expired session is a sign-in, not a partial board', async () => {
    api.getHabits.mockRejectedValue(new Error('Session expired. Please log in.'));
    await boot();
    expect(screen.getByRole('button', { name: 'Sign in' })).toBeTruthy();
  });
});

describe('places have addresses', () => {
  it('opens on the screen in the address', async () => {
    window.history.replaceState(null, '', '/#/habits');
    await boot();
    expect(screen.getByRole('heading', { name: 'HABITS' })).toBeTruthy();
  });

  it('writes the address, and follows Back', async () => {
    await boot();
    fireEvent.click(screen.getAllByRole('button', { name: 'Missions' })[0]);
    expect(window.location.hash).toBe('#/missions');
    await act(async () => {
      window.history.replaceState(null, '', '/#/habits');
      window.dispatchEvent(new PopStateEvent('popstate'));
    });
    expect(screen.getByRole('heading', { name: 'HABITS' })).toBeTruthy();
  });

  it('does not strand anybody on Money when it is switched off', async () => {
    window.history.replaceState(null, '', '/#/finance');
    await boot();
    await waitFor(() => expect(window.location.hash).toBe(''));
  });

  it('an address that means nothing is home', async () => {
    window.history.replaceState(null, '', '/#/batcave');
    await boot();
    expect(screen.getByLabelText('Add a mission')).toBeTruthy();
  });
});

describe('the command line', () => {
  it('opens on Ctrl+K, and on / only when nobody is typing', async () => {
    await boot();
    fireEvent.keyDown(screen.getByLabelText('Add a mission'), { key: '/' });
    expect(screen.queryByRole('combobox')).toBeNull();
    fireEvent.keyDown(document.body, { key: '/' });
    expect(screen.getByRole('combobox')).toBeTruthy();
    fireEvent.keyDown(screen.getByRole('combobox'), { key: 'Escape' });
    expect(screen.queryByRole('combobox')).toBeNull();
    ctrlK();
    expect(screen.getByRole('combobox')).toBeTruthy();
  });

  it('goes somewhere', async () => {
    await boot();
    ctrlK();
    const line = screen.getByRole('combobox');
    fireEvent.change(line, { target: { value: 'cal' } });
    await act(async () => { fireEvent.keyDown(line, { key: 'Enter' }); });
    expect(window.location.hash).toBe('#/calendar');
  });

  it('files what was typed, dated as it said it would', async () => {
    await boot();
    ctrlK();
    const line = screen.getByRole('combobox');
    fireEvent.change(line, { target: { value: 'Buy a torch today !' } });
    await act(async () => { fireEvent.keyDown(line, { key: 'Enter' }); });
    expect(api.createMission).toHaveBeenCalledWith({
      title: 'Buy a torch', priority: 'high', due_date: `${today()}T00:00:00Z`, status: 'pending',
    });
  });

  it('keeps the words when they could not be saved', async () => {
    api.createMission.mockRejectedValue(new Error('Backend unreachable'));
    await boot();
    ctrlK();
    const line = screen.getByRole('combobox');
    fireEvent.change(line, { target: { value: 'Buy a torch' } });
    await act(async () => { fireEvent.keyDown(line, { key: 'Enter' }); });
    expect(screen.getByRole('alert').textContent).toMatch(/unreachable/);
    expect(screen.getByRole('combobox').value).toBe('Buy a torch');
  });
});

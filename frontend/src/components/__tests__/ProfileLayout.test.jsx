import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, act, within } from '@testing-library/react';
import ProfileSettings from '../ProfileSettings';
import { api } from '../../utils/api';

vi.mock('../../utils/api', () => ({
  api: {
    getAlfredSettings: () => Promise.resolve({ check_ins: true, acts_alone: false }),
    getAlfredActions: () => Promise.resolve([]),
    getAlfredWork: () => Promise.resolve({ doing: [], ready: [], regular: [] }),
    getFinanceSettings: vi.fn(),
    updateFinanceSettings: vi.fn(),
    getTelegramLinkStatus: vi.fn(),
    resetAlfred: vi.fn(),
    updateAccount: vi.fn(),
    getAdminMe: vi.fn(),
  },
  browserTimezone: () => 'Asia/Tashkent',
}));

const account = (over = {}) => ({
  username: 'bruce', points: 0, bat_level: 'The Recruit',
  timezone: 'Asia/Tashkent', ...over,
});

async function mount(acc = account()) {
  await act(async () => {
    render(<ProfileSettings account={acc} onRefreshAccount={vi.fn()} />);
  });
}

beforeEach(() => {
  vi.clearAllMocks();
  api.getFinanceSettings.mockResolvedValue({
    finance_enabled: true, main_currency: 'UZS', period_start_day: 1,
    alfred_sees_rows: true,
  });
  api.getTelegramLinkStatus.mockResolvedValue({ linked: false });
  api.getAdminMe.mockResolvedValue({ is_admin: false });
});

describe('where you stand', () => {
  it('measures the bar through the rung you are on, not up from zero', async () => {
    // 2,261 sits in the 2,000-4,999 band. Measured from zero against the next
    // rung it reads 45% and looks like half way there; it is 9% of the climb.
    await mount(account({ points: 2261, bat_level: 'The Vigilante' }));
    const bar = within(screen.getByTestId('standing')).getByRole('progressbar');
    expect(bar.getAttribute('aria-valuenow')).toBe('9');
  });

  it('names what is left and what it is left to', async () => {
    await mount(account({ points: 2261, bat_level: 'The Vigilante' }));
    const card = screen.getByTestId('standing');
    expect(within(card).getByText('2,739')).toBeInTheDocument();
    expect(within(card).getByText(/to The Detective/)).toBeInTheDocument();
  });

  it('states the gap to the next rung once, not twice', async () => {
    // The page header carried points, level and the gap as well, directly
    // above a card saying the same three things. Two copies of a number make
    // a reader stop and check whether they agree.
    await mount(account({ points: 2261, bat_level: 'The Vigilante' }));
    expect(screen.getAllByText('2,739')).toHaveLength(1);
  });

  it('folds the other ten rungs away until they are asked for', async () => {
    // The ladder printed all eleven, eight of them years off, and was the
    // tallest thing on the page for the least that it said.
    await mount(account({ points: 2261, bat_level: 'The Vigilante' }));
    const card = screen.getByTestId('standing');
    expect(within(card).queryByText('The Dark Knight Eternal')).toBeNull();

    await act(async () => { fireEvent.click(within(card).getByText('All levels')); });
    expect(within(card).getByText('The Dark Knight Eternal')).toBeInTheDocument();
  });

  it('does not promise a next rung to somebody on the last one', async () => {
    await mount(account({ points: 250000, bat_level: 'The Dark Knight Eternal' }));
    const card = screen.getByTestId('standing');
    expect(within(card).queryByRole('progressbar')).toBeNull();
    expect(within(card).getByText(/nothing above this one/)).toBeInTheDocument();
  });
});

describe('the order of the page', () => {
  it('keeps everything destructive below everything you came here to set', async () => {
    // Linking Telegram used to sit under RESET BAT POINTS, so ordinary setup
    // meant scrolling past a button that wipes the score.
    await mount();
    const html = document.body.innerHTML;
    const danger = html.indexOf('Danger Zone');
    expect(danger).toBeGreaterThan(-1);
    for (const earlier of ['Where You Stand', 'Telegram', 'Timezone', 'Change Password']) {
      expect(html.indexOf(earlier)).toBeLessThan(danger);
    }
  });

  it('puts what Alfred is called and where he answers in one place', async () => {
    await mount();
    const alfred = screen.getAllByRole('heading', { level: 2 })
      .find(h => h.textContent.trim() === 'Alfred')
      .closest('div.rounded-card');
    const headings = within(alfred).getAllByRole('heading', { level: 3 })
      .map(h => h.textContent.trim());
    expect(headings).toEqual(['What he calls you', 'Telegram', 'How far he can go', 'What he changed']);
  });
});

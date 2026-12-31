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

const account = { username: 'bruce', points: 0, bat_level: 'The Recruit', timezone: 'Asia/Tashkent' };

const settings = (over = {}) => ({
  finance_enabled: true, main_currency: 'UZS', period_start_day: 1,
  alfred_sees_rows: true, ...over,
});

async function mount() {
  await act(async () => {
    render(<ProfileSettings account={account} onRefreshAccount={vi.fn()} />);
  });
}

describe('what Alfred can see of the ledger', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.getFinanceSettings.mockResolvedValue(settings());
    api.getTelegramLinkStatus.mockResolvedValue({ linked: false });
    api.getAdminMe.mockResolvedValue({ is_admin: false });
  });

  it('says what turning it down actually costs, not just that it is private', async () => {
    await mount();
    const panel = screen.getByTestId('alfred-rows-setting');
    // The privacy reason...
    expect(within(panel).getByText(/most private thing/)).toBeInTheDocument();
    // ...and the price, which is the part a setting usually hides.
    expect(within(panel).getByText(/correcting one by message stops working/)).toBeInTheDocument();
  });

  it('shows which one is in force', async () => {
    await mount();
    const panel = screen.getByTestId('alfred-rows-setting');
    expect(within(panel).getByText('ROWS').className).toMatch(/signal-self/);
    expect(within(panel).getByText('TOTALS ONLY').className).not.toMatch(/signal-self/);
  });

  it('switches to totals only', async () => {
    api.updateFinanceSettings.mockResolvedValue(settings({ alfred_sees_rows: false }));
    await mount();
    await act(async () => {
      fireEvent.click(within(screen.getByTestId('alfred-rows-setting')).getByText('TOTALS ONLY'));
    });
    expect(api.updateFinanceSettings).toHaveBeenCalledWith({ alfred_sees_rows: false });
    expect(within(screen.getByTestId('alfred-rows-setting')).getByText('TOTALS ONLY').className)
      .toMatch(/signal-self/);
  });

  it('switches back', async () => {
    api.getFinanceSettings.mockResolvedValue(settings({ alfred_sees_rows: false }));
    api.updateFinanceSettings.mockResolvedValue(settings({ alfred_sees_rows: true }));
    await mount();
    await act(async () => {
      fireEvent.click(within(screen.getByTestId('alfred-rows-setting')).getByText('ROWS'));
    });
    expect(api.updateFinanceSettings).toHaveBeenCalledWith({ alfred_sees_rows: true });
  });

  it('is not offered at all when the money track is off', async () => {
    api.getFinanceSettings.mockResolvedValue(settings({ finance_enabled: false }));
    await mount();
    expect(screen.queryByTestId('alfred-rows-setting')).toBeNull();
  });
});

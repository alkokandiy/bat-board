import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, act } from '@testing-library/react';
import AlfredSettings from '../AlfredSettings';
import { api } from '../../utils/api';

vi.mock('../../utils/api', () => ({
  api: {
    getAlfredSettings: vi.fn(), updateAlfredSettings: vi.fn(),
    getAlfredActions: vi.fn(), undoAlfredAction: vi.fn(),
    getAlfredWork: vi.fn(), stopRegularWork: vi.fn(),
  },
}));

const action = (id, over = {}) => ({
  id, said: `Moved Job ${id} to Friday`, origin: 'auto',
  at: '2026-12-30T04:00:00Z', undone: false, ...over,
});
const mount = () => act(async () => { render(<AlfredSettings />); });
const click = (el) => act(async () => { fireEvent.click(el); });

beforeEach(() => {
  vi.clearAllMocks();
  api.getAlfredSettings.mockResolvedValue({ check_ins: true, acts_alone: false });
  api.getAlfredActions.mockResolvedValue([]);
  api.getAlfredWork.mockResolvedValue({ doing: [], ready: [], regular: [] });
});

describe('how far he can go', () => {
  it('changes one switch and leaves the other out of the request', async () => {
    api.updateAlfredSettings.mockResolvedValue({ check_ins: true, acts_alone: true });
    await mount();
    const alone = screen.getByRole('switch', { name: 'Sort small late things himself' });
    expect(alone).toHaveAttribute('aria-checked', 'false');
    await click(alone);
    expect(api.updateAlfredSettings).toHaveBeenCalledWith({ acts_alone: true });
    expect(alone).toHaveAttribute('aria-checked', 'true');
  });

  it('stays where it was when saving fails', async () => {
    api.updateAlfredSettings.mockRejectedValue(new Error('No connection'));
    await mount();
    const first = screen.getByRole('switch', { name: 'Message me first' });
    await click(first);
    expect(first).toHaveAttribute('aria-checked', 'true');
    expect(screen.getByRole('alert')).toHaveTextContent('No connection');
  });

  it('says a list that would not load did not load, not that it is empty', async () => {
    api.getAlfredActions.mockRejectedValue(new Error('x'));
    await mount();
    expect(screen.getByRole('alert')).toHaveTextContent('Could not load what Alfred did');
    expect(screen.queryByText(/Nothing yet/)).toBeNull();
  });
});

describe('his regular jobs', () => {
  it('lists them and stops one', async () => {
    api.getAlfredWork.mockResolvedValue({ doing: [], ready: [], regular: [
      { id: 4, title: 'Plan the week', days: 'Sun', at: '19:00' }] });
    api.stopRegularWork.mockResolvedValue(null);
    await mount();
    expect(screen.getByText('Sun, 19:00')).toBeInTheDocument();
    await click(screen.getByRole('button', { name: 'Stop: Plan the week' }));
    expect(api.stopRegularWork).toHaveBeenCalledWith(4);
    expect(screen.queryByText('Plan the week')).toBeNull();
  });
});

describe('what he changed', () => {
  it('undoes one and reads the list again, because a batch goes together', async () => {
    api.getAlfredActions.mockResolvedValueOnce([action(1), action(2)])
      .mockResolvedValueOnce([action(1, { undone: true }), action(2, { undone: true })]);
    api.undoAlfredAction.mockResolvedValue({ undone: ['Job 1', 'Job 2'], left_alone: [] });
    await mount();
    await click(screen.getByRole('button', { name: 'Undo: Moved Job 1 to Friday' }));
    expect(api.undoAlfredAction).toHaveBeenCalledWith(1);
    expect(screen.getAllByText('Undone')).toHaveLength(2);
  });

  it('says why something was not undone', async () => {
    api.getAlfredActions.mockResolvedValue([action(1)]);
    api.undoAlfredAction.mockResolvedValue({ undone: [], left_alone: ['Job 1'] });
    await mount();
    await click(screen.getByRole('button', { name: /Undo/ }));
    expect(screen.getByText(/You changed Job 1 since/)).toBeInTheDocument();
  });

  it('shows five and folds the rest', async () => {
    api.getAlfredActions.mockResolvedValue([1, 2, 3, 4, 5, 6, 7].map((i) => action(i)));
    await mount();
    expect(screen.getAllByText(/^Moved Job/)).toHaveLength(5);
    await click(screen.getByText('Show all 7'));
    expect(screen.getAllByText(/^Moved Job/)).toHaveLength(7);
  });
});

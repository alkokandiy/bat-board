import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, act } from '@testing-library/react';
import AlfredWork from '../AlfredWork';
import { api } from '../../utils/api.js';

vi.mock('../../utils/api.js', () => ({
  api: { getAlfredWork: vi.fn(), seenAlfredWork: vi.fn(), redoAlfredWork: vi.fn(), stopAlfredWork: vi.fn() },
}));

const board = (over = {}) => ({ doing: [], ready: [], regular: [], ...over });
const job = (over = {}) => ({ id: 3, title: 'Knots', status: 'done', summary: 'Five of them.', note_id: 9, ...over });
const mount = async () => {
  const onOpen = vi.fn();
  await act(async () => { render(<AlfredWork onOpen={onOpen} />); });
  return onOpen;
};
const click = (name) => act(async () => { fireEvent.click(screen.getByRole('button', { name })); });

beforeEach(() => {
  vi.clearAllMocks();
  api.seenAlfredWork.mockResolvedValue(null);
  api.stopAlfredWork.mockResolvedValue(null);
});
afterEach(() => vi.useRealTimers());

describe('work from Alfred', () => {
  it('is not on the page when there is none, or when it is unknown', async () => {
    api.getAlfredWork.mockResolvedValueOnce(board());
    await mount();
    expect(screen.queryByText('From Alfred')).toBeNull();
    api.getAlfredWork.mockRejectedValueOnce(new Error('x'));
    await mount();
    expect(screen.queryByText('From Alfred')).toBeNull();
  });

  it('opens the note and remembers it was read', async () => {
    api.getAlfredWork.mockResolvedValue(board({ ready: [job()] }));
    const onOpen = await mount();
    await click('Open "Knots"');
    expect(onOpen).toHaveBeenCalledWith('note', 9);
    expect(api.seenAlfredWork).toHaveBeenCalledWith(3);
  });

  it('has nothing to open when he could not do it, and says why', async () => {
    api.getAlfredWork.mockResolvedValue(board({
      ready: [job({ status: 'declined', summary: 'It needs hands.', note_id: null })] }));
    await mount();
    expect(screen.getByText("He can't do this one. It needs hands.")).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Open/ })).toBeNull();
  });

  it('takes the answer to his question, and lets a failed one be tried again', async () => {
    api.redoAlfredWork.mockResolvedValue({ id: 8 });
    api.getAlfredWork.mockResolvedValue(board({ ready: [
      job({ status: 'question', summary: 'How far?', note_id: null }),
      job({ id: 4, title: 'Jackets', status: 'failed', summary: 'No answer.', note_id: null })] }));
    await mount();
    expect(screen.getByRole('button', { name: 'Send' })).toBeDisabled();
    fireEvent.change(screen.getByLabelText('Answer for "Knots"'), { target: { value: ' 40 km ' } });
    await click('Send');
    expect(api.redoAlfredWork).toHaveBeenCalledWith(3, '40 km');
    await click('Try "Jackets" again');
    expect(api.redoAlfredWork).toHaveBeenLastCalledWith(4);
  });

  it('looks again while something is being made, and then stops looking', async () => {
    vi.useFakeTimers();
    api.getAlfredWork.mockResolvedValueOnce(board({ doing: [job({ status: 'running' })] }))
      .mockResolvedValue(board({ ready: [job()] }));
    await mount();
    expect(screen.getByText('Working on it')).toBeInTheDocument();
    await act(async () => { await vi.advanceTimersByTimeAsync(16000); });
    expect(screen.getByText('Five of them.')).toBeInTheDocument();
    await act(async () => { await vi.advanceTimersByTimeAsync(60000); });
    expect(api.getAlfredWork).toHaveBeenCalledTimes(2);
  });

  it('says a stop that failed did not work', async () => {
    api.getAlfredWork.mockResolvedValue(board({ doing: [job({ status: 'queued' })] }));
    api.stopAlfredWork.mockRejectedValue(new Error('No connection'));
    await mount();
    await click('Stop "Knots"');
    expect(screen.getByRole('alert')).toHaveTextContent('No connection');
  });
});

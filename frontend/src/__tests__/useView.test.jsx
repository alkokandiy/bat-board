import { describe, it, expect, vi, beforeEach } from 'vitest';
import { renderHook, act } from '@testing-library/react';
import { useView } from '../utils/useView';

beforeEach(() => window.history.replaceState(null, '', '/#/focus'));
const back = (to) => act(() => {
  window.history.replaceState(null, '', to);
  window.dispatchEvent(new PopStateEvent('popstate'));
});

describe('a focus session holds the screen', () => {
  it('Back does not leave while it runs, and works again after', () => {
    const { result, rerender } = renderHook(({ held }) => useView(held), { initialProps: { held: true } });
    back('/#/missions');
    expect(result.current[0]).toBe('focus');
    expect(window.location.hash).toBe('#/focus');
    rerender({ held: false });
    back('/#/missions');
    expect(result.current[0]).toBe('missions');
  });

  // Landed on directly, there is nothing of ours behind it to go back to.
  it('puts an entry behind itself as it starts', () => {
    const { rerender } = renderHook(({ held }) => useView(held), { initialProps: { held: false } });
    const push = vi.spyOn(window.history, 'pushState');
    rerender({ held: true });
    expect(push).toHaveBeenCalledTimes(1);
    push.mockRestore();
  });
});

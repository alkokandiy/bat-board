import React from 'react';
import { describe, it, expect } from 'vitest';
import { render, screen, within, fireEvent } from '@testing-library/react';
import DashboardLayout from '../DashboardLayout';

const account = { username: 'bruce', points: 0, bat_level: 'The Recruit' };

function order(financeEnabled) {
  const { container } = render(
    <DashboardLayout account={account} currentView="missions" financeEnabled={financeEnabled}>
      <div />
    </DashboardLayout>,
  );
  const nav = container.querySelector('aside') || container;
  // Everything the nav offers, NOT a filter against a list of names we
  // already expect. A whitelist here quietly ignored a whole new module
  // being added, which is the one change this test exists to notice.
  return within(nav).getAllByRole('button')
    .map(b => b.textContent.trim())
    .filter(t => t && t !== 'Collapse sidebar' && t !== 'Expand sidebar');
}

describe('the order of the modules', () => {
  it('puts the daily three first and settings last', () => {
    // Money was last only because it was built last, by which time it was one
    // of the larger parts of the app and opened about as often as habits.
    expect(order(true)).toEqual([
      'Today', 'Missions', 'Habits', 'Library', 'Money', 'Focus', 'Calendar', 'Notes', 'Profile',
    ]);
  });

  it('closes the gap rather than leaving a hole when money is off', () => {
    expect(order(false)).toEqual([
      'Today', 'Missions', 'Habits', 'Library', 'Focus', 'Calendar', 'Notes', 'Profile',
    ]);
  });
});

describe('the phone bar', () => {
  // Four tabs and More. Whatever is not on the bar has to be in the sheet:
  // a screen in neither would exist and be unreachable by thumb.
  it('reaches every screen between the bar and the sheet', () => {
    const everything = order(true);
    document.body.innerHTML = '';
    const { container } = render(
      <DashboardLayout account={account} currentView="missions" financeEnabled><div /></DashboardLayout>);
    const names = (el) => within(el).getAllByRole('button').map((b) => b.textContent.trim());
    const bar = [...container.querySelectorAll('nav')].at(-1);
    expect(names(bar)).toEqual(['Today', 'Missions', 'Habits', 'Focus', 'More']);
    fireEvent.click(within(bar).getByRole('button', { name: 'More' }));
    const sheet = names(screen.getByRole('dialog', { name: 'More' }));
    expect(new Set([...names(bar), ...sheet])).toEqual(
      new Set([...everything, 'More', 'Close', 'Sign out']));
  });
});

it('starts each screen at its top, not where the last one was left', () => {
  const at = (view) => <DashboardLayout account={account} currentView={view}><div /></DashboardLayout>;
  const { container, rerender } = render(at('debrief'));
  const main = container.querySelector('main');
  main.scrollTop = 300;
  rerender(at('debrief'));
  expect(main.scrollTop).toBe(300);
  rerender(at('focus'));
  expect(main.scrollTop).toBe(0);
});

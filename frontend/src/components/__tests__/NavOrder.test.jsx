import React from 'react';
import { describe, it, expect } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import DashboardLayout from '../DashboardLayout';

const account = { username: 'bruce', points: 0, bat_level: 'The Recruit' };

// The sidebar and the phone's bottom bar are driven by the same array, so
// reading either one proves the order for both.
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
      'Missions', 'Habits', 'Library', 'Money', 'Focus', 'Calendar', 'Notes', 'Profile',
    ]);
  });

  it('closes the gap rather than leaving a hole when money is off', () => {
    expect(order(false)).toEqual([
      'Missions', 'Habits', 'Library', 'Focus', 'Calendar', 'Notes', 'Profile',
    ]);
  });
});

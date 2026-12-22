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
  return within(nav).getAllByRole('button')
    .map(b => b.textContent.trim())
    .filter(t => ['Missions', 'Habits', 'Money', 'Focus', 'Calendar', 'Notes', 'Profile'].includes(t));
}

describe('the order of the modules', () => {
  it('puts the daily three first and settings last', () => {
    // Money was last only because it was built last, by which time it was one
    // of the larger parts of the app and opened about as often as habits.
    expect(order(true)).toEqual([
      'Missions', 'Habits', 'Money', 'Focus', 'Calendar', 'Notes', 'Profile',
    ]);
  });

  it('closes the gap rather than leaving a hole when money is off', () => {
    expect(order(false)).toEqual([
      'Missions', 'Habits', 'Focus', 'Calendar', 'Notes', 'Profile',
    ]);
  });
});

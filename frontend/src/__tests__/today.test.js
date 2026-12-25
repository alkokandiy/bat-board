import { describe, it, expect } from 'vitest';
import { dayLabel, habitsAsking, missionsNow } from '../utils/today.js';
import { parseCapture } from '../utils/capture.js';

// A Friday, late in the evening: the hour at which anything that converts a
// calendar date through a clock gets the day wrong.
const now = new Date(2026, 11, 25, 23, 30);

describe('missionsNow', () => {
  const m = (id, due, extra = {}) => ({
    id, title: `m${id}`, status: 'pending', priority: 'medium',
    due_date: due && `${due}T00:00:00Z`, ...extra,
  });

  it('splits by the calendar day, whatever the hour or the zone', () => {
    const r = missionsNow([m(1, '2026-12-24'), m(2, '2026-12-25'), m(3, '2026-12-26'), m(4, null)], now);
    expect([r.late, r.today, r.next].map((l) => l.map((x) => x.id))).toEqual([[1], [2], [3]]);
  });

  it('leaves out what is finished or waved off', () => {
    const r = missionsNow([
      m(1, '2026-12-25', { status: 'completed' }),
      m(2, '2026-12-25', { is_dismissed: true }),
    ], now);
    expect(r.today).toEqual([]);
  });

  it('puts the longest overdue first, and the most urgent first within a day', () => {
    const r = missionsNow([
      m(1, '2026-12-24', { priority: 'low' }), m(2, '2026-12-24', { priority: 'critical' }), m(3, '2026-12-20'),
    ], now);
    expect(r.late.map((x) => x.id)).toEqual([3, 2, 1]);
  });
});

describe('habitsAsking', () => {
  const h = (extra) => ({
    id: 1, due_today: true, times_target: 1, done_this_period: 0, last_completed: null, ...extra,
  });
  const asks = (extra) => habitsAsking([h(extra)], now).length === 1;

  it('asks when it is due and not yet done', () => expect(asks({})).toBe(true));
  it('is silent on a day the habit never asked for', () => expect(asks({ due_today: false })).toBe(false));
  it('is silent on a rest', () => expect(asks({ resting_today: true })).toBe(false));
  it('is silent once finished', () => expect(asks({ is_over: true })).toBe(false));
  it('is silent once kept', () => expect(asks({ done_this_period: 1 })).toBe(false));

  it('asks for the third of three, but not twice in one day', () => {
    const week = { times_target: 3, done_this_period: 2 };
    expect(asks({ ...week, last_completed: new Date(2026, 11, 23, 9).toISOString() })).toBe(true);
    expect(asks({ ...week, last_completed: new Date(2026, 11, 25, 9).toISOString() })).toBe(false);
  });
});

describe('dayLabel', () => {
  it.each([
    ['2026-12-25', 'today'], ['2026-12-26', 'tomorrow'], ['2026-12-24', 'yesterday'],
    ['2026-12-22', '3 days late'], ['2026-12-28', 'Mon 28 Dec'], ['2027-01-02', 'Sat 2 Jan 2027'],
    [null, 'no date'],
  ])('%s is "%s"', (key, label) => {
    expect(dayLabel(key && `${key}T00:00:00Z`, now)).toBe(label);
  });
});

describe('parseCapture', () => {
  it.each([
    ['Buy milk', 'Buy milk', '2026-12-25'],
    ['Buy milk tomorrow', 'Buy milk', '2026-12-26'],
    ['Call the bank on monday', 'Call the bank', '2026-12-28'],
    ['Call the bank friday', 'Call the bank', '2027-01-01'],
    ['Plan the trip next week', 'Plan the trip', '2026-12-28'],
    ['Renew pass in 3 days', 'Renew pass', '2026-12-28'],
    ['Renew pass in 2 weeks', 'Renew pass', '2027-01-08'],
    ['Pay rent 2 jan', 'Pay rent', '2027-01-02'],
    ['Pay rent by January 2nd', 'Pay rent', '2027-01-02'],
    ['Learn to juggle someday', 'Learn to juggle', null],
  ])('%s', (text, title, due_date) => {
    expect(parseCapture(text, now)).toMatchObject({ title, due_date });
  });

  it('does not eat words out of the middle of a title', () => {
    expect(parseCapture('Watch Friday Night Lights', now))
      .toMatchObject({ title: 'Watch Friday Night Lights', understood: false });
  });

  it('does not find a day inside a word, or make a title out of nothing', () => {
    expect(parseCapture('Clean the summon', now).title).toBe('Clean the summon');
    expect(parseCapture('tomorrow', now).title).toBe('tomorrow');
  });

  it('leaves an impossible date in the title rather than moving it', () => {
    expect(parseCapture('Party 31 feb', now)).toMatchObject({ title: 'Party 31 feb', understood: false });
  });

  it('reads a mark for urgency on either side of the date', () => {
    expect(parseCapture('Send form tomorrow !', now)).toMatchObject({ title: 'Send form', priority: 'high' });
    expect(parseCapture('Send form !! tomorrow', now)).toMatchObject({ title: 'Send form', priority: 'critical' });
    expect(parseCapture('Say hi!', now)).toMatchObject({ title: 'Say hi!', priority: 'medium' });
  });
});

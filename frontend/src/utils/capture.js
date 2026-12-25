import { addDays, dayKey } from './today.js';

/**
 * A line of typing, read as a mission.
 *
 * Date words count only at the END of the line. "Watch Friday Night Lights"
 * is a title; "watch the lights friday" is a title and a day. Reading them
 * anywhere would quietly eat words out of the middle of what was written —
 * and whatever is understood is shown before it is saved, never after.
 */

const WEEKDAYS = {
  sunday: 0, monday: 1, tuesday: 2, wednesday: 3, thursday: 4, friday: 5, saturday: 6,
  mon: 1, tue: 2, tues: 2, wed: 3, thu: 4, thur: 4, thurs: 4, fri: 5,
  // No "sat" or "sun": "the chair where he sat", "sit in the sun".
};
const MONTHS = ['jan', 'feb', 'mar', 'apr', 'may', 'jun',
  'jul', 'aug', 'sep', 'oct', 'nov', 'dec'];
const MONTH = '(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*';

function calendarDate(day, month, now) {
  const m = MONTHS.indexOf(month);
  const make = (year) => {
    const date = new Date(year, m, day);
    // 31 Feb rolls over into March. That is a typo, not a date.
    return date.getMonth() === m && date.getDate() === day ? date : null;
  };
  const date = make(now.getFullYear());
  return date && dayKey(date) < dayKey(now) ? make(now.getFullYear() + 1) : date;
}

// Each takes the match and returns a Date, null for "no date", or undefined
// for "that was not one after all".
const RULES = [
  [/(?:today|tonight)$/i, (_, now) => now],
  [/(?:tomorrow|tmrw|tmr)$/i, (_, now) => addDays(now, 1)],
  [/next week$/i, (_, now) => addDays(now, ((8 - now.getDay()) % 7) || 7)],
  [/in (\d{1,3}) (day|week)s?$/i, (m, now) =>
    addDays(now, Number(m[1]) * (m[2].toLowerCase() === 'week' ? 7 : 1))],
  [new RegExp(`(\\d{1,2})(?:st|nd|rd|th)? ${MONTH}$`, 'i'), (m, now) =>
    calendarDate(Number(m[1]), m[2].toLowerCase(), now) || undefined],
  [new RegExp(`${MONTH} (\\d{1,2})(?:st|nd|rd|th)?$`, 'i'), (m, now) =>
    calendarDate(Number(m[2]), m[1].toLowerCase(), now) || undefined],
  [new RegExp(`(?:next )?(${Object.keys(WEEKDAYS).join('|')})$`, 'i'), (m, now) =>
    // Said on a Friday, "friday" is the next one: today has its own word.
    addDays(now, ((WEEKDAYS[m[1].toLowerCase()] - now.getDay() + 7) % 7) || 7)],
  [/(?:someday|no date)$/i, () => null],
];

export function parseCapture(text, now = new Date()) {
  let title = String(text || '').trim().replace(/\s+/g, ' ');
  let priority = 'medium';
  let due = now;
  let understood = false;

  const takePriority = () => {
    const m = title.match(/^(.+) (!!?)$/);
    if (!m) return;
    title = m[1];
    priority = m[2] === '!!' ? 'critical' : 'high';
  };

  takePriority();
  for (const [rule, read] of RULES) {
    const m = title.match(rule);
    if (!m) continue;
    // A whole word, with something left in front of it to be the title.
    const before = title.slice(0, m.index);
    if (!/\s$/.test(before)) continue;
    const rest = before.trim().replace(/\s+(?:on|by|due|for)$/i, '');
    const date = read(m, now);
    if (date === undefined) continue;
    title = rest;
    due = date;
    understood = true;
    break;
  }
  if (priority === 'medium') takePriority();

  return { title, priority, due_date: due ? dayKey(due) : null, understood };
}

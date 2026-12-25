/**
 * What is asking for the person right now.
 *
 * One home for it, because home and the header each worked it out for
 * themselves and both got habits wrong: anything not kept TODAY counted as
 * "left", so a Mondays-only habit nagged all week and a rest day did too.
 */

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
  'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

/** Their local calendar day, as YYYY-MM-DD. */
export function dayKey(date) {
  const p = (n) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${p(date.getMonth() + 1)}-${p(date.getDate())}`;
}

/** A due date is a calendar date stored at UTC midnight: read, never convert. */
export function dueKey(due) {
  return due ? String(due).slice(0, 10) : '';
}

export function addDays(date, n) {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate() + n);
}

function daysFrom(key, now) {
  const [y, m, d] = key.split('-').map(Number);
  // Through UTC, so the two days a year that are not 24 hours long do not
  // turn "tomorrow" into "today".
  return Math.round((Date.UTC(y, m - 1, d)
    - Date.UTC(now.getFullYear(), now.getMonth(), now.getDate())) / 86400000);
}

/** "today", "3 days late", "Fri 2 Jan" — what a person would say. */
export function dayLabel(due, now = new Date()) {
  const key = dueKey(due);
  if (!key) return 'no date';
  const away = daysFrom(key, now);
  if (away === 0) return 'today';
  if (away === 1) return 'tomorrow';
  if (away === -1) return 'yesterday';
  if (away < 0) return `${-away} days late`;
  const [y, m, d] = key.split('-').map(Number);
  const day = DAYS[new Date(y, m - 1, d).getDay()];
  return `${day} ${d} ${MONTHS[m - 1]}${y === now.getFullYear() ? '' : ` ${y}`}`;
}

const RANK = { critical: 0, high: 1, medium: 2, low: 3 };

const soonest = (a, b) => dueKey(a.due_date).localeCompare(dueKey(b.due_date))
  || (RANK[a.priority] ?? 2) - (RANK[b.priority] ?? 2)
  || b.id - a.id;

export function openMissions(missions) {
  return missions.filter((m) => m.status === 'pending' && !m.is_dismissed);
}

/** Open missions, split by what they are asking: late, today, or later. */
export function missionsNow(missions, now = new Date()) {
  const today = dayKey(now);
  const dated = openMissions(missions).filter((m) => m.due_date).sort(soonest);
  return {
    late: dated.filter((m) => dueKey(m.due_date) < today),
    today: dated.filter((m) => dueKey(m.due_date) === today),
    next: dated.filter((m) => dueKey(m.due_date) > today),
  };
}

/** Habits that want something today, by the server's own schedule. */
export function habitsAsking(habits, now = new Date()) {
  return habits.filter((h) => {
    if (h.is_over || h.resting_today || h.due_today === false) return false;
    if ((h.done_this_period || 0) >= (h.times_target || 1)) return false;
    // Two of three this week, one of them this morning: the week still wants
    // another, today does not.
    return !(h.last_completed && dayKey(new Date(h.last_completed)) === dayKey(now));
  });
}

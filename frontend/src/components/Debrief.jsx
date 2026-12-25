import React, { useCallback, useEffect, useRef, useState } from 'react';
import { CalendarDays, Check, ChevronLeft, ChevronRight, Minus, Moon } from 'lucide-react';
import { api } from '../utils/api.js';
import { addDays, dayKey, dayLabel } from '../utils/today.js';
import { PageHeader, Panel, Button, EmptyState, IconButton, Segmented } from './ui';

const asDate = (key) => {
  const [y, m, d] = key.split('-').map(Number);
  return new Date(y, m - 1, d);
};
const shift = (key, n) => dayKey(addDays(asDate(key), n));
const say = (key, options) => asDate(key).toLocaleDateString('en-GB', options);
const minutes = (n) => (n < 60 ? `${n}m` : `${Math.floor(n / 60)}h${n % 60 ? ` ${n % 60}m` : ''}`);

// What the record says about one day, in the same words as the calendar.
const STATE = {
  done: ['Kept', 'text-signal-good', Check],
  rested: ['Rested', 'text-signal-steady', Moon],
  today: ['Not yet', 'text-ink-muted', Minus],
  missed: ['Not kept', 'text-ink-muted', Minus],
};

function HabitLine({ habit, span }) {
  const [word, tone, Icon] = STATE[habit.last_day_state] || STATE.missed;
  return (
    <li className="flex items-center gap-3 px-4 py-2.5">
      <span className="flex-1 min-w-0 text-sm text-ink">{habit.name}</span>
      {span === 'day' ? (
        <span className={`inline-flex items-center gap-1.5 text-xs ${tone}`}>
          <Icon size={13} aria-hidden="true" /> {word}
        </span>
      ) : (
        <span className="text-xs text-ink-muted tabular-nums">
          {habit.asked ? `${habit.kept} of ${habit.asked}` : `kept ${habit.kept}`}
          {habit.rested > 0 && ` · rested ${habit.rested}`}
        </span>
      )}
    </li>
  );
}

function FocusDays({ focus }) {
  const most = Math.max(1, ...focus.map((f) => f.minutes));
  return (
    <ul className="flex items-end gap-2 px-4 pb-3 pt-1">
      {focus.map((f) => (
        <li key={f.date} className="flex-1 min-w-0 text-center">
          <span className="block text-[11px] text-ink-muted tabular-nums">{f.minutes ? minutes(f.minutes) : '–'}</span>
          <span className="mt-1 flex h-16 items-end" aria-hidden="true">
            <span className="w-full rounded-t-sm bg-signal-self/70" style={{ height: `${(f.minutes / most) * 100}%` }} />
          </span>
          <span className="block mt-1 text-[11px] text-ink-faint">{say(f.date, { weekday: 'short' })}</span>
        </li>
      ))}
    </ul>
  );
}

/**
 * The end of the day, or of the week: what was done, and one tap to put each
 * thing that was not somewhere else.
 *
 * It reports and does not grade. There is no score on it on purpose: a day
 * marked four out of ten is a reason not to open the screen tomorrow.
 */
export default function Debrief({ onOpen, onRefreshMissions, onRefreshAccount }) {
  const [span, setSpan] = useState('day');
  // null is "today", and which day that is belongs to the server.
  const [day, setDay] = useState(null);
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState(null);
  const today = useRef(null);
  const asked = useRef(0);

  const load = useCallback(async () => {
    const mine = ++asked.current;
    try {
      const next = await api.getDebrief(span, day);
      if (mine !== asked.current) return;
      if (next.is_today) today.current = next.end;
      setData(next);
      setError(null);
    } catch (err) {
      if (mine === asked.current) setError(err.message || 'The debrief did not load.');
    }
  }, [span, day]);
  useEffect(() => { load(); }, [load]);

  const goTo = (key) => {
    setNotice(null);
    setDay(!today.current || key >= today.current ? null : key);
  };
  // A week is looked at whole, so going back lands on its Sunday.
  const back = () => goTo(shift(data.start, -1));
  const forward = () => goTo(shift(data.end, span === 'week' ? 7 : 1));
  const chooseSpan = (next) => {
    if (next === 'week' && day) goTo(shift(day, (7 - asDate(day).getDay()) % 7));
    setSpan(next);
  };

  // One path for all four answers, and for taking any of them back.
  const change = async (mission, body, text, undo) => {
    if (busy) return;
    setBusy(true);
    try {
      await api.updateMission(mission.id, body);
      setNotice({ text, undo: undo && (() => change(mission, undo, `Back where it was: ${mission.title}`)) });
      await Promise.all([load(), onRefreshMissions(), onRefreshAccount()]);
    } catch (err) {
      setNotice({ text: err.message || 'That did not save.', bad: true });
    } finally {
      setBusy(false);
    }
  };
  const move = (m, key) => change(m, { due_date: key ? `${key}T00:00:00Z` : null },
    key ? `${m.title}: ${dayLabel(key)}` : `${m.title}: no date`,
    { due_date: `${m.due_date}T00:00:00Z` });
  const finish = (m) => change(m, { status: 'completed' }, `Done: ${m.title}`, { status: 'pending' });

  const title = !data ? '' : data.span === 'week'
    ? `${say(data.start, { day: 'numeric', month: 'short' })} – ${say(data.end, { day: 'numeric', month: 'short' })}`
    : data.is_today ? 'Today' : say(data.end, { weekday: 'long', day: 'numeric', month: 'long' });
  const total = data ? data.focus.reduce((t, f) => t + f.minutes, 0) : 0;
  // Their tomorrow, from the server's today, not from this device's.
  const tomorrow = shift(today.current || dayKey(new Date()), 1);

  return (
    <div className="space-y-5 max-w-3xl">
      <PageHeader title="DEBRIEF" />

      <div className="flex flex-wrap items-center justify-between gap-3">
        <Segmented label="How far back" value={span} onChange={chooseSpan}
          options={[{ value: 'day', label: 'Day' }, { value: 'week', label: 'Week' }]} />
        {data && (
          <div className="flex items-center gap-2">
            <IconButton label={span === 'week' ? 'The week before' : 'The day before'} icon={ChevronLeft} size={16} onClick={back} />
            <span className="min-w-[9rem] text-center text-sm font-semibold text-ink" data-testid="debrief-when">{title}</span>
            <IconButton label={span === 'week' ? 'The week after' : 'The day after'} icon={ChevronRight} size={16}
              onClick={forward} disabled={data.is_today} />
          </div>
        )}
      </div>

      {error && (
        <div role="alert" className="flex items-center justify-between gap-3 rounded-chip bg-signal-late/10 px-4 py-3 text-sm text-signal-late">
          {error} <Button size="sm" onClick={load}>Try again</Button>
        </div>
      )}

      <div role="status" className={notice ? `fixed z-30 bottom-20 mb-safe md:bottom-6 md:mb-0 inset-x-4 mx-auto
        max-w-md flex items-center justify-between gap-3 rounded-chip px-4 py-2.5 bg-bat-raised
        ring-1 ring-bat-line-strong shadow-lift text-sm` : 'sr-only'}>
        {notice && (
          <>
            <span className={notice.bad ? 'text-signal-late' : 'text-ink'}>{notice.text}</span>
            {notice.undo && <Button size="sm" onClick={notice.undo} disabled={busy}>Undo</Button>}
          </>
        )}
      </div>

      {data && !error && (
        <>
          <Panel title="Done" meta={`${data.done.length}`} bodyClassName="py-1">
            {data.done.length === 0 ? <EmptyState compact>No missions finished</EmptyState> : (
              <ul className="divide-y divide-white/[0.04]">
                {data.done.map((m) => (
                  <li key={m.id} className="flex items-center gap-3 px-4 py-2.5 text-sm text-ink">
                    <Check size={14} strokeWidth={3} aria-hidden="true" className="shrink-0 text-signal-good" /> {m.title}
                  </li>
                ))}
              </ul>
            )}
          </Panel>

          {data.habits.length > 0 && (
            <Panel title="Habits" bodyClassName="py-1">
              <ul className="divide-y divide-white/[0.04]">
                {data.habits.map((h) => <HabitLine key={h.id} habit={h} span={data.span} />)}
              </ul>
            </Panel>
          )}

          {total > 0 && (
            <Panel title="Focus" meta={data.span === 'week' ? minutes(total) : null} bodyClassName="py-2">
              {data.span === 'week' ? <FocusDays focus={data.focus} />
                : <p className="px-4 py-1 text-sm text-ink tabular-nums">{minutes(total)}</p>}
            </Panel>
          )}

          <Panel title="Still open" meta={`${data.left.length}`} bodyClassName="py-1">
            {data.left.length === 0 ? <EmptyState compact>Nothing left over</EmptyState> : (
              <ul className="divide-y divide-white/[0.04]">
                {data.left.map((m) => (
                  <li key={m.id} data-testid={`debrief-left-${m.id}`}
                    className="flex flex-col sm:flex-row sm:items-center gap-2 px-4 py-3">
                    <button type="button" onClick={() => onOpen('mission', m.id)}
                      className="flex-1 min-w-0 text-left focus:outline-none focus-visible:underline">
                      <span className="block text-sm font-semibold text-ink">{m.title}</span>
                      <span className="block text-xs text-ink-faint">{dayLabel(m.due_date)}</span>
                    </button>
                    <div className="flex flex-wrap gap-1.5">
                      <Button size="sm" disabled={busy} onClick={() => finish(m)} aria-label={`Done — ${m.title}`}>Done</Button>
                      <Button size="sm" disabled={busy} onClick={() => move(m, tomorrow)}
                        aria-label={`Tomorrow — ${m.title}`}>Tomorrow</Button>
                      <Button size="sm" disabled={busy} onClick={() => move(m, null)} aria-label={`No date — ${m.title}`}>No date</Button>
                      {/* A real date box under the glyph, so a phone opens its
                          own calendar. Empty, it read "mm/dd/yyyy" on every row. */}
                      <span className="relative inline-flex h-11 w-11 sm:h-8 sm:w-9 items-center justify-center rounded-chip
                        ring-1 ring-bat-line text-ink-muted focus-within:ring-2 focus-within:ring-signal-self/60">
                        <CalendarDays size={15} aria-hidden="true" />
                        <input type="date" min={dayKey(new Date())} value="" disabled={busy}
                          aria-label={`Another day — ${m.title}`} title="Another day"
                          onClick={(e) => { try { e.currentTarget.showPicker(); } catch { /* the box still takes typing */ } }}
                          onChange={(e) => e.target.value && move(m, e.target.value)}
                          className="absolute inset-0 h-full w-full cursor-pointer opacity-0 text-base" />
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </>
      )}
      {!data && !error && <p className="py-8 text-center text-sm text-ink-faint">Reading the day…</p>}
    </div>
  );
}

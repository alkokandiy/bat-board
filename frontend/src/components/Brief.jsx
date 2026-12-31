import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Check, Flame, ListChecks, Plus, Timer } from 'lucide-react';
import { api } from '../utils/api.js';
import { parseCapture } from '../utils/capture.js';
import { dayKey, dayLabel, habitsAsking, missionsNow, openMissions } from '../utils/today.js';
import { PageHeader, Panel, Button, EmptyState, IconButton, fieldClass } from './ui';
import BatEmblem from './timer/BatEmblem.jsx';
import CountdownSection from './CountdownSection.jsx';
import AmountDialog from './AmountDialog';
import AlfredWork from './AlfredWork.jsx';

// From here on the day is for closing as much as for doing.
const EVENING = 18;

// Enough to act on. A hundred late missions is not a brief, it is the
// missions screen, and the row underneath says how many are over there.
const SHOWN = 5;

function Row({ children }) {
  return <li className="flex items-center gap-3 px-4 py-2.5 min-h-[52px]">{children}</li>;
}

function Group({ label, tone = 'text-ink-faint', children }) {
  return (
    <div>
      <h3 className={`px-4 pt-3 pb-1 text-[11px] font-semibold ${tone}`}>{label}</h3>
      <ul className="divide-y divide-white/[0.04]">{children}</ul>
    </div>
  );
}

function MissionRow({ mission, list, now, busy, onDone, onOpen, onFocusOn }) {
  const label = dayLabel(mission.due_date, now);
  return (
    <Row>
      <button
        type="button"
        disabled={busy}
        onClick={() => onDone(mission)}
        aria-label={`Complete "${mission.title}"`}
        className="group/tick touch-target -m-3 flex items-center justify-center shrink-0
          disabled:opacity-40 focus:outline-none"
      >
        <span className="w-5 h-5 rounded-[6px] ring-1 ring-bat-line-strong inline-flex items-center
          justify-center text-transparent transition-colors duration-200
          can-hover:group-hover/tick:ring-signal-self can-hover:group-hover/tick:text-signal-self/50
          group-focus-visible/tick:ring-2 group-focus-visible/tick:ring-signal-self">
          <Check size={12} strokeWidth={3} />
        </span>
      </button>
      <button type="button" onClick={() => onOpen(mission.id)}
        className="flex-1 min-w-0 text-left focus:outline-none focus-visible:underline">
        <span className="block text-sm font-semibold text-ink leading-snug">{mission.title}</span>
        <span className="block text-xs text-ink-faint mt-0.5">
          {[label !== 'today' && label, list?.name,
            mission.focus_minutes > 0 && `${mission.focus_minutes}m in`].filter(Boolean).join(' · ')}
        </span>
      </button>
      <IconButton label={`Focus on "${mission.title}"`} icon={Timer} size={15}
        onClick={() => onFocusOn('mission', mission.id)} />
    </Row>
  );
}

function HabitLine({ habit, busy, onKeep, onOpen, onFocusOn }) {
  const counts = habit.goal > 0;
  const done = habit.amount_this_period || 0;
  // What the tap ADDS, exactly as the habits screen words it: a button that
  // said "keep" and logged one page would be a promise it does not hold.
  const action = !counts ? 'Keep'
    : habit.entry_mode === 'manual' ? 'Log…'
      : `+${habit.entry_mode === 'all' ? habit.goal : habit.step ?? habit.goal}`;
  const progress = counts
    ? `${done} of ${habit.goal}${habit.unit ? ` ${habit.unit}` : ''}`
    : habit.times_target > 1 ? `${habit.done_this_period || 0} of ${habit.times_target} so far` : null;

  return (
    <Row>
      <button type="button" onClick={() => onOpen(habit.id)}
        className="flex-1 min-w-0 text-left focus:outline-none focus-visible:underline">
        <span className="block text-sm font-semibold text-ink leading-snug">{habit.name}</span>
        <span className="block text-xs text-ink-faint mt-0.5">
          {[progress, habit.cue].filter(Boolean).join(' · ')}
        </span>
        {counts && (
          <span className="block mt-1.5 h-1 max-w-[180px] rounded-full bg-bat-line overflow-hidden" aria-hidden="true">
            <span className="block h-full rounded-full bg-signal-self transition-all duration-300 ease-soft"
              style={{ width: `${Math.min(100, (done / habit.goal) * 100)}%` }} />
          </span>
        )}
      </button>
      <IconButton label={`Focus on "${habit.name}"`} icon={Timer} size={15}
        onClick={() => onFocusOn('habit', habit.id)} />
      <Button size="sm" disabled={busy} onClick={() => onKeep(habit)}
        aria-label={`${action} — ${habit.name}`} className="min-w-[56px] sm:min-h-[32px]">
        {action}
      </Button>
    </Row>
  );
}

function Move({ icon: Icon, title, text, onClick }) {
  return (
    <li>
      <button type="button" onClick={onClick}
        className="w-full flex items-center gap-4 px-4 py-4 text-left transition-colors
          can-hover:hover:bg-white/[0.03] focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-self/60">
        <span className="shrink-0 h-11 w-11 rounded-tile bg-bat-raised inline-flex items-center justify-center text-signal-self">
          <Icon size={20} aria-hidden="true" />
        </span>
        <span>
          <span className="block text-[15px] font-semibold text-ink">{title}</span>
          <span className="block mt-0.5 text-xs text-ink-muted">{text}</span>
        </span>
      </button>
    </li>
  );
}

function CaptureLine({ onCapture, now }) {
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const read = useMemo(() => parseCapture(text, now), [text, now]);

  const submit = async (e) => {
    e.preventDefault();
    if (!read.title || busy) return;
    setBusy(true);
    setError(null);
    try {
      await onCapture(read);
      setText('');
    } catch (err) {
      // The words stay in the box. Losing what somebody just typed is the
      // one thing a capture line must never do.
      setError(err.message || 'That did not save.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit}>
      <div className="flex gap-2">
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          id="capture"
          aria-label="Add a mission"
          placeholder="Add a mission — “call the bank friday”"
          maxLength={200}
          enterKeyHint="done"
          autoComplete="off"
          className={`${fieldClass} flex-1 min-w-0`}
        />
        <Button type="submit" tone="self" disabled={!read.title || busy} aria-label="Add it">
          <Plus size={14} strokeWidth={3} />
        </Button>
      </div>
      {/* What was understood, BEFORE it is saved. */}
      {read.title && (
        <p className="mt-1.5 px-1 text-xs text-ink-faint" data-testid="capture-reading">
          <span className="text-ink-muted">{read.title}</span>
          {' · '}<span className="text-signal-self">{dayLabel(read.due_date, now)}</span>
          {read.priority !== 'medium' && ` · ${read.priority}`}
        </p>
      )}
      {error && <p role="alert" className="mt-1.5 px-1 text-xs text-signal-late">{error}</p>}
    </form>
  );
}

function timeOf(value) {
  return new Date(value).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false });
}

/**
 * Home: what is asking for you now, with the control for it on the same row.
 *
 * It used to report totals — 13 open, a 19-day streak, three clocks ticking
 * in seconds — and there was not one thing on it you could act on. Every
 * answer it gave was followed by a search for the screen that dealt with it.
 */
export default function Brief({
  missions, habits, lists = [], onCapture, onGo, onOpen, onFocusOn,
  onRefreshMissions, onRefreshHabits, onRefreshAccount,
}) {
  // By the minute, so a board left open overnight is on the right day when
  // it is looked at again.
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 60 * 1000);
    return () => clearInterval(id);
  }, []);

  const [events, setEvents] = useState(null);
  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const all = await api.getCalendarEvents();
        if (live) setEvents(all || []);
      } catch {
        // Unknown is not empty: "Nothing scheduled" would be a claim.
        if (live) setEvents(false);
      }
    })();
    return () => { live = false; };
  }, []);

  const [busy, setBusy] = useState(null);
  const [notice, setNotice] = useState(null); // { text, undo?, bad? }
  const [logging, setLogging] = useState(null);
  const timer = useRef(null);
  useEffect(() => () => clearTimeout(timer.current), []);

  const say = useCallback((next) => {
    clearTimeout(timer.current);
    setNotice(next);
    if (!next?.bad) timer.current = setTimeout(() => setNotice(null), 8000);
  }, []);

  // One path for every change: do it, say it, re-read. An undo is a change
  // like any other, so it goes through here too.
  const act = async (key, work, refresh, done) => {
    if (busy) return;
    setBusy(key);
    try {
      const result = await work();
      say(done(result));
      await Promise.all([refresh(), onRefreshAccount()]);
    } catch (err) {
      say({ text: err.message || 'That did not save.', bad: true });
    } finally {
      setBusy(null);
    }
  };

  const complete = (m) => act(`m${m.id}`,
    () => api.updateMission(m.id, { status: 'completed' }), onRefreshMissions,
    () => ({
      text: `Done: ${m.title}`,
      undo: () => act('undo', () => api.updateMission(m.id, { status: 'pending' }), onRefreshMissions,
        () => ({ text: `Back on the list: ${m.title}` })),
    }));

  const logged = (h, updated, before) => {
    const total = updated?.amount_this_period || 0;
    const left = h.goal - total;
    return {
      text: left > 0 ? `${h.name}: ${total} of ${h.goal}, ${left} to go` : `Kept: ${h.name}`,
      // Back to the number that was there, not minus the tap: the server
      // refuses a negative amount, and the earlier figure is what they mean.
      undo: () => act('undo', () => api.logHabitAmount(h.id, { amount: before, mode: 'set' }), onRefreshHabits,
        () => ({ text: `${h.name}: back to ${before}` })),
    };
  };

  const keep = (h) => {
    if (h.goal > 0 && h.entry_mode === 'manual') { setLogging(h); return; }
    // Today's own number: undo sets the day, not the week.
    const before = h.amount_today ?? h.amount_this_period ?? 0;
    act(`h${h.id}`, () => api.checkInHabit(h.id), onRefreshHabits, (updated) => (h.goal > 0
      ? logged(h, updated, before)
      : {
        text: `Kept: ${h.name}`,
        undo: () => act('undo', () => api.removeHabitCheckIn(h.id), onRefreshHabits,
          () => ({ text: `Not kept after all: ${h.name}` })),
      }));
  };

  const capture = async (read) => {
    await onCapture(read);
    say({ text: `Added: ${read.title}, ${dayLabel(read.due_date, now)}` });
  };

  const { late, today, next } = useMemo(() => missionsNow(missions, now), [missions, now]);
  const asking = useMemo(() => habitsAsking(habits, now), [habits, now]);
  const listsById = useMemo(() => Object.fromEntries(lists.map((l) => [l.id, l])), [lists]);
  const open = useMemo(() => openMissions(missions), [missions]);
  const undated = open.length - late.length - today.length - next.length;

  // Lit when something is late or due today, and dark otherwise. A signal
  // that is always on is decoration, and nobody looks up at decoration.
  const lit = late.length + today.length > 0;
  const clear = !lit && asking.length === 0;
  const empty = open.length === 0 && habits.length === 0;

  const stats = [
    ...(late.length ? [{ label: 'late', value: late.length, tone: 'late' }] : []),
    ...(today.length ? [{ label: 'due today', value: today.length, tone: 'warn' }] : []),
    ...(asking.length ? [{ label: `habit${asking.length === 1 ? '' : 's'} to keep`, value: asking.length }] : []),
    ...(clear ? [{ label: 'is asking for you', value: 'Nothing' }] : []),
  ];

  const todaysEvents = (events || [])
    .filter((e) => dayKey(new Date(e.start_time)) === dayKey(now))
    .sort((a, b) => new Date(a.start_time) - new Date(b.start_time));

  const missionRow = (m) => (
    <MissionRow key={m.id} mission={m} list={listsById[m.list_id]} now={now} busy={busy !== null}
      onDone={complete} onOpen={(id) => onOpen('mission', id)} onFocusOn={onFocusOn} />
  );
  const more = (list) => list.length > SHOWN && (
    <li>
      <button type="button" onClick={() => onGo('missions')}
        className="w-full px-4 py-3 text-left text-xs text-ink-muted hover:text-ink">
        {list.length - SHOWN} more in Missions
      </button>
    </li>
  );

  return (
    <div className="space-y-5 max-w-5xl">
      <PageHeader
        title={now.toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' }).toUpperCase()}
        stats={stats}
        action={(
          <div data-testid="signal" data-lit={lit}>
            <span className="sr-only">{lit ? 'The signal is lit' : 'The signal is dark'}</span>
            <div aria-hidden="true" className={`w-20 sm:w-28 transition-opacity duration-700 ${lit ? '' : 'opacity-40'}`}>
              <BatEmblem progress={lit ? 100 : 0} />
            </div>
          </div>
        )}
      />

      <CaptureLine onCapture={capture} now={now} />

      {/* Always in the page, so a screen reader hears it change. Floating,
          because in the flow it pushed every row down as it appeared and the
          next quick tap landed on a different mission. */}
      <div role="status" className={notice ? `fixed z-30 bottom-20 mb-safe md:bottom-6 md:mb-0 inset-x-4 mx-auto
        max-w-md flex items-center justify-between gap-3 rounded-chip px-4 py-2.5 bg-bat-raised
        ring-1 ring-bat-line-strong shadow-lift text-sm` : 'sr-only'}>
        {notice && (
          <>
            <span className={notice.bad ? 'text-signal-late' : 'text-ink'}>{notice.text}</span>
            {notice.undo && <Button size="sm" onClick={notice.undo} disabled={busy !== null}>Undo</Button>}
          </>
        )}
      </div>

      <AlfredWork onOpen={onOpen} />

      {now.getHours() >= EVENING && !empty && (
        <button type="button" onClick={() => onGo('debrief')}
          className="w-full flex items-center justify-between gap-3 rounded-card bg-bat-surface ring-1 ring-bat-line
            px-4 py-3 text-left can-hover:hover:ring-bat-line-strong transition-shadow">
          <span>
            <span className="block text-sm font-semibold text-ink">Close the day</span>
            <span className="block text-xs text-ink-muted">What got done, and what to do with the rest</span>
          </span>
          <span aria-hidden="true" className="text-signal-self">→</span>
        </button>
      )}
      {now.getHours() < EVENING && !empty && (
        <button type="button" onClick={() => onGo('debrief')}
          className="min-h-[44px] px-1 text-xs text-ink-muted underline-offset-4 can-hover:hover:underline">
          Look back at your days
        </button>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_19rem] gap-5 items-start">
        <Panel title={empty ? 'Three ways to start' : 'Now'} bodyClassName="pb-2">
          {late.length > 0 && (
            <Group label="Late" tone="text-signal-late">{late.slice(0, SHOWN).map(missionRow)}{more(late)}</Group>
          )}
          {today.length > 0 && (
            <Group label="Due today" tone="text-signal-warn">{today.slice(0, SHOWN).map(missionRow)}{more(today)}</Group>
          )}
          {asking.length > 0 && (
            <Group label="Habits">
              {asking.map((h) => (
                <HabitLine key={h.id} habit={h} busy={busy !== null} onKeep={keep}
                  onOpen={(id) => onOpen('habit', id)} onFocusOn={onFocusOn} />
              ))}
            </Group>
          )}
          {!lit && next.length > 0 && (
            <Group label="Next up">{next.slice(0, 3).map(missionRow)}</Group>
          )}
          {empty && (
            <ul className="divide-y divide-white/[0.04]">
              <Move icon={ListChecks} title="Put down one thing you have to do"
                text="Type it in the line above, with a day: “call the bank friday”"
                onClick={() => document.getElementById('capture')?.focus()} />
              <Move icon={Flame} title="Pick one small habit"
                text="Something you could do even on a bad day"
                onClick={() => onOpen('habit', 'new')} />
              <Move icon={Timer} title="Work on something for a while"
                text="Start the clock. It needs no setting up"
                onClick={() => onGo('focus')} />
            </ul>
          )}
          {clear && !empty && next.length === 0 && (
            <EmptyState compact>You are clear for today</EmptyState>
          )}
          {undated > 0 && (
            <button type="button" onClick={() => onGo('missions')}
              className="px-4 py-3 text-left text-xs text-ink-faint hover:text-ink">
              {undated} more with no date
            </button>
          )}
        </Panel>

        <div className="space-y-5">
          <Panel title="On the calendar" bodyClassName="py-2">
            {events === false ? (
              <p className="px-4 py-2 text-xs text-signal-late">The calendar did not load.</p>
            ) : todaysEvents.length === 0 ? (
              <p className="px-4 py-2 text-xs text-ink-faint">{events ? 'Nothing scheduled today' : '…'}</p>
            ) : (
              <ul>
                {todaysEvents.map((e) => {
                  const past = new Date(e.end_time || e.start_time) < now;
                  return (
                    <li key={e.id} className={`flex gap-3 px-4 py-2 text-sm ${past ? 'opacity-40' : ''}`}>
                      <span className="font-mono text-xs text-ink-muted tabular-nums pt-0.5">{timeOf(e.start_time)}</span>
                      <span className="text-ink min-w-0">{e.title}</span>
                    </li>
                  );
                })}
              </ul>
            )}
          </Panel>
          <CountdownSection now={now} />
        </div>
      </div>

      {logging && (
        <AmountDialog
          habit={logging}
          onClose={() => setLogging(null)}
          onSubmit={async (id, amount, mode) => {
            const before = logging.amount_today ?? logging.amount_this_period ?? 0;
            const updated = await api.logHabitAmount(id, { amount, mode });
            say(logged(logging, updated, before));
            await Promise.all([onRefreshHabits(), onRefreshAccount()]);
          }}
        />
      )}
    </div>
  );
}

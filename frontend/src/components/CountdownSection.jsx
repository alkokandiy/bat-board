import React, { useState, useEffect, useMemo } from 'react';
import { Plus, Trash2 } from 'lucide-react';
import { api } from '../utils/api.js';
import { migrateOnce } from '../utils/migrateLocalStorage.js';
import { Panel, Button, Field, IconButton, fieldClass } from './ui';

const LEGACY_KEY = 'bat_countdown_goals';
const MIGRATED_FLAG = 'bat_countdown_migrated';

// Written out, because Tailwind reads the source for whole class names.
// These were built as `text-${color}`, so `text-blue-400` and
// `text-amber-400` appeared nowhere it could see them and were stripped from
// the stylesheet entirely — two of the three default labels have been
// rendering with no colour at all.
const TONES = {
  self: 'text-signal-self',
  steady: 'text-signal-steady',
  warn: 'text-signal-warn',
  late: 'text-signal-late',
};

/**
 * How long is left, in the unit that means something at that distance.
 *
 * These ran to the second. Nobody plans in seconds, and a page of digits
 * that never stops moving pulls the eye off the one thing that has changed.
 */
export function timeLeft(target, now) {
  const minutes = Math.floor((new Date(target).getTime() - now) / 60000);
  if (minutes < 0) return null;
  if (minutes < 60) return `${minutes}m`;
  if (minutes < 48 * 60) return `${Math.floor(minutes / 60)}h`;
  return `${Math.floor(minutes / 1440)} days`;
}

function fromServer(c) {
  return { id: c.id, label: c.title, target: c.target_date };
}

// Sunday 23:59, to match the Monday-first week the calendar draws. The old
// arithmetic was `date + (7 - getDay())`, which on a Sunday pointed at NEXT
// Sunday — "end of week" read as seven days away on the day it was due.
export function endOfWeek(from) {
  const d = new Date(from);
  d.setDate(d.getDate() + ((7 - d.getDay()) % 7));
  d.setHours(23, 59, 59, 999);
  return d;
}

export default function CountdownSection({ now: given }) {
  const [goals, setGoals] = useState([]);
  const [newLabel, setNewLabel] = useState('');
  const [newTarget, setNewTarget] = useState('');
  const [error, setError] = useState(null);
  const [adding, setAdding] = useState(false);
  // Home hands down its own clock, so the page has one and not two.
  const now = (given || new Date()).getTime();

  // One-time legacy migration, then load from the API.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        await migrateOnce({
          legacyKey: LEGACY_KEY,
          flagKey: MIGRATED_FLAG,
          toPayload: (g) => ({ title: g.label, target_date: g.target }),
          upload: (payload) => api.createCountdown(payload),
        });
      } catch {
        // Migration failed partway: flag not set, retries next load.
      }
      try {
        const data = await api.getCountdowns();
        if (!cancelled) setGoals((data || []).map(fromServer));
      } catch {
        // Offline/backend down: keep empty list rather than crashing.
      }
    })();
    return () => { cancelled = true; };
  }, []);

  const addGoal = async () => {
    if (!newLabel.trim() || !newTarget) return;
    setError(null);
    try {
      const created = await api.createCountdown({
        title: newLabel.trim(),
        // datetime-local has no timezone; interpret as local time.
        target_date: new Date(newTarget).toISOString(),
      });
      setGoals(prev => [...prev, fromServer(created)]);
      setNewLabel('');
      setNewTarget('');
      setAdding(false);
    } catch (err) {
      // It used to fail in complete silence — you typed a goal, pressed Add,
      // and nothing happened or appeared.
      setError(err.message || 'Could not save that goal.');
    }
  };

  const deleteGoal = async (id) => {
    setGoals(prev => prev.filter(g => g.id !== id));
    try {
      await api.deleteCountdown(id);
    } catch {
      // Optimistic removal stands; next load re-syncs from the server.
    }
  };

  const defaults = useMemo(() => {
    const d = new Date(now);
    return [
      { target: endOfWeek(d).toISOString(), short: 'week', tone: 'steady' },
      { target: new Date(d.getFullYear(), d.getMonth() + 1, 0, 23, 59, 59, 999).toISOString(), short: 'month', tone: 'warn' },
      { target: new Date(d.getFullYear(), 11, 31, 23, 59, 59, 999).toISOString(), short: 'year', tone: 'late' },
    ];
    // Recomputed only when the day changes, not every minute.
  }, [new Date(now).toDateString()]);

  const ordered = [...goals].sort((a, b) => new Date(a.target) - new Date(b.target));

  return (
    <Panel
      title="Counting down"
      action={(
        <IconButton label={adding ? 'Close' : 'Add a countdown'} icon={Plus} aria-expanded={adding}
          className={adding ? 'rotate-45' : ''} onClick={() => setAdding((v) => !v)} />
      )}
      bodyClassName="py-2"
    >
      {adding && (
        <div className="px-4 pb-3 pt-1 space-y-3">
          {error && (
            <div role="alert" className="rounded-chip bg-signal-late/10 ring-1 ring-signal-late/30 px-3 py-2 text-[11px] text-signal-late">
              {error}
            </div>
          )}
          <Field label="What for">
            <input type="text" value={newLabel} onChange={e => setNewLabel(e.target.value)}
              onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); addGoal(); } }}
              placeholder="Thesis hand-in" className={fieldClass} />
          </Field>
          <Field label="When">
            <input type="datetime-local" value={newTarget} onChange={e => setNewTarget(e.target.value)}
              className={fieldClass} />
          </Field>
          <Button tone="self" onClick={addGoal} disabled={!newLabel.trim() || !newTarget} className="w-full">
            Add
          </Button>
        </div>
      )}

      <ul>
        {ordered.map((g) => {
          const left = timeLeft(g.target, now);
          return (
            <li key={g.id} className="flex items-center gap-2 pl-4 pr-2 py-1 text-sm">
              <span className="flex-1 min-w-0 text-ink">{g.label}</span>
              {left
                ? <span className="font-mono text-xs text-signal-self tabular-nums whitespace-nowrap">{left}</span>
                : <span className="text-xs text-signal-good">Passed</span>}
              <IconButton label={`Delete "${g.label}"`} icon={Trash2} tone="danger" size={12}
                onClick={() => deleteGoal(g.id)} />
            </li>
          );
        })}
      </ul>

      <p className="flex flex-wrap gap-x-3 gap-y-1 px-4 py-2 text-xs">
        <span className="text-ink-faint">Left in the</span>
        {defaults.map((d) => (
          <span key={d.short} className={TONES[d.tone]}>
            {d.short} <span className="font-mono text-ink-muted tabular-nums">{timeLeft(d.target, now)}</span>
          </span>
        ))}
      </p>
    </Panel>
  );
}

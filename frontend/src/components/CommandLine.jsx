import React, { useEffect, useMemo, useRef, useState } from 'react';
import { ArrowRight, Bot, Flame, Library, ListChecks, NotebookText, Plus, Search, Timer } from 'lucide-react';
import { api } from '../utils/api.js';
import { parseCapture } from '../utils/capture.js';
import { dayLabel, openMissions } from '../utils/today.js';

const matches = (text, words) => {
  const hay = String(text || '').toLowerCase();
  return words.every((w) => hay.includes(w));
};

/**
 * Everything the line could mean, best guess first.
 *
 * Going and finding come before making, so Enter on a word that already
 * exists opens the thing rather than creating a second one. Adding and
 * asking are always there at the end: whatever is typed, something can be
 * done with it.
 */
export function buildCommands({ query, places, missions, habits, notes, materials, now = new Date() }) {
  const text = query.trim().replace(/\s+/g, ' ');
  const go = places.map((p) => ({ key: `go-${p.id}`, kind: 'go', id: p.id, title: p.label, hint: 'Go', icon: ArrowRight, also: p.also }));
  if (!text) return go;

  const lower = text.toLowerCase();
  const focusing = lower.match(/^focus (?:on )?(.+)$/);
  const words = (focusing ? focusing[1] : lower).split(' ');
  const foundMissions = openMissions(missions).filter((m) => matches(m.title, words)).slice(0, 6);
  const foundHabits = habits.filter((h) => !h.is_over && matches(h.name, words)).slice(0, 4);

  if (focusing) {
    const target = (kind) => (x) => ({
      key: `focus-${kind}-${x.id}`, kind: 'focus', on: kind, id: x.id,
      title: `Focus on ${x.title || x.name}`, hint: 'Start', icon: Timer,
    });
    const found = [...foundMissions.map(target('mission')), ...foundHabits.map(target('habit'))];
    if (found.length) return found;
  }

  const open = (kind, icon, hint) => (x) => ({
    key: `${kind}-${x.id}`, kind: 'open', what: kind, id: x.id,
    title: x.title || x.name || 'Untitled', hint: typeof hint === 'function' ? hint(x) : hint, icon,
  });
  const read = parseCapture(text, now);

  return [
    ...go.filter((p) => [p.title, ...(p.also || [])].some((n) => n.toLowerCase().startsWith(lower))),
    ...foundMissions.map(open('mission', ListChecks, (m) => dayLabel(m.due_date, now))),
    ...foundHabits.map(open('habit', Flame, 'Habit')),
    ...materials.filter((m) => matches(`${m.title} ${m.author || ''}`, words)).slice(0, 4)
      .map(open('material', Library, 'Library')),
    ...notes.filter((n) => matches(`${n.title} ${n.body || ''}`, words)).slice(0, 4)
      .map(open('note', NotebookText, 'Note')),
    { key: 'add', kind: 'add', read, title: `Add “${read.title}”`, hint: dayLabel(read.due_date, now), icon: Plus },
    { key: 'ask', kind: 'ask', text, title: `Ask Alfred “${text}”`, hint: 'Alfred', icon: Bot },
  ];
}

/** One line that finds, goes, adds and asks. Ctrl/Cmd+K, `/`, or the header. */
export default function CommandLine({
  places, missions, habits, onClose, onGo, onOpen, onFocusOn, onCapture, onAsk,
}) {
  const [query, setQuery] = useState('');
  const [index, setIndex] = useState(0);
  const [notes, setNotes] = useState([]);
  const [materials, setMaterials] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const input = useRef(null);
  const list = useRef(null);

  useEffect(() => {
    const before = document.activeElement;
    input.current?.focus();
    return () => before?.focus?.();
  }, []);

  // Fetched on opening, not at boot: most sessions never search, and stale
  // results are worse than ones that arrive a moment after the typing.
  useEffect(() => {
    let live = true;
    const load = async (get, set) => {
      try { const got = await get(); if (live) set(got || []); } catch { /* the rest still works */ }
    };
    load(() => api.getNotes('', '', 'mine'), setNotes);
    load(() => api.getMaterials(), setMaterials);
    return () => { live = false; };
  }, []);

  const commands = useMemo(
    () => buildCommands({ query, places, missions, habits, notes, materials }),
    [query, places, missions, habits, notes, materials]);
  // Results arrive while somebody is choosing, so the choice is clamped
  // rather than trusted.
  const at = Math.min(index, commands.length - 1);

  useEffect(() => {
    list.current?.querySelector('[aria-selected="true"]')?.scrollIntoView?.({ block: 'nearest' });
  }, [at]);

  const run = async (c) => {
    if (!c || busy) return;
    if (c.kind === 'add') {
      setBusy(true);
      setError(null);
      try {
        await onCapture(c.read);
        onClose();
      } catch (err) {
        setError(err.message || 'That did not save.');
        setBusy(false);
      }
      return;
    }
    onClose();
    if (c.kind === 'go') onGo(c.id);
    else if (c.kind === 'open') onOpen(c.what, c.id);
    else if (c.kind === 'focus') onFocusOn(c.on, c.id);
    else onAsk(c.text);
  };

  const onKeyDown = (e) => {
    // Enter while composing accepts the suggestion, not the command.
    if (e.nativeEvent.isComposing) return;
    const move = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (move) {
      e.preventDefault();
      setIndex((at + move + commands.length) % commands.length);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      run(commands[at]);
    } else if (e.key === 'Escape') {
      e.preventDefault();
      onClose();
    } else if (e.key === 'Tab') {
      // The input is the only stop in here; Tab would leave for the page
      // behind the sheet.
      e.preventDefault();
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/70 backdrop-blur-sm sm:pt-[12vh]"
      onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label="Command line"
        onClick={(e) => e.stopPropagation()}
        className="w-full sm:max-w-xl bg-bat-surface ring-1 ring-bat-line-strong shadow-lift
          sm:rounded-card overflow-hidden animate-rise-in">
        <div className="pt-safe">
          <div className="flex items-center gap-3 px-4 border-b border-white/[0.06]">
            <Search size={16} className="text-ink-faint shrink-0" aria-hidden="true" />
            <input
              ref={input}
              value={query}
              onChange={(e) => { setQuery(e.target.value); setIndex(0); setError(null); }}
              onKeyDown={onKeyDown}
              role="combobox"
              aria-expanded="true"
              aria-controls="command-results"
              aria-activedescendant={commands[at] ? `command-${commands[at].key}` : undefined}
              aria-label="Find, go, add or ask"
              placeholder="Find, go, add or ask"
              maxLength={200}
              autoComplete="off"
              className="flex-1 min-w-0 h-14 bg-transparent text-ink placeholder:text-ink-faint focus:outline-none"
            />
            <button type="button" onClick={onClose} tabIndex={-1}
              className="touch-target text-xs text-ink-faint hover:text-ink">Close</button>
          </div>
        </div>
        {error && <p role="alert" className="px-4 pt-3 text-xs text-signal-late">{error}</p>}
        <ul ref={list} id="command-results" role="listbox" aria-label="Results"
          className="max-h-[55dvh] overflow-y-auto py-2">
          {commands.map((c, i) => (
            <li key={c.key} id={`command-${c.key}`} role="option" aria-selected={i === at}
              onMouseMove={() => { if (i !== index) setIndex(i); }}
              onClick={() => run(c)}
              className={`flex items-center gap-3 px-4 min-h-[44px] cursor-pointer text-sm
                ${i === at ? 'bg-bat-raised text-ink' : 'text-ink-muted'}`}>
              <c.icon size={15} aria-hidden="true"
                className={`shrink-0 ${i === at ? 'text-signal-self' : 'text-ink-faint'}`} />
              <span className="flex-1 min-w-0 truncate">{c.title}</span>
              <span className="text-xs text-ink-faint shrink-0">{c.hint}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

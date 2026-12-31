import React, { useCallback, useEffect, useState } from 'react';
import { ArrowUpRight, Loader2, X } from 'lucide-react';
import { api } from '../utils/api.js';
import { Button, IconButton, Panel, fieldClass } from './ui';

const POLL_MS = 15 * 1000;

const LEAD = {
  done: null,
  question: 'He needs to know:',
  declined: "He can't do this one.",
  failed: 'This did not get done.',
};

function Answer({ job, onSend }) {
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const send = async (e) => {
    e.preventDefault();
    if (!text.trim() || busy) return;
    setBusy(true);
    await onSend(text.trim());
    setBusy(false);
  };
  return (
    <form onSubmit={send} className="mt-2 flex gap-2">
      <input value={text} onChange={(e) => setText(e.target.value)} maxLength={2000}
        aria-label={`Answer for "${job.title}"`} placeholder="Your answer"
        className={`${fieldClass} flex-1 min-w-0`} />
      <Button size="sm" type="submit" disabled={busy || !text.trim()}>Send</Button>
    </form>
  );
}

/**
 * What Alfred is making, and what he has finished.
 *
 * Not on the page at all when there is neither: an empty box about work
 * nobody asked for is one more thing to look past.
 */
export default function AlfredWork({ onOpen }) {
  const [work, setWork] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    try {
      setWork(await api.getAlfredWork());
    } catch {
      // Whatever was last known stays. A first load that fails shows nothing,
      // because there may be nothing to say.
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  // Only while something is being made. An idle home has nothing to wait for.
  const waiting = (work?.doing.length || 0) > 0;
  useEffect(() => {
    if (!waiting) return undefined;
    const id = setInterval(load, POLL_MS);
    return () => clearInterval(id);
  }, [waiting, load]);

  const change = async (run) => {
    setError(null);
    try {
      await run();
      await load();
    } catch (err) {
      setError(err.message || 'That did not save.');
    }
  };

  const open = (job) => {
    // Not awaited: reading it matters more than recording that it was read.
    api.seenAlfredWork(job.id).catch(() => {});
    onOpen('note', job.note_id);
  };

  if (!work || (!waiting && work.ready.length === 0)) return null;

  return (
    <Panel title="From Alfred" bodyClassName="">
      <ul className="divide-y divide-white/[0.04]">
        {work.ready.map((job) => (
          <li key={job.id} className="flex items-center gap-3 px-4 py-3">
            <div className="flex-1 min-w-0">
              <span className="block text-sm font-semibold text-ink break-words">{job.title}</span>
              <span className="block text-xs text-ink-muted mt-0.5 break-words">
                {[LEAD[job.status], job.summary].filter(Boolean).join(' ')}
              </span>
              {job.status === 'question' && (
                <Answer job={job} onSend={(said) => change(() => api.redoAlfredWork(job.id, said))} />
              )}
            </div>
            {job.status === 'done' && job.note_id && (
              <Button size="sm" onClick={() => open(job)} aria-label={`Open "${job.title}"`}>
                <ArrowUpRight size={14} aria-hidden="true" /> Open
              </Button>
            )}
            {job.status === 'failed' && (
              <Button size="sm" onClick={() => change(() => api.redoAlfredWork(job.id))}
                aria-label={`Try "${job.title}" again`}>
                Try again
              </Button>
            )}
            <IconButton label={`Put away "${job.title}"`} icon={X} size={15}
              onClick={() => change(() => api.seenAlfredWork(job.id))} />
          </li>
        ))}
        {work.doing.map((job) => (
          <li key={job.id} className="flex items-center gap-3 px-4 py-3">
            <Loader2 size={16} aria-hidden="true" className="shrink-0 text-signal-self motion-safe:animate-spin" />
            <div className="flex-1 min-w-0">
              <span className="block text-sm text-ink break-words">{job.title}</span>
              <span className="block text-xs text-ink-muted mt-0.5">
                {job.status === 'running' ? 'Working on it' : 'Next in line'}
              </span>
            </div>
            <Button size="sm" onClick={() => change(() => api.stopAlfredWork(job.id))}
              aria-label={`Stop "${job.title}"`}>
              Stop
            </Button>
          </li>
        ))}
      </ul>
      {error && <p role="alert" className="px-4 pb-3 text-xs text-signal-late">{error}</p>}
    </Panel>
  );
}

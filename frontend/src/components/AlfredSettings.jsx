import React, { useCallback, useEffect, useState } from 'react';
import { api } from '../utils/api';

const HEADING = 'text-[10px] font-mono uppercase tracking-[0.14em] text-ink-muted mb-2';
const SHOWN = 5;

const BY = { auto: 'by himself', button: 'you tapped', chat: 'you asked' };

const when = (iso) => new Date(iso).toLocaleString([], {
  day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit',
});

function Switch({ on, busy, onChange, title, children }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      aria-label={title}
      disabled={busy}
      onClick={() => onChange(!on)}
      className="w-full flex items-start justify-between gap-4 py-2.5 min-h-[44px] text-left disabled:opacity-60"
    >
      <span className="min-w-0">
        <span className="block text-sm text-ink">{title}</span>
        <span className="block text-xs text-ink-muted mt-0.5">{children}</span>
      </span>
      <span
        aria-hidden="true"
        className={`relative shrink-0 mt-0.5 w-10 h-6 rounded-full transition-colors ${
          on ? 'bg-signal-self' : 'bg-bat-raised ring-1 ring-bat-line'}`}
      >
        <span className={`absolute top-1 w-4 h-4 rounded-full transition-all ${
          on ? 'left-5 bg-bat-bg' : 'left-1 bg-ink-muted'}`} />
      </span>
    </button>
  );
}

/** How far Alfred may go by himself, and everything he changed. */
export default function AlfredSettings() {
  const [settings, setSettings] = useState(null);
  const [actions, setActions] = useState(null);
  const [showAll, setShowAll] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [note, setNote] = useState(null);

  const [regular, setRegular] = useState([]);

  const loadActions = useCallback(
    () => api.getAlfredActions().then(setActions), []);

  useEffect(() => {
    api.getAlfredSettings().then(setSettings)
      .catch(() => setError('Could not load these settings. Reload to try again.'));
    loadActions().catch(() => setError('Could not load what Alfred did. Reload to try again.'));
    api.getAlfredWork().then((w) => setRegular(w.regular))
      .catch(() => setError('Could not load his regular jobs. Reload to try again.'));
  }, [loadActions]);

  const stopRegular = async (job) => {
    setBusy(true);
    setError(null);
    try {
      await api.stopRegularWork(job.id);
      setRegular((all) => all.filter((r) => r.id !== job.id));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const change = async (patch) => {
    setBusy(true);
    setError(null);
    try {
      setSettings(await api.updateAlfredSettings(patch));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const undo = async (id) => {
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      const out = await api.undoAlfredAction(id);
      if (out.left_alone.length) {
        setNote(`You changed ${out.left_alone.join(', ')} since, so it was left alone.`);
      }
      await loadActions();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const shown = actions ? (showAll ? actions : actions.slice(0, SHOWN)) : [];

  return (
    <div className="mt-5 pt-4 border-t border-white/[0.04]" data-testid="alfred-settings">
      <h3 className={HEADING}>How far he can go</h3>
      {settings && (
        <div className="divide-y divide-white/[0.04]">
          <Switch title="Sort small late things himself" on={settings.acts_alone}
                  busy={busy} onChange={(v) => change({ acts_alone: v })}>
            Moves up to two small late missions a day to a free day and tells you.
            Never high or critical ones. He never deletes anything.
          </Switch>
          <Switch title="Work while I sleep" on={settings.works_overnight}
                  busy={busy} onChange={(v) => change({ works_overnight: v })}>
            Each night he picks one mission that is writing, research or planning,
            does it, and has it ready in the morning. It uses your AI key. He sends
            and buys nothing.
          </Switch>
          <Switch title="Message me first" on={settings.check_ins}
                  busy={busy} onChange={(v) => change({ check_ins: v })}>
            One short check-in a day at most, when something needs you. Your
            briefings and reminders arrive either way.
          </Switch>
        </div>
      )}

      {regular.length > 0 && (
        <div className="mt-4">
          <h3 className={HEADING}>His regular jobs</h3>
          <ul className="divide-y divide-white/[0.04]">
            {regular.map((job) => (
              <li key={job.id} className="flex items-center justify-between gap-3 py-2">
                <span className="min-w-0">
                  <span className="block text-sm text-ink break-words">{job.title}</span>
                  <span className="block text-[11px] text-ink-muted">{job.days}, {job.at}</span>
                </span>
                <button type="button" disabled={busy} onClick={() => stopRegular(job)}
                        aria-label={`Stop: ${job.title}`}
                        className="shrink-0 min-h-[44px] px-3 text-xs font-bold text-ink-muted hover:text-signal-late disabled:opacity-50">
                  Stop
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

      {actions && (
        <div className="mt-4">
          <h3 className={HEADING}>What he changed</h3>
          {actions.length === 0 ? (
            <p className="text-xs text-ink-muted">Nothing yet. Every change shows up here with an Undo.</p>
          ) : (
            <ul className="divide-y divide-white/[0.04]">
              {shown.map((a) => (
                <li key={a.id} className="flex items-center justify-between gap-3 py-2">
                  <span className="min-w-0">
                    <span className={`block text-sm break-words ${a.undone ? 'text-ink-faint line-through' : 'text-ink'}`}>
                      {a.said}
                    </span>
                    <span className="block text-[11px] text-ink-muted">
                      {when(a.at)}, {BY[a.origin] || a.origin}
                    </span>
                  </span>
                  {a.undone ? (
                    <span className="text-xs text-ink-faint shrink-0">Undone</span>
                  ) : (
                    <button type="button" disabled={busy} onClick={() => undo(a.id)}
                            aria-label={`Undo: ${a.said}`}
                            className="shrink-0 min-h-[44px] px-3 text-xs font-bold text-signal-self hover:brightness-110 disabled:opacity-50">
                      Undo
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
          {actions.length > SHOWN && (
            <button type="button" onClick={() => setShowAll((v) => !v)}
                    className="mt-1 min-h-[44px] text-xs text-ink-muted hover:text-ink">
              {showAll ? 'Show fewer' : `Show all ${actions.length}`}
            </button>
          )}
        </div>
      )}
      {note && <p className="text-xs text-ink-muted mt-2">{note}</p>}
      {error && <p role="alert" className="text-xs text-signal-late mt-2">{error}</p>}
    </div>
  );
}

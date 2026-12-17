import React, { useState, useEffect, useRef } from 'react';
import { Bot, Minus, X, Plus, MessageSquare, Settings, Pencil, Trash2, Check } from 'lucide-react';
import { api } from '../utils/api.js';

const PROVIDERS = ['gemini', 'anthropic', 'openai', 'deepseek', 'kimi'];
const MODEL_HINTS = {
  gemini: 'gemini-3.1-flash-lite',
  anthropic: 'claude-sonnet-5',
  openai: 'gpt-5.6',
  deepseek: 'deepseek-chat',
  kimi: 'kimi-k3',
};

/**
 * Floating Alfred companion: present on every tab, bottom-right.
 * Multi-session chat: session list sidebar, new chat, load messages.
 * Conversation state persists across tab switches while mounted.
 */
function greeting(account) {
  const hour = new Date().getHours();
  const part = hour < 5 ? 'evening' : hour < 12 ? 'morning' : hour < 18 ? 'afternoon' : 'evening';
  const address = account?.alfred_address?.trim() || account?.username;
  return `Good ${part}${address ? `, ${address}` : ''}. The books are open — what shall we log?`;
}

export default function AlfredWidget({ account }) {
  const [open, setOpen] = useState(false);
  const [minimized, setMinimized] = useState(false);
  // A 56px circle pinned over the bottom-right corner covers whatever is
  // in that corner — an amount in the stats list, the bin on a ledger
  // row, the third soundtrack. It cannot be moved somewhere harmless,
  // because every screen puts something different there. So it gets out
  // of the way while you are reading and comes back when you stop: going
  // DOWN a list is reading, coming back UP is looking for a control.
  const [tucked, setTucked] = useState(false);
  const [sessions, setSessions] = useState([]);

  const [activeSessionId, setActiveSessionId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);

  // The panel scrolls `main`, not the window, so that is what to listen to.
  useEffect(() => {
    const el = typeof document !== 'undefined' && document.querySelector('main');
    if (!el || typeof el.addEventListener !== 'function') return undefined;
    let last = el.scrollTop;
    const onScroll = () => {
      const now = el.scrollTop;
      // A threshold, or the button flickers on the small bounce that any
      // tap near the edge of a list produces.
      if (Math.abs(now - last) < 12) return;
      setTucked(now > last && now > 80);
      last = now;
    };
    el.addEventListener('scroll', onScroll, { passive: true });
    return () => el.removeEventListener('scroll', onScroll);
  }, []);
  const [showSidebar, setShowSidebar] = useState(false);
  const [showSettings, setShowSettings] = useState(false);
  const [providerStatus, setProviderStatus] = useState(null);
  const [provProvider, setProvProvider] = useState('gemini');
  const [provModel, setProvModel] = useState('');
  const [provKey, setProvKey] = useState('');
  const [provTest, setProvTest] = useState(null); // {ok, message, fingerprint}
  const [provBusy, setProvBusy] = useState(false);
  const bottomRef = useRef(null);
  const loadedRef = useRef(false);
  // Which conversation is on screen right now; a reply that arrives after the
  // user switched conversations must not be appended to the other one.
  const activeSessionRef = useRef(null);
  useEffect(() => { activeSessionRef.current = activeSessionId; }, [activeSessionId]);

  const [editingId, setEditingId] = useState(null);
  const [editTitle, setEditTitle] = useState('');

  // Open the most recent conversation, or start one when there are none.
  const loadSessions = async () => {
    try {
      const s = await api.getAlfredSessions();
      setSessions(s);
      if (s.length > 0) {
        await selectSession(s[0].id);
      } else {
        await newChat();
      }
    } catch {
      setMessages([{ role: 'alfred', text: greeting(account) }]);
    }
  };

  // Load sessions on first open
  useEffect(() => {
    if (!open || loadedRef.current) return;
    loadedRef.current = true;
    loadSessions();
  }, [open]);

  // "Reset Alfred" in Profile wipes every conversation: drop the stale view.
  useEffect(() => {
    const onReset = () => {
      setSessions([]);
      setActiveSessionId(null);
      setMessages([]);
      loadedRef.current = false;
      if (open) {
        loadedRef.current = true;
        loadSessions();
      }
    };
    window.addEventListener('alfred:reset', onReset);
    return () => window.removeEventListener('alfred:reset', onReset);
  }, [open]);

  useEffect(() => {
    if (open && !minimized) bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, sending, open, minimized]);

  const selectSession = async (id) => {
    setActiveSessionId(id);
    setShowSidebar(false);
    try {
      const msgs = await api.getAlfredSessionMessages(id);
      setMessages(msgs.length
        ? msgs.map(m => ({ role: m.role === 'assistant' ? 'alfred' : 'user', text: m.content }))
        : [{ role: 'alfred', text: greeting(account) }]);
    } catch {
      setMessages([]);
    }
  };

  const newChat = async () => {
    try {
      const created = await api.createAlfredSession('New conversation');
      setSessions(prev => [{ id: created.id, title: created.title, updated_at: new Date().toISOString() }, ...prev]);
      setActiveSessionId(created.id);
      setShowSidebar(false);
      setMessages([{ role: 'alfred', text: greeting(account) }]);
    } catch {}
  };

  const startRename = (s) => {
    setEditingId(s.id);
    setEditTitle(s.title || '');
  };

  const commitRename = async () => {
    const id = editingId;
    const title = editTitle.trim();
    setEditingId(null);
    if (!id || !title) return;
    try {
      const saved = await api.renameAlfredSession(id, title);
      setSessions(prev => prev.map(s => (s.id === id ? { ...s, title: saved.title } : s)));
    } catch {}
  };

  const deleteChat = async (s) => {
    if (!window.confirm(`Delete "${s.title || 'Untitled'}"? This conversation will be permanently removed.`)) return;
    try {
      await api.deleteAlfredSession(s.id);
    } catch {
      return;
    }
    setSessions(prev => prev.filter(x => x.id !== s.id));
    // Deleting the open conversation starts a fresh one.
    if (s.id === activeSessionId) await newChat();
  };

  const loadProviderStatus = async () => {
    try {
      setProviderStatus(await api.getAlfredProvider());
    } catch {
      setProviderStatus(null);
    }
  };

  const openSettings = async () => {
    setShowSettings(v => !v);
    setProvTest(null);
    await loadProviderStatus();
  };

  const provFingerprint = `${provProvider}|${provModel.trim()}|${provKey.trim()}`;
  const testPassedCurrent = provTest?.ok && provTest?.fingerprint === provFingerprint;

  const testProvider = async () => {
    if (!provModel.trim() || !provKey.trim() || provBusy) return;
    setProvBusy(true);
    setProvTest(null);
    try {
      const res = await api.testAlfredProvider(provProvider, provModel.trim(), provKey.trim());
      setProvTest({ ...res, fingerprint: provFingerprint });
    } catch (err) {
      setProvTest({ ok: false, message: err.message, fingerprint: provFingerprint });
    } finally {
      setProvBusy(false);
    }
  };

  const saveProvider = async () => {
    if (!testPassedCurrent || provBusy) return;
    setProvBusy(true);
    try {
      const res = await api.saveAlfredProvider(provProvider, provModel.trim(), provKey.trim());
      setProviderStatus(res);
      setProvKey('');
      setProvTest(null);
    } catch (err) {
      setProvTest({ ok: false, message: err.message, fingerprint: provFingerprint });
    } finally {
      setProvBusy(false);
    }
  };

  const removeProvider = async () => {
    if (provBusy) return;
    setProvBusy(true);
    try {
      setProviderStatus(await api.deleteAlfredProvider());
    } catch {} finally {
      setProvBusy(false);
    }
  };

  const send = async () => {
    const text = input.trim();
    if (!text || sending || !activeSessionId) return;
    const sessionId = activeSessionId;
    setInput('');
    setMessages(prev => [...prev, { role: 'user', text }]);
    setSending(true);
    try {
      const res = await api.sendAlfredMessage(text, sessionId);
      if (activeSessionRef.current === sessionId) {
        setMessages(prev => [...prev, { role: 'alfred', text: res.reply }]);
      }
      // Refresh session list (title may have been auto-set)
      const s = await api.getAlfredSessions();
      setSessions(s);
    } catch (err) {
      if (activeSessionRef.current === sessionId) {
        setMessages(prev => [...prev, { role: 'alfred', text: `The line went dead: ${err.message}` }]);
      }
    } finally {
      setSending(false);
    }
  };

  if (!open) {
    return (
      <button
        onClick={() => { setOpen(true); setMinimized(false); }}
        title="Summon Alfred"
        aria-label="Summon Alfred"
        className={`fixed bottom-20 mb-safe sm:bottom-6 sm:mb-0 right-4 sm:right-6 z-40
          w-14 h-14 rounded-full bg-signal-self text-bat-bg flex items-center justify-center
          shadow-lg hover:brightness-110 transition-all duration-300 ease-soft
          ${tucked ? 'translate-y-28 sm:translate-y-0 opacity-0 sm:opacity-100 pointer-events-none sm:pointer-events-auto' : ''}`}
      >
        <Bot size={26} />
      </button>
    );
  }

  if (minimized) {
    return (
      <button
        onClick={() => setMinimized(false)}
        className={`fixed bottom-20 mb-safe sm:bottom-6 sm:mb-0 right-4 sm:right-6 z-40
          px-4 py-2.5 rounded-full bg-bat-surface border border-signal-self/40
          text-signal-self text-xs font-mono tracking-widest hover:border-signal-self
          transition-all duration-300 ease-soft flex items-center gap-2
          ${tucked ? 'translate-y-28 sm:translate-y-0 opacity-0 sm:opacity-100 pointer-events-none sm:pointer-events-auto' : ''}`}
      >
        <Bot size={16} /> ALFRED
      </button>
    );
  }

  const activeSession = sessions.find(s => s.id === activeSessionId);

  return (
    // On a phone this used to be a 22rem card floating over a 24rem screen
    // with its bottom edge under the home indicator. It now fills the width,
    // sits above the tab bar, and pays back the safe-area inset.
    <div className="fixed z-40 flex flex-col overflow-hidden
      bg-bat-surface border border-bat-line shadow-2xl
      inset-x-2 bottom-20 mb-safe rounded-2xl max-h-[70dvh]
      sm:inset-x-auto sm:right-6 sm:bottom-6 sm:w-[22rem] sm:h-[28rem]
      sm:max-h-[calc(100dvh-6rem)] sm:rounded-xl">
      {/* Header */}
      <div className="shrink-0 flex items-center justify-between px-4 py-2.5 border-b border-bat-line bg-bat-raised">
        <div className="flex items-center gap-2 text-signal-self">
          <Bot size={16} />
          <span className="text-xs font-mono tracking-widest">ALFRED</span>
          {activeSession && (
            <span className="text-[10px] text-ink-faint font-body truncate max-w-[120px]">
              {activeSession.title}
            </span>
          )}
        </div>
        <div className="flex items-center gap-1">
          <button onClick={() => setShowSidebar(!showSidebar)} title="Conversations" className="p-1.5 text-ink-faint hover:text-signal-self transition">
            <MessageSquare size={14} />
          </button>
          <button onClick={openSettings} title="Model settings" className="p-1.5 text-ink-faint hover:text-signal-self transition">
            <Settings size={14} />
          </button>
          <button onClick={() => setMinimized(true)} title="Minimize" className="p-1.5 text-ink-faint hover:text-ink transition">
            <Minus size={14} />
          </button>
          <button onClick={() => setOpen(false)} title="Dismiss" className="p-1.5 text-ink-faint hover:text-signal-late transition">
            <X size={14} />
          </button>
        </div>
      </div>

      {/* Session sidebar */}
      {showSidebar && (
        <div className="shrink-0 border-b border-bat-line bg-bat-raised max-h-[14rem] overflow-y-auto">
          <div className="flex items-center justify-between px-3 py-2">
            <span className="text-[10px] font-mono text-ink-faint tracking-widest">CONVERSATIONS</span>
            <button onClick={newChat} className="p-1 text-signal-self hover:brightness-110 transition" title="New chat">
              <Plus size={12} />
            </button>
          </div>
          {sessions.length === 0 && (
            <div className="px-3 pb-2 text-[11px] text-ink-faint font-body">No conversations yet.</div>
          )}
          {sessions.map(s => (
            <div
              key={s.id}
              className={`group flex items-center gap-1 pr-1.5 transition ${
                s.id === activeSessionId
                  ? 'bg-signal-self/10 text-signal-self'
                  : 'text-ink-muted hover:bg-bat-line/50 hover:text-ink'
              }`}
            >
              {editingId === s.id ? (
                <form
                  onSubmit={e => { e.preventDefault(); commitRename(); }}
                  className="flex-1 min-w-0 flex items-center gap-1 px-3 py-1.5"
                >
                  <input
                    autoFocus
                    value={editTitle}
                    maxLength={80}
                    onChange={e => setEditTitle(e.target.value)}
                    onBlur={commitRename}
                    onKeyDown={e => { if (e.key === 'Escape') setEditingId(null); }}
                    className="flex-1 min-w-0 bg-bat-raised border border-bat-line rounded px-1.5 py-0.5 text-[12px] text-ink focus:outline-none focus:border-signal-self font-body"
                  />
                  <button type="submit" title="Save" className="p-1 text-ink-muted hover:text-signal-self">
                    <Check size={12} />
                  </button>
                </form>
              ) : (
                <>
                  <button
                    onClick={() => selectSession(s.id)}
                    className="flex-1 min-w-0 text-left px-3 py-1.5 text-[12px] font-body"
                  >
                    <div className="truncate">{s.title || 'Untitled'}</div>
                    <div className="text-[10px] text-ink-faint">{new Date(s.updated_at).toLocaleDateString()}</div>
                  </button>
                  <div className="flex items-center sm:opacity-0 sm:group-hover:opacity-100 sm:focus-within:opacity-100 transition">
                    <button onClick={() => startRename(s)} title="Rename" aria-label={`Rename ${s.title || 'conversation'}`} className="p-1 text-ink-faint hover:text-signal-self">
                      <Pencil size={12} />
                    </button>
                    <button onClick={() => deleteChat(s)} title="Delete" aria-label={`Delete ${s.title || 'conversation'}`} className="p-1 text-ink-faint hover:text-signal-late">
                      <Trash2 size={12} />
                    </button>
                  </div>
                </>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Provider settings */}
      {showSettings && (
        <div className="shrink-0 border-b border-bat-line bg-bat-raised px-3 py-2.5 space-y-2 max-h-[16rem] overflow-y-auto">
          <span className="text-[10px] font-mono text-ink-faint tracking-widest">MODEL SETTINGS</span>
          {providerStatus?.configured ? (
            <div className="space-y-2">
              <div className="text-[12px] font-body text-ink-muted">
                {providerStatus.provider} · <span className="text-ink-faint">{providerStatus.model_name}</span>
              </div>
              <div className="text-[11px] font-body text-ink-faint">Key stored — never shown again.</div>
              <button
                onClick={removeProvider}
                disabled={provBusy}
                className="px-3 py-1.5 border border-signal-late/40 text-signal-late rounded-lg text-[11px] font-mono tracking-widest hover:bg-signal-late/10 transition disabled:opacity-50"
              >
                REMOVE
              </button>
            </div>
          ) : (
            <div className="space-y-2">
              <select
                value={provProvider}
                onChange={e => { setProvProvider(e.target.value); setProvTest(null); }}
                className="w-full bg-bat-raised border border-bat-line rounded-lg px-2.5 py-1.5 text-[12px] text-ink focus:outline-none focus:border-signal-self font-body"
              >
                {PROVIDERS.map(p => <option key={p} value={p}>{p}</option>)}
              </select>
              <input
                type="text"
                value={provModel}
                onChange={e => setProvModel(e.target.value)}
                placeholder={MODEL_HINTS[provProvider]}
                className="w-full bg-bat-raised border border-bat-line rounded-lg px-2.5 py-1.5 text-[12px] text-ink placeholder-ink-faint focus:outline-none focus:border-signal-self font-body"
              />
              <input
                type="password"
                value={provKey}
                onChange={e => setProvKey(e.target.value)}
                placeholder="API key"
                autoComplete="off"
                className="w-full bg-bat-raised border border-bat-line rounded-lg px-2.5 py-1.5 text-[12px] text-ink placeholder-ink-faint focus:outline-none focus:border-signal-self font-body"
              />
              {provTest && (
                <div className={`text-[11px] font-body ${provTest.ok ? 'text-signal-good' : 'text-signal-late'}`}>
                  {provTest.ok ? '✓ ' : '✗ '}{provTest.message}
                </div>
              )}
              <div className="flex gap-2">
                <button
                  onClick={testProvider}
                  disabled={provBusy || !provModel.trim() || !provKey.trim()}
                  className="px-3 py-1.5 border border-bat-line text-ink-muted rounded-lg text-[11px] font-mono tracking-widest hover:border-signal-self transition disabled:opacity-50"
                >
                  TEST
                </button>
                <button
                  onClick={saveProvider}
                  disabled={!testPassedCurrent || provBusy}
                  title={testPassedCurrent ? 'Save tested key' : 'Test the key first'}
                  className="px-3 py-1.5 bg-signal-self text-bat-bg font-bold rounded-lg text-[11px] font-mono tracking-widest hover:brightness-110 transition disabled:opacity-50"
                >
                  SAVE
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Messages */}
      <div className="flex-1 overflow-y-auto p-3 space-y-2.5">
        {messages.map((m, i) => (
          <div key={i} className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}>
            <div
              className={`max-w-[85%] px-3 py-2 rounded-lg text-[13px] font-body leading-relaxed whitespace-pre-wrap ${
                m.role === 'user'
                  ? 'bg-signal-self/10 border border-signal-self/30 text-ink'
                  : 'bg-bat-raised border border-bat-line text-ink-muted'
              }`}
            >
              {m.text}
            </div>
          </div>
        ))}
        {sending && (
          <div className="flex justify-start">
            <div className="px-3 py-2 rounded-lg bg-bat-raised border border-bat-line text-[11px] text-ink-faint font-mono animate-pulse">
              Alfred is thinking...
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Input */}
      <div className="shrink-0 flex gap-2 p-3 border-t border-bat-line">
        <input
          type="text"
          value={input}
          onChange={e => setInput(e.target.value)}
          onKeyDown={e => { if (e.key === 'Enter') send(); }}
          placeholder="Ask Alfred..."
          maxLength={2000}
          disabled={sending || !activeSessionId}
          className="flex-1 bg-bat-raised border border-bat-line rounded-lg px-3 py-2 text-[13px] text-ink placeholder-ink-faint focus:outline-none focus:border-signal-self transition font-body disabled:opacity-50"
        />
        <button
          onClick={send}
          disabled={sending || !input.trim() || !activeSessionId}
          className="px-4 py-2 bg-signal-self text-bat-bg font-bold rounded-lg text-[11px] font-mono tracking-widest hover:brightness-110 transition disabled:opacity-50"
        >
          SEND
        </button>
      </div>
    </div>
  );
}

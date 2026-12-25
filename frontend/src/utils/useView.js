import { useCallback, useEffect, useRef, useState } from 'react';

export const VIEWS = ['dashboard', 'missions', 'habits', 'library', 'finance',
  'focus', 'calendar', 'notes', 'profile', 'debrief'];

function fromAddress() {
  const id = window.location.hash.replace(/^#\/?/, '');
  return VIEWS.includes(id) ? id : 'dashboard';
}

const addressOf = (view) => window.location.pathname + window.location.search
  + (view === 'dashboard' ? '' : `#/${view}`);

/**
 * Which screen is showing, kept in the address.
 *
 * It was component state and nothing else, so a reload on Money landed on
 * home and Back walked out of the app. A hash rather than a path because the
 * server has one page to serve, and this needs nothing from it.
 *
 * `held` pins the screen while a focus session is on it: the nav is hidden
 * there, so a stray Back would leave a running clock with no way to it.
 */
export function useView(held) {
  const [view, setView] = useState(fromAddress);
  const viewRef = useRef(view);
  viewRef.current = view;
  const heldRef = useRef(held);
  heldRef.current = held;

  const go = useCallback((next) => {
    if (next === viewRef.current) return;
    viewRef.current = next;
    window.history.pushState(null, '', addressOf(next));
    setView(next);
  }, []);

  // Something of ours for Back to land on. Opened straight at #/focus, the
  // entry behind it belongs to another page, and leaving for that fires no
  // popstate here to catch.
  useEffect(() => {
    if (held) window.history.pushState(null, '', addressOf(viewRef.current));
  }, [held]);

  useEffect(() => {
    const onMove = () => {
      if (heldRef.current) {
        window.history.pushState(null, '', addressOf(viewRef.current));
        return;
      }
      setView(fromAddress());
    };
    window.addEventListener('popstate', onMove);
    return () => window.removeEventListener('popstate', onMove);
  }, []);

  return [view, go];
}

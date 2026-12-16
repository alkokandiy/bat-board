import React, { useState, useEffect, useCallback } from 'react';
import { api } from '../utils/api';
import { FOCUS_MODE_LABELS } from '../utils/focusModes';
import { PageHeader } from './ui';

const TABS = [
  { key: 'overview', label: 'OVERVIEW' },
  { key: 'day', label: 'DAY' },
  { key: 'records', label: 'RECORDS' },
];

const PERIODS = [
  { key: 'day', label: 'DAY' },
  { key: 'week', label: 'WEEK' },
  { key: 'month', label: 'MONTH' },
  { key: 'year', label: 'YEAR' },
  { key: 'all', label: 'ALL' },
];

const TREND_GRANULARITIES = [
  { key: 'day', label: 'DAY' },
  { key: 'week', label: 'WEEK' },
  { key: 'month', label: 'MONTH' },
];

const WEEKDAY_HEADERS = ['M', 'T', 'W', 'T', 'F', 'S', 'S'];

const YELLOW = '#FFD700';
const AMBER = '#f59e0b';
const SLATE = '#64748b';
const RED = '#dc2626';
const TAG_PALETTE = ['#FFD700', '#f59e0b', '#eab308', '#fbbf24', '#a16207'];

const fmtDuration = (minutes) => {
  const m = minutes || 0;
  const h = Math.floor(m / 60);
  const mm = m % 60;
  if (h > 0) return `${h}h ${mm}m`;
  return `${mm}m`;
};

const toISODate = (d) => {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
};

const heatColor = (minutes) => {
  if (minutes <= 0) return 'bg-bat-raised';
  if (minutes <= 15) return 'bg-signal-self/20';
  if (minutes <= 30) return 'bg-signal-self/50';
  if (minutes <= 60) return 'bg-signal-self/75';
  return 'bg-signal-self';
};

const tabClass = (active) =>
  active
    ? 'px-3 py-1 rounded-chip text-[10px] font-mono uppercase tracking-widest bg-bat-raised text-ink shadow-tile ring-1 ring-bat-line-strong transition-all duration-200 ease-soft'
    : 'px-3 py-1 rounded-chip text-[10px] font-mono uppercase tracking-widest bg-transparent text-ink-faint ring-1 ring-transparent hover:text-ink-muted transition-all duration-200 ease-soft';

const BatIcon = () => (
  <svg width="14" height="8" viewBox="0 0 24 14" fill="#FFD700">
    <path d="M 12 0 C 10.5 2 7 2 4 0 C 2 2 0 6 0 9 C 3 9 6 7 8 5 C 9 8 11 12 12 14 C 13 12 15 8 16 5 C 18 7 21 9 24 9 C 24 6 22 2 20 0 C 17 2 13.5 2 12 0 Z" />
  </svg>
);

const Donut = ({ segments, size = 150, stroke = 18, centerText, centerSub }) => {
  const total = segments.reduce((a, s) => a + s.value, 0);
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  let offset = 0;
  return (
    <div className="flex flex-col items-center">
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`}>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="#1e293b" strokeWidth={stroke} />
        {total > 0 &&
          segments.map((seg, i) => {
            const len = (seg.value / total) * c;
            const el = (
              <circle
                key={i}
                cx={size / 2}
                cy={size / 2}
                r={r}
                fill="none"
                stroke={seg.color}
                strokeOpacity={seg.opacity ?? 1}
                strokeWidth={stroke}
                strokeDasharray={`${len} ${Math.max(0, c - len)}`}
                strokeDashoffset={-offset}
                transform={`rotate(-90 ${size / 2} ${size / 2})`}
              />
            );
            offset += len;
            return el;
          })}
        {centerText !== undefined && (
          <text
            x="50%"
            y="50%"
            textAnchor="middle"
            dominantBaseline="central"
            fontSize="18"
            fill="#f1f5f9"
            fontFamily="Share Tech Mono, monospace"
          >
            {centerText}
          </text>
        )}
        {centerSub && (
          <text
            x="50%"
            y="62%"
            textAnchor="middle"
            fontSize="9"
            fill="#64748b"
            fontFamily="Share Tech Mono, monospace"
          >
            {centerSub}
          </text>
        )}
      </svg>
    </div>
  );
};

// Bars read far more clearly at a glance than a curve, and an all-zero period
// shows a clean empty state instead of a flat bright line.
const TrendChart = ({ points }) => {
  const values = points.map((p) => p.minutes || 0);
  const maxVal = Math.max(...values, 0);
  const allZero = maxVal === 0;

  if (allZero) {
    return (
      <div className="h-44 flex flex-col items-center justify-center gap-1 text-ink-faint">
        <span className="text-sm font-mono">No focus logged yet this period</span>
        <span className="text-[10px] font-mono text-ink-faint">Start a session — bars appear here.</span>
      </div>
    );
  }

  // Only label a handful of ticks so they stay readable when there are many bars.
  const n = points.length;
  const labelEvery = n <= 10 ? 1 : Math.ceil(n / 8);

  return (
    <div>
      <div className="flex items-end gap-[3px] h-44">
        {points.map((p, i) => {
          const pct = Math.max(2, Math.round((p.minutes / maxVal) * 100));
          return (
            <div key={i} className="flex-1 flex flex-col items-center justify-end h-full group relative" title={`${p.label} · ${fmtDuration(p.minutes)}`}>
              <span className="text-[9px] font-mono text-signal-self mb-1 can-hover:opacity-0 can-hover:group-hover:opacity-100 transition">
                {p.minutes > 0 ? fmtDuration(p.minutes) : ''}
              </span>
              <div
                className={`w-full rounded-t ${p.minutes > 0 ? 'bg-signal-self' : 'bg-bat-raised'}`}
                style={{ height: `${pct}%` }}
              />
            </div>
          );
        })}
      </div>
      <div className="flex gap-[3px] mt-2 border-t border-bat-line pt-1.5">
        {points.map((p, i) => (
          <div key={i} className="flex-1 text-center text-[9px] font-mono text-ink-faint truncate">
            {i % labelEvery === 0 ? p.label : ''}
          </div>
        ))}
      </div>
    </div>
  );
};

export default function StatsPanel() {
  const [tab, setTab] = useState('overview');

  const [period, setPeriod] = useState('week');
  const [stats, setStats] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const [tiles, setTiles] = useState(null);

  const [trendGranularity, setTrendGranularity] = useState('day');
  const [trend, setTrend] = useState(null);
  const [trendLoading, setTrendLoading] = useState(false);

  const [dayDate, setDayDate] = useState(() => new Date());
  const [dayData, setDayData] = useState(null);
  const [dayLoading, setDayLoading] = useState(false);
  const [dayError, setDayError] = useState(null);
  const [dayView, setDayView] = useState('type');

  const [history, setHistory] = useState([]);
  const [historyTotal, setHistoryTotal] = useState(0);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState(null);

  const loadStats = useCallback(async (p) => {
    setLoading(true);
    setError(null);
    try {
      setStats(await api.getFocusStats(p));
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  const loadTiles = useCallback(async () => {
    try {
      const [today, week, allTime] = await Promise.all([
        api.getFocusStats('day'),
        api.getFocusStats('week'),
        api.getFocusStats('all'),
      ]);
      setTiles({
        todaySessions: today.total_sessions,
        todayMinutes: today.total_minutes,
        weekSessions: week.total_sessions,
        weekMinutes: week.total_minutes,
        streak: today.current_streak_days,
        totalSessions: allTime.total_sessions,
        totalMinutes: allTime.total_minutes,
      });
    } catch {
      // Hero stats — fail silently and show placeholders.
    }
  }, []);

  const loadTrend = useCallback(async (g) => {
    setTrendLoading(true);
    try {
      setTrend(await api.getFocusTrend(g));
    } catch {
      setTrend(null);
    } finally {
      setTrendLoading(false);
    }
  }, []);

  const loadDay = useCallback(async (d) => {
    setDayLoading(true);
    setDayError(null);
    try {
      setDayData(await api.getDayStats(toISODate(d)));
    } catch (err) {
      setDayError(err.message);
    } finally {
      setDayLoading(false);
    }
  }, []);

  const loadHistory = useCallback(async (reset = false) => {
    setHistoryLoading(true);
    setHistoryError(null);
    try {
      const offset = reset ? 0 : history.length;
      const data = await api.getFocusSessionLog(20, offset);
      setHistory((prev) => (reset ? data.items : [...prev, ...data.items]));
      setHistoryTotal(data.total);
    } catch (err) {
      setHistoryError(err.message);
    } finally {
      setHistoryLoading(false);
    }
  }, [history.length]);

  useEffect(() => {
    loadStats(period);
  }, [period, loadStats]);

  useEffect(() => {
    loadTiles();
  }, [loadTiles]);

  useEffect(() => {
    loadTrend(trendGranularity);
  }, [trendGranularity, loadTrend]);

  useEffect(() => {
    loadDay(dayDate);
  }, [dayDate, loadDay]);

  useEffect(() => {
    loadHistory(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleRefresh = () => {
    loadStats(period);
    loadTiles();
    loadTrend(trendGranularity);
    loadDay(dayDate);
    loadHistory(true);
  };

  const displayRows = stats
    ? [...stats.breakdown].sort((a, b) => {
        if (a.type === 'none') return 1;
        if (b.type === 'none') return -1;
        return b.minutes - a.minutes;
      })
    : [];

  const todayISO = toISODate(new Date());
  const selectedISO = toISODate(dayDate);
  const isToday = selectedISO === todayISO;
  const canGoForward = selectedISO < todayISO;

  const prevDay = () => setDayDate((d) => new Date(d.getFullYear(), d.getMonth(), d.getDate() - 1));
  const nextDay = () => setDayDate((d) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1));

  const statusSegments = dayData
    ? [
        { key: 'on_time', label: 'On Time', value: dayData.status_distribution.on_time, color: YELLOW },
        { key: 'overdue', label: 'Overdue', value: dayData.status_distribution.overdue, color: RED, opacity: 0.7 },
        { key: 'uncompleted', label: 'Uncompleted', value: dayData.status_distribution.uncompleted, color: SLATE },
      ]
    : [];

  const typeSegments = dayData
    ? dayData.type_distribution.map((t, i) => ({
        key: t.type,
        label: t.type === 'mission' ? 'Mission' : 'Habit',
        value: t.count,
        color: i % 2 === 0 ? YELLOW : AMBER,
      }))
    : [];

  const tagSegments = dayData
    ? dayData.tag_distribution.map((t, i) => ({
        key: t.tag,
        label: t.tag,
        value: t.count,
        color: t.tag === 'untagged' ? SLATE : TAG_PALETTE[i % TAG_PALETTE.length],
      }))
    : [];

  const statusTotal = statusSegments.reduce((a, s) => a + s.value, 0);

  const groupedHistory = [];
  history.forEach((s) => {
    const d = new Date(s.start_time);
    const key = toISODate(d);
    const last = groupedHistory[groupedHistory.length - 1];
    if (last && last.date === key) {
      last.items.push(s);
    } else {
      groupedHistory.push({ date: key, label: `${d.toLocaleDateString('en-US', { month: 'short' }).toUpperCase()} ${d.getDate()}`, items: [s] });
    }
  });

  const formatTime = (iso) =>
    new Date(iso).toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit', hour12: false });

  const renderOverview = () => (
    <div className="space-y-6">
      {/* Hero — the glance view: today and this week, big and legible */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-bat-surface p-5 rounded border border-signal-self/30">
          <div className="text-[10px] font-mono uppercase tracking-widest text-ink-faint mb-2">Today</div>
          <div className="text-4xl font-bold text-signal-self font-mono leading-none">{tiles ? fmtDuration(tiles.todayMinutes) : '–'}</div>
          <div className="text-[11px] font-mono text-ink-faint mt-2">{tiles ? tiles.todaySessions : '–'} session{tiles && tiles.todaySessions !== 1 ? 's' : ''}</div>
        </div>
        <div className="rounded-card bg-gradient-to-b from-bat-surface to-bat-bg ring-1 ring-bat-line shadow-tile p-5">
          <div className="text-[10px] font-mono uppercase tracking-widest text-ink-faint mb-2">This Week</div>
          <div className="text-4xl font-bold text-ink font-mono leading-none">{tiles ? fmtDuration(tiles.weekMinutes) : '–'}</div>
          <div className="text-[11px] font-mono text-ink-faint mt-2">{tiles ? tiles.weekSessions : '–'} session{tiles && tiles.weekSessions !== 1 ? 's' : ''}</div>
        </div>
        <div className="rounded-card bg-gradient-to-b from-bat-surface to-bat-bg ring-1 ring-bat-line shadow-tile p-5">
          <div className="text-[10px] font-mono uppercase tracking-widest text-ink-faint mb-2">Streak</div>
          <div className="text-4xl font-bold text-ink font-mono leading-none flex items-center gap-2">
            {tiles && tiles.streak > 0 && <BatIcon />}
            {tiles ? tiles.streak : '–'}
          </div>
          <div className="text-[11px] font-mono text-ink-faint mt-2">day{tiles && tiles.streak !== 1 ? 's' : ''} in a row</div>
        </div>
        <div className="rounded-card bg-gradient-to-b from-bat-surface to-bat-bg ring-1 ring-bat-line shadow-tile p-5">
          <div className="text-[10px] font-mono uppercase tracking-widest text-ink-faint mb-2">All Time</div>
          <div className="text-4xl font-bold text-ink font-mono leading-none">{tiles ? fmtDuration(tiles.totalMinutes) : '–'}</div>
          <div className="text-[11px] font-mono text-ink-faint mt-2">{tiles ? tiles.totalSessions : '–'} session{tiles && tiles.totalSessions !== 1 ? 's' : ''}</div>
        </div>
      </div>

      {/* Trend — bars, the momentum view */}
      <div className="rounded-card bg-gradient-to-b from-bat-surface to-bat-bg ring-1 ring-bat-line shadow-tile p-5">
        <div className="flex items-center justify-between mb-5">
          <span className="text-xs font-mono text-ink-muted uppercase tracking-widest">Focus Trend</span>
          <div className="flex items-center gap-1.5">
            {TREND_GRANULARITIES.map((g) => (
              <button key={g.key} data-testid={`trend-gran-${g.key}`} onClick={() => setTrendGranularity(g.key)} className={`px-2 py-1 rounded text-[9px] font-mono tracking-wider border transition ${tabClass(trendGranularity === g.key)}`}>
                {g.label}
              </button>
            ))}
          </div>
        </div>
        {trendLoading && !trend ? (
          <div className="h-44 flex items-center justify-center text-ink-faint font-mono text-xs">PLOTTING...</div>
        ) : trend ? (
          <TrendChart points={trend.points} />
        ) : (
          <div className="h-44 flex items-center justify-center text-ink-faint font-mono text-xs">No focus logged yet this period</div>
        )}
      </div>

      {/* Period toggle — scopes the breakdown below */}
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-[10px] font-mono uppercase tracking-widest text-ink-faint mr-1">Breakdown:</span>
        {PERIODS.map((p) => (
          <button key={p.key} data-testid={`period-${p.key}`} onClick={() => setPeriod(p.key)} className={tabClass(period === p.key)}>
            {p.label}
          </button>
        ))}
      </div>

      {/* Breakdown ranking */}
      {stats && (
        <div className="rounded-card bg-gradient-to-b from-bat-surface to-bat-bg ring-1 ring-bat-line shadow-tile p-5 space-y-4">
          <div className="flex items-center justify-between">
            <span className="text-xs font-mono text-ink-muted uppercase tracking-widest">WHERE THE TIME WENT</span>
            <span className="text-[10px] font-mono text-ink-faint">{fmtDuration(stats.total_minutes)} total</span>
          </div>
          {displayRows.length === 0 ? (
            <div className="p-6 text-center text-ink-faint font-mono text-xs">No completed focus sessions in this period.</div>
          ) : (
            displayRows.map((item) => {
              const isUnassigned = item.type === 'none';
              return (
                <div key={`${item.type}-${item.id}`} className={isUnassigned ? 'opacity-60' : ''}>
                  <div className="flex items-center justify-between gap-3 mb-1.5">
                    <div className="flex items-center gap-2 min-w-0">
                      <span className={`text-sm truncate ${isUnassigned ? 'text-ink-faint' : 'text-ink'}`}>{item.name}</span>
                      <span className="text-[10px] font-mono text-ink-faint uppercase tracking-wider shrink-0">
                        {item.type === 'mission' ? 'MISSION' : item.type === 'habit' ? 'HABIT' : 'UNASSIGNED'}
                      </span>
                      <span className="text-[10px] font-mono text-ink-faint shrink-0">
                        {item.sessions} session{item.sessions !== 1 ? 's' : ''}
                      </span>
                    </div>
                    <span className="text-xs font-mono text-ink-muted shrink-0">{fmtDuration(item.minutes)}</span>
                  </div>
                  <div className="h-2 rounded-full bg-bat-raised overflow-hidden">
                    <div
                      className={`h-full rounded-full transition-all ${isUnassigned ? 'bg-bat-line-strong' : 'bg-signal-self'}`}
                      style={{ width: `${Math.max(0, Math.min(100, item.percent))}%` }}
                    />
                  </div>
                </div>
              );
            })
          )}
        </div>
      )}

      {/* Minutes per timer mode (same bars as above; old sessions are "Unknown") */}
      {stats && stats.mode_breakdown?.length > 0 && (
        <div data-testid="mode-breakdown" className="rounded-card bg-gradient-to-b from-bat-surface to-bat-bg ring-1 ring-bat-line shadow-tile p-5 space-y-4">
          <span className="text-xs font-mono text-ink-muted uppercase tracking-widest">BY TIMER MODE</span>
          {stats.mode_breakdown.map((item) => {
            const isUnknown = item.mode === 'unknown';
            return (
              <div key={item.mode} className={isUnknown ? 'opacity-60' : ''}>
                <div className="flex items-center justify-between gap-3 mb-1.5">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className={`text-sm truncate ${isUnknown ? 'text-ink-faint' : 'text-ink'}`}>
                      {FOCUS_MODE_LABELS[item.mode] || item.mode}
                    </span>
                    <span className="text-[10px] font-mono text-ink-faint shrink-0">
                      {item.sessions} session{item.sessions !== 1 ? 's' : ''}
                    </span>
                  </div>
                  <span className="text-xs font-mono text-ink-muted shrink-0">{fmtDuration(item.minutes)}</span>
                </div>
                <div className="h-2 rounded-full bg-bat-raised overflow-hidden">
                  <div
                    className={`h-full rounded-full transition-all ${isUnknown ? 'bg-bat-line-strong' : 'bg-signal-self'}`}
                    style={{ width: `${Math.max(0, Math.min(100, item.percent))}%` }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );

  const legendItem = (color, label, value, opacity) => (
    <div key={label} className="flex items-center justify-between gap-4 text-xs">
      <span className="flex items-center gap-2 text-ink-muted">
        <span className="w-2.5 h-2.5 rounded-full" style={{ background: color, opacity: opacity ?? 1 }} />
        {label}
      </span>
      <span className="text-ink font-mono">{value}</span>
    </div>
  );

  const renderDay = () => (
    <div className="space-y-6">
      {/* Date navigator */}
      <div className="flex items-center justify-center gap-4">
        <button onClick={prevDay} className="w-6 h-6 flex items-center justify-center text-ink-muted hover:text-ink hover:bg-bat-raised rounded transition">
          ←
        </button>
        <div className="text-sm font-mono text-ink w-28 text-center">
          {isToday ? 'Today' : dayDate.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}
        </div>
        <button
          onClick={nextDay}
          disabled={!canGoForward}
          className="w-6 h-6 flex items-center justify-center text-ink-muted hover:text-ink hover:bg-bat-raised rounded transition disabled:opacity-30 disabled:hover:bg-transparent disabled:hover:text-ink-muted"
        >
          →
        </button>
      </div>

      {dayLoading && !dayData && (
        <div className="p-8 text-center text-ink-faint font-mono text-xs">GATHERING RECORDS...</div>
      )}
      {dayError && <div className="rounded-chip bg-signal-late/10 ring-1 ring-signal-late/30 px-3 py-2 text-[11px] text-signal-late">{dayError}</div>}

      {dayData && dayData.total_count === 0 && (
        <div className="p-10 text-center text-ink-faint font-mono text-xs">Nothing scheduled this day.</div>
      )}

      {dayData && dayData.total_count > 0 && (
        <>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {/* Left: completed + rate */}
            <div className="rounded-card bg-gradient-to-b from-bat-surface to-bat-bg ring-1 ring-bat-line shadow-tile p-5 flex flex-col justify-center gap-5">
              <div>
                <div className="text-[10px] font-mono uppercase tracking-widest text-ink-faint mb-2">Completed</div>
                <div data-testid="day-completed" className="text-3xl font-bold text-ink font-mono">
                  {dayData.completed_count} <span className="text-ink-faint text-xl">/ {dayData.total_count}</span>
                </div>
              </div>
              <div>
                <div className="text-[10px] font-mono uppercase tracking-widest text-ink-faint mb-2">Completion Rate</div>
                <div data-testid="day-rate" className="text-3xl font-bold text-signal-self font-mono">{dayData.completion_rate}%</div>
                {dayData.completed_not_due_today > 0 && (
                  <div className="text-[10px] font-mono text-ink-faint mt-2">
                    +{dayData.completed_not_due_today} completed early / overdue-cleared
                  </div>
                )}
              </div>
            </div>

            {/* Right: status donut */}
            <div className="rounded-card bg-gradient-to-b from-bat-surface to-bat-bg ring-1 ring-bat-line shadow-tile p-5">
              <div className="text-[10px] font-mono uppercase tracking-widest text-ink-faint mb-4">Completion Rate Distribution</div>
              {statusTotal === 0 ? (
                <div className="py-8 text-center text-ink-faint font-mono text-xs">No missions due this day.</div>
              ) : (
                <div className="flex flex-col items-center gap-5">
                  <Donut
                    segments={statusSegments}
                    centerText={`${dayData.completion_rate}%`}
                    centerSub="RATE"
                  />
                  <div className="w-full max-w-[220px] space-y-2">
                    {statusSegments.map((s) => legendItem(s.color, s.label, s.value, s.opacity))}
                  </div>
                </div>
              )}
            </div>
          </div>

          {/* Classified completion statistics */}
          <div className="rounded-card bg-gradient-to-b from-bat-surface to-bat-bg ring-1 ring-bat-line shadow-tile p-5">
            <div className="flex items-center justify-between mb-4">
              <span className="text-[10px] font-mono uppercase tracking-widest text-ink-faint">Classified Completion Statistics</span>
              <div className="flex items-center gap-1.5">
                <button onClick={() => setDayView('type')} className={tabClass(dayView === 'type')}>TYPE</button>
                <button onClick={() => setDayView('tag')} className={tabClass(dayView === 'tag')}>TAG</button>
              </div>
            </div>
            {dayView === 'type' ? (
              typeSegments.length === 0 ? (
                <div className="py-8 text-center text-ink-faint font-mono text-xs">Nothing completed this day.</div>
              ) : (
                <div className="flex flex-col items-center gap-5">
                  <Donut segments={typeSegments} centerText={String(typeSegments.reduce((a, s) => a + s.value, 0))} centerSub="DONE" />
                  <div className="w-full max-w-[220px] space-y-2">
                    {typeSegments.map((s) => legendItem(s.color, s.label, s.value))}
                  </div>
                </div>
              )
            ) : tagSegments.length === 0 ? (
              <div className="py-8 text-center text-ink-faint font-mono text-xs">Nothing completed this day.</div>
            ) : (
              <div className="flex flex-col items-center gap-5">
                <Donut segments={tagSegments} centerText={String(tagSegments.reduce((a, s) => a + s.value, 0))} centerSub="TAGS" />
                <div className="w-full max-w-[220px] space-y-2">
                  {tagSegments.map((s) => legendItem(s.color, s.label, s.value))}
                </div>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );

  const renderRecords = () => (
    <div className="bg-bat-surface rounded border border-bat-line overflow-hidden">
      <div className="p-4 border-b border-bat-line bg-bat-raised flex justify-between items-center">
        <span className="text-xs font-mono text-ink-muted uppercase tracking-widest">SESSION HISTORY</span>
        <span className="text-xs font-mono text-ink-faint">Showing {history.length} of {historyTotal} sessions</span>
      </div>
      <div>
        {historyError && <div className="p-4 text-signal-late font-mono text-xs">{historyError}</div>}
        {history.length === 0 && !historyLoading && !historyError && (
          <div className="p-6 text-center text-ink-faint font-mono text-xs">No completed focus sessions captured yet.</div>
        )}
        {groupedHistory.map((group) => (
          <div key={group.date} className="px-4 pt-5 pb-1">
            <div className="text-[11px] text-ink-muted tracking-wide border-b border-bat-line pb-2 mb-1">{group.label}</div>
            {group.items.map((s) => {
              const name = s.mission_name || s.habit_name || 'Unassigned';
              const isUnassigned = !s.mission_name && !s.habit_name;
              const range = s.end_time ? `${formatTime(s.start_time)} — ${formatTime(s.end_time)}` : formatTime(s.start_time);
              return (
                <div key={s.id} className="py-2.5">
                  <div className="flex items-center gap-2.5">
                    <span className="w-2 h-2 rounded-full bg-signal-self shrink-0" />
                    <span className="text-ink-muted font-mono text-[12px]">
                      {range} <span className="text-ink-faint">·</span> {fmtDuration(s.duration_minutes)}
                    </span>
                  </div>
                  <div className={`ml-[18px] text-[14px] ${isUnassigned ? 'text-ink-faint' : 'text-ink'}`}>{name}</div>
                </div>
              );
            })}
          </div>
        ))}
      </div>
      {history.length < historyTotal && (
        <div className="p-4 border-t border-bat-line bg-bat-raised flex justify-center">
          <button
            onClick={() => loadHistory(false)}
            disabled={historyLoading}
            className="px-4 py-2 rounded-chip bg-signal-self text-bat-bg font-bold text-[11px] font-mono uppercase tracking-widest shadow-tile hover:brightness-110 transition-all duration-200 ease-soft active:scale-[0.97] disabled:opacity-40"
          >
            {historyLoading ? 'LOADING...' : 'LOAD MORE'}
          </button>
        </div>
      )}
    </div>
  );

  return (
    <div className="space-y-6">
      <PageHeader
        title="FOCUS STATS"
        stats={tiles ? [
          { label: 'focused all told', value: fmtDuration(tiles.totalMinutes) },
          ...(tiles.totalSessions ? [{ label: 'sessions', value: tiles.totalSessions }] : []),
          ...(tiles.todayMinutes ? [{ label: 'today', value: fmtDuration(tiles.todayMinutes), tone: 'self' }] : []),
        ] : [{ label: loading ? 'loading' : 'nothing recorded yet', value: '' }]}
        action={(
          <button
            onClick={handleRefresh}
            disabled={loading}
            className="px-4 py-2 rounded-chip bg-bat-raised ring-1 ring-bat-line text-ink-muted font-bold text-[11px] font-mono uppercase tracking-widest hover:text-ink hover:ring-bat-line-strong transition-all duration-200 ease-soft active:scale-[0.97] disabled:opacity-40"
          >
            {loading ? 'Loading...' : 'Refresh'}
          </button>
        )}
      />

      {/* Sub-tabs */}
      <div className="inline-flex rounded-chip bg-bat-surface ring-1 ring-bat-line p-0.5">
        {TABS.map((t) => (
          <button key={t.key} data-testid={`stats-tab-${t.key}`} onClick={() => setTab(t.key)} className={tabClass(tab === t.key)}>
            {t.label}
          </button>
        ))}
      </div>

      {error && (
        <div className="rounded-chip bg-signal-late/10 ring-1 ring-signal-late/30 px-3 py-2 text-[11px] text-signal-late">
          {error}
        </div>
      )}

      {tab === 'overview' && renderOverview()}
      {tab === 'day' && renderDay()}
      {tab === 'records' && renderRecords()}
    </div>
  );
}
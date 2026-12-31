const API_BASE_URL = import.meta.env.DEV
  ? (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api')
  : '/api';

function getTokens() {
  try {
    const access = localStorage.getItem('bat_access_token');
    const refresh = localStorage.getItem('bat_refresh_token');
    return { access, refresh };
  } catch {
    return { access: null, refresh: null };
  }
}

function setTokens(access, refresh) {
  localStorage.setItem('bat_access_token', access);
  localStorage.setItem('bat_refresh_token', refresh);
}

function clearTokens() {
  localStorage.removeItem('bat_access_token');
  localStorage.removeItem('bat_refresh_token');
}

// FastAPI validation errors (422) carry a list of {loc, msg} objects;
// rendering that list directly showed "[object Object]".
function formatErrorDetail(detail) {
  if (!detail) return null;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    return detail
      .map(d => (d && d.msg ? d.msg.replace(/^Value error, /, '') : String(d)))
      .join('; ');
  }
  return String(detail);
}

export function browserTimezone() {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || null;
  } catch {
    return null;
  }
}

let isRefreshing = false;
let refreshQueue = [];

/**
 * The session is genuinely over — as opposed to a refresh that merely did
 * not go through this time.
 *
 * Everything used to be the first kind. `if (!res.ok)` threw the tokens
 * away, so a 429 from the ten-a-minute limit on /auth/refresh, a 502 while
 * Railway restarted, or any 500 signed the person out on the spot — which
 * is how a 24-hour token turned into "logged out again after a few
 * minutes". A failed refresh says nothing about whether the credential is
 * still good; only the server rejecting the credential says that.
 */
class SessionExpired extends Error {}

function endSession(message) {
  clearTokens();
  window.dispatchEvent(new CustomEvent('auth:logout'));
  return new SessionExpired(message || 'Session expired. Please log in again.');
}

async function refreshAccessToken() {
  const { refresh } = getTokens();
  if (!refresh) throw endSession('No refresh token');

  let res;
  try {
    res = await fetch(`${API_BASE_URL}/auth/refresh`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: refresh }),
    });
  } catch {
    // Offline, or the server unreachable. Nothing has been learned about
    // the credential, so nothing is thrown away.
    throw new Error('Could not reach the server to refresh the session.');
  }

  // Only the server rejecting the refresh token ends the session.
  if (res.status === 401 || res.status === 403) {
    throw endSession();
  }
  if (!res.ok) {
    throw new Error(`Could not refresh the session (${res.status}).`);
  }

  const data = await res.json();
  setTokens(data.access_token, data.refresh_token);
  return data.access_token;
}

/**
 * Multipart upload. Deliberately NOT routed through `request`, which sets a
 * JSON content type — a multipart body needs the browser to write its own
 * boundary, and setting the header by hand produces a request the server
 * cannot parse.
 */
async function uploadFinance(endpoint, file) {
  const { access } = getTokens();
  const body = new FormData();
  body.append('file', file);
  const res = await fetch(`${API_BASE_URL}${endpoint}`, {
    method: 'POST',
    headers: access ? { Authorization: `Bearer ${access}` } : {},
    body,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || 'That file could not be read.');
  return data;
}


async function request(endpoint, options = {}) {
  const url = `${API_BASE_URL}${endpoint}`;
  const { access } = getTokens();
  const headers = {
    'Content-Type': 'application/json',
    ...options.headers,
  };

  if (access) {
    headers['Authorization'] = `Bearer ${access}`;
  }

  const config = { ...options, headers };

  if (config.body && typeof config.body !== 'string' && !(config.body instanceof URLSearchParams) && !(config.body instanceof FormData)) {
    config.body = JSON.stringify(config.body);
  }

  let response;
  try {
    response = await fetch(url, config);
  } catch (networkError) {
    throw new Error('Unable to connect to backend server. Ensure it is running.');
  }

  // Auth endpoints report bad credentials as 401 themselves; refreshing
  // there would turn "wrong password" into "session expired".
  const isAuthEndpoint = endpoint.startsWith('/auth/');

  if (response.status === 401 && access && !isAuthEndpoint) {
    let newToken;
    if (!isRefreshing) {
      isRefreshing = true;
      try {
        newToken = await refreshAccessToken();
        refreshQueue.forEach(({ resolve }) => resolve(newToken));
      } catch (err) {
        // Waiters must be released too — they used to hang forever here.
        refreshQueue.forEach(({ reject }) => reject(err));
        // refreshAccessToken has already ended the session if it was
        // genuinely over. A transient failure must leave the tokens alone:
        // clearing them here is what turned one bad minute into a logout.
        throw err;
      } finally {
        isRefreshing = false;
        refreshQueue = [];
      }
    } else {
      newToken = await new Promise((resolve, reject) => {
        refreshQueue.push({ resolve, reject });
      });
    }
    headers['Authorization'] = `Bearer ${newToken}`;
    config.headers = headers;
    try {
      response = await fetch(url, config);
    } catch {
      throw new Error('Unable to connect to backend server. Ensure it is running.');
    }
  }

  if (!response.ok) {
    const errorData = await response.json().catch(() => ({}));
    throw new Error(formatErrorDetail(errorData.detail) || `Request failed (${response.status})`);
  }

  if (response.status === 204) return null;
  return response.json();
}

export const api = {
  // Auth
  login: (username, password) =>
    request('/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({ username, password }),
    }).then(data => {
      setTokens(data.access_token, data.refresh_token);
      return data;
    }),

  register: (username, password) =>
    request('/auth/register', {
      method: 'POST',
      // The account's day boundaries (habits, stats, Alfred) follow this zone.
      body: { username, password, timezone: browserTimezone() },
    }),

  getMe: () => request('/auth/me'),

  logout: () => {
    clearTokens();
    window.dispatchEvent(new CustomEvent('auth:logout'));
  },

  refreshToken: () => refreshAccessToken(),

  // Account
  getAccount: () => request('/account'),
  updateAccount: (data) => request('/account', { method: 'PUT', body: data }),

  // Missions
  getMissions: () => request('/missions'),
  createMission: (data) => request('/missions', { method: 'POST', body: data }),
  updateMission: (id, data) => request(`/missions/${id}`, { method: 'PUT', body: data }),
  deleteMission: (id) => request(`/missions/${id}`, { method: 'DELETE' }),

  // Lists. The Inbox is not a row — list_id null means Inbox — and deleting
  // a list refiles its missions to the Inbox rather than destroying them.
  getLists: (includeArchived = false) =>
    request(`/lists${includeArchived ? '?include_archived=true' : ''}`),
  getListCounts: () => request('/lists/counts'),
  createList: (data) => request('/lists', { method: 'POST', body: data }),
  updateList: (id, data) => request(`/lists/${id}`, { method: 'PUT', body: data }),
  deleteList: (id) => request(`/lists/${id}`, { method: 'DELETE' }),
  reorderLists: (ordered_ids) => request('/lists/reorder', { method: 'POST', body: { ordered_ids } }),

  // Sections. A section subdivides ONE list; deleting one leaves its
  // missions in that list, ungrouped — nothing is deleted.
  getSections: (listId) =>
    request(`/sections${listId != null ? `?list_id=${listId}` : ''}`),
  createSection: (data) => request('/sections', { method: 'POST', body: data }),
  renameSection: (id, name) => request(`/sections/${id}`, { method: 'PUT', body: { name } }),
  deleteSection: (id) => request(`/sections/${id}`, { method: 'DELETE' }),
  reorderSections: (body) => request('/sections/reorder', { method: 'POST', body }),

  // Habits
  getHabits: () => request('/habits'),
  createHabit: (data) => request('/habits', { method: 'POST', body: data }),
  updateHabit: (id, data) => request(`/habits/${id}`, { method: 'PUT', body: data }),
  deleteHabit: (id) => request(`/habits/${id}`, { method: 'DELETE' }),
  // `on` is their own local day, omitted for today. You do the thing and
  // forget to tap it, and by morning the app is the only witness.
  checkInHabit: (id, on = null) => request(`/habits/${id}/check-in`,
    { method: 'POST', body: on ? { on } : {} }),
  // An amount on a habit that counts rather than ticks. `add` is the tap;
  // `set` replaces that day's total, which is how a mistyped number is
  // corrected — the server refuses a negative amount.
  logHabitAmount: (id, { amount = null, on = null, mode = 'add' } = {}) =>
    request(`/habits/${id}/amount`, {
      method: 'POST',
      body: { ...(amount === null ? {} : { amount }), ...(on ? { on } : {}), mode },
    }),
  removeHabitCheckIn: (id, on) => request(
    `/habits/${id}/check-in${on ? `?on=${encodeURIComponent(on)}` : ''}`,
    { method: 'DELETE' }),
  // One month of a habit's own record, day by day. Omit `month` for this one.
  getHabitHistory: (id, month) =>
    request(`/habits/${id}/history${month ? `?month=${encodeURIComponent(month)}` : ''}`),
  // A rest the person chose. It leaves the adherence denominator rather than
  // counting against them, and the run steps over it — so this is never a
  // "skip", and nothing in the interface should call it one.
  restHabit: (id, data = {}) => request(`/habits/${id}/rest`, { method: 'POST', body: data }),
  unrestHabit: (id) => request(`/habits/${id}/rest`, { method: 'DELETE' }),

  // Logs
  getLogs: (limit = 50, start_date = '', end_date = '') => {
    let url = `/logs?limit=${limit}`;
    if (start_date) url += `&start_date=${encodeURIComponent(start_date)}`;
    if (end_date) url += `&end_date=${encodeURIComponent(end_date)}`;
    return request(url);
  },
  createLog: (data) => request('/logs', { method: 'POST', body: data }),

  // Focus
  startFocusSession: (data) => request('/focus/sessions', { method: 'POST', body: data }),
  endFocusSession: (id, data) => request(`/focus/sessions/${id}`, { method: 'PUT', body: data }),
  getFocusSessions: (limit = 20) => request(`/focus/sessions?limit=${limit}`),
  // The running session as the SERVER sees it. The browser used to be the
  // only place a session existed, so a reload lost the clock entirely.
  getActiveFocusSession: () => request('/focus/sessions/active'),

  // How long to suggest a session: their own median, or an openly-labelled
  // fallback. There is no universally correct length, so nothing is hard-coded.
  getSuggestedFocusMinutes: () => request('/focus/suggested-minutes'),
  // Per-day effort and output for a year, for the calendar's heatmap.
  getYearActivity: (year) => request(`/stats/year?year=${year}`),

  // Record focus that already happened. Until this existed, the only way to
  // say "I did two hours on that yesterday" was to ask Alfred.
  logPastFocus: (data) => request('/focus/log-past', { method: 'POST', body: data }),

  // The day's focus blocks already placed on a 0-1440 scale by the server,
  // because which local day a block belongs to is its arithmetic, not ours.
  getFocusDay: (day) =>
    request(`/focus/day${day ? `?day=${encodeURIComponent(day)}` : ''}`),

  // Focus Stats
  getFocusStats: (period = 'week') => request(`/stats/focus?period=${encodeURIComponent(period)}`),
  getFocusTrend: (granularity = 'day') =>
    request(`/stats/focus/trend?granularity=${encodeURIComponent(granularity)}`),
  getDebrief: (span, day) => request(`/debrief?span=${span}${day ? `&day=${day}` : ''}`),
  getDayStats: (day) => request(`/stats/day?day=${encodeURIComponent(day)}`),
  getFocusSessionLog: (limit = 20, offset = 0) =>
    request(`/stats/focus/sessions?limit=${limit}&offset=${offset}`),

  // Account
  // A password change revokes every session; the server hands this device
  // fresh tokens so it stays signed in.
  changePassword: (current_password, new_password) =>
    request('/account/password', { method: 'PUT', body: { current_password, new_password } })
      .then(data => {
        if (data?.access_token) setTokens(data.access_token, data.refresh_token);
        return data;
      }),
  resetPoints: () => request('/account/reset-points', { method: 'POST' }),

  // Calendar Events
  getCalendarEvents: () => request('/calendar/events'),
  createCalendarEvent: (data) => request('/calendar/events', { method: 'POST', body: data }),
  updateCalendarEvent: (id, data) => request(`/calendar/events/${id}`, { method: 'PUT', body: data }),
  deleteCalendarEvent: (id) => request(`/calendar/events/${id}`, { method: 'DELETE' }),
  // Drag to reschedule. The server keeps what a drag must keep — an event's
  // duration, a mission's time of day — so the client sends only the new
  // start, or only the day, and never an end it computed for itself.
  moveEvent: (id, start_time) =>
    request(`/calendar/events/${id}/move`, { method: 'POST', body: { start_time } }),
  moveMission: (id, day) =>
    request(`/missions/${id}/move`, { method: 'POST', body: { day } }),

  // Notes
  // scope: 'mine' (default, excludes Alfred's private memory) | 'alfred' | 'all'
  getNotes: (search = '', sort = '', scope = '') => {
    let url = '/notes';
    const params = [];
    if (search) params.push(`search=${encodeURIComponent(search)}`);
    if (sort) params.push(`sort=${encodeURIComponent(sort)}`);
    if (scope) params.push(`scope=${encodeURIComponent(scope)}`);
    if (params.length) url += `?${params.join('&')}`;
    return request(url);
  },
  createNote: (data) => request('/notes', { method: 'POST', body: data }),
  updateNote: (id, data) => request(`/notes/${id}`, { method: 'PUT', body: data }),
  deleteNote: (id) => request(`/notes/${id}`, { method: 'DELETE' }),

  // Countdowns
  getCountdowns: () => request('/countdowns'),
  createCountdown: (data) => request('/countdowns', { method: 'POST', body: data }),
  deleteCountdown: (id) => request(`/countdowns/${id}`, { method: 'DELETE' }),

  // Telegram linking
  generateTelegramCode: () => request('/account/telegram-link/generate-code', { method: 'POST' }),
  getTelegramLinkStatus: () => request('/account/telegram-link/status'),
  unlinkTelegram: () => request('/account/telegram-link', { method: 'DELETE' }),

  // Alfred in-app chat (same brain as the Telegram bot, JWT user)
  sendAlfredMessage: (message, session_id) => request('/alfred/chat', { method: 'POST', body: { message, session_id } }),

  // Alfred sessions
  getAlfredSessions: () => request('/alfred/sessions'),
  createAlfredSession: (title) => request('/alfred/sessions', { method: 'POST', body: { title } }),
  getAlfredSessionMessages: (id) => request(`/alfred/sessions/${id}/messages`),
  renameAlfredSession: (id, title) => request(`/alfred/sessions/${id}`, { method: 'PATCH', body: { title } }),
  deleteAlfredSession: (id) => request(`/alfred/sessions/${id}`, { method: 'DELETE' }),
  // Deletes all conversations (and Alfred's memory notes when eraseMemory).
  resetAlfred: (eraseMemory) => request('/alfred/reset', { method: 'POST', body: { erase_memory: !!eraseMemory } }),

  // Alfred provider (BYOK — key never returned by any of these)
  // Work he was given: { doing, ready, regular }.
  getAlfredWork: () => request('/alfred/work'),
  startAlfredWork: (body) => request('/alfred/work', { method: 'POST', body }),
  seenAlfredWork: (id) => request(`/alfred/work/${id}/seen`, { method: 'POST' }),
  redoAlfredWork: (id, said = '') => request(`/alfred/work/${id}/again`, { method: 'POST', body: { said } }),
  stopAlfredWork: (id) => request(`/alfred/work/${id}/stop`, { method: 'POST' }),
  stopRegularWork: (id) => request(`/alfred/work/regular/${id}`, { method: 'DELETE' }),
  // How far he may go by himself, and what he did.
  getAlfredSettings: () => request('/alfred/settings'),
  updateAlfredSettings: (body) => request('/alfred/settings', { method: 'PUT', body }),
  getAlfredActions: () => request('/alfred/actions'),
  undoAlfredAction: (id) => request(`/alfred/actions/${id}/undo`, { method: 'POST' }),
  getAlfredProvider: () => request('/alfred/provider'),
  testAlfredProvider: (provider, model_name, api_key) => request('/alfred/provider/test', { method: 'POST', body: { provider, model_name, api_key } }),
  saveAlfredProvider: (provider, model_name, api_key) => request('/alfred/provider', { method: 'POST', body: { provider, model_name, api_key } }),
  deleteAlfredProvider: () => request('/alfred/provider', { method: 'DELETE' }),

  // Finance. Amounts cross the wire as integer minor units under *_minor
  // names — never a float, so nothing can round somebody's money in transit.
  getFinanceSettings: () => request('/finance/settings'),
  updateFinanceSettings: (data) => request('/finance/settings', { method: 'PUT', body: data }),
  getFinanceGoals: () => request('/finance/goals'),
  createFinanceGoal: (data) => request('/finance/goals', { method: 'POST', body: data }),
  updateFinanceGoal: (id, data) =>
    request(`/finance/goals/${id}`, { method: 'PATCH', body: data }),
  deleteFinanceGoal: (id) => request(`/finance/goals/${id}`, { method: 'DELETE' }),
  getFinanceAccounts: () => request('/finance/accounts'),
  createFinanceAccount: (data) => request('/finance/accounts', { method: 'POST', body: data }),
  updateFinanceAccount: (id, data) =>
    request(`/finance/accounts/${id}`, { method: 'PATCH', body: data }),
  deleteFinanceAccount: (id) =>
    request(`/finance/accounts/${id}`, { method: 'DELETE' }),
  getFinanceCategories: (kind) =>
    request(`/finance/categories${kind ? `?kind=${encodeURIComponent(kind)}` : ''}`),
  createFinanceCategory: (data) => request('/finance/categories', { method: 'POST', body: data }),
  // One window's rows and its three header figures in a single call, because
  // the transactions screen needs both and two round trips can disagree.
  getLedger: (start, end) =>
    request(`/finance/ledger?start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}`),
  // Attachments. The bytes are fetched through the app, never from the
  // bucket: it has no public access, so a receipt is unreachable by anyone
  // who is not signed in as its owner.
  attachmentsAvailable: () => request('/attachments/available'),
  getAttachments: (txnId) => request(`/attachments/transaction/${txnId}`),
  deleteAttachment: (id) => request(`/attachments/${id}`, { method: 'DELETE' }),
  uploadAttachment: async (file, { transactionId, caption } = {}) => {
    const body = new FormData();
    body.append('file', file);
    if (transactionId) body.append('transaction_id', String(transactionId));
    if (caption) body.append('caption', caption);
    // Not `request`: it sets a JSON content type, and multipart needs the
    // browser to choose its own boundary.
    const { access } = getTokens();
    const res = await fetch(`${API_BASE_URL}/attachments`, {
      method: 'POST', body,
      headers: access ? { Authorization: `Bearer ${access}` } : {},
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail
                                 || 'That file would not upload.');
    return res.json();
  },
  // An <img src> cannot carry a bearer token, and the bucket is private —
  // so the bytes are fetched with the token and handed to the browser as an
  // object URL. The caller revokes it; a page that forgets leaks memory for
  // as long as it is open.
  fetchAttachmentBlob: async (id) => {
    const { access } = getTokens();
    const res = await fetch(`${API_BASE_URL}/attachments/${id}/file`, {
      headers: access ? { Authorization: `Bearer ${access}` } : {},
    });
    if (!res.ok) throw new Error('That receipt would not load.');
    return URL.createObjectURL(await res.blob());
  },
  updateFinanceCategory: (id, data) =>
    request(`/finance/categories/${id}`, { method: 'PATCH', body: data }),
  // Archives rather than removing, so every past record keeps its name.
  deleteFinanceCategory: (id) =>
    request(`/finance/categories/${id}`, { method: 'DELETE' }),
  plantDefaultCategories: () =>
    request('/finance/categories/defaults', { method: 'POST' }),
  // Both breakdowns and the trend in one call: the Stats view toggles between
  // in and out, and a second round trip to answer "and the income?" is a
  // spinner for nothing.
  getFinanceReport: (start, end, months = 12) =>
    request(`/finance/report?start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}&months=${months}`),
  createTransaction: (data) => request('/finance/transactions', { method: 'POST', body: data }),
  // Import goes through fetch directly: `request` sets a JSON content type,
  // and multipart needs the browser to set its own boundary.
  previewImport: (file) => uploadFinance('/finance/import/preview', file),
  runImport: (file) => uploadFinance('/finance/import', file),
  exportLedgerUrl: () => `${API_BASE_URL}/finance/export.csv`,
  // A correction, not a retype: only the fields that change are sent, so a
  // delete-and-relog — which would take the receipt photo with it and lose
  // the row's import key — is never the way to fix a typo.
  updateTransaction: (id, data) => request(`/finance/transactions/${id}`,
    { method: 'PATCH', body: data }),
  deleteTransaction: (id) => request(`/finance/transactions/${id}`, { method: 'DELETE' }),
  mergeCategory: (id, intoId) => request(`/finance/categories/${id}/merge`,
    { method: 'POST', body: { into_id: intoId } }),

  // Library. Progress is derived from the linked habit's amounts, never sent
  // from here: there is deliberately no helper that writes a progress figure.
  getMaterials: (includeArchived = false) =>
    request(`/library/materials?include_archived=${includeArchived ? 'true' : 'false'}`),
  createMaterial: (data) => request('/library/materials', { method: 'POST', body: data }),
  updateMaterial: (id, data) =>
    request(`/library/materials/${id}`, { method: 'PATCH', body: data }),
  deleteMaterial: (id) => request(`/library/materials/${id}`, { method: 'DELETE' }),
  // One call, not two: a habit created and linked separately leaves a stray
  // habit behind whenever the link is refused.
  createMaterialHabit: (id, data) =>
    request(`/library/materials/${id}/habit`, { method: 'POST', body: data }),
  linkMaterialHabit: (id, habitId) =>
    request(`/library/materials/${id}/habit`,
      { method: 'PUT', body: { habit_id: habitId } }),
  unlinkMaterialHabit: (id) =>
    request(`/library/materials/${id}/habit`, { method: 'DELETE' }),
  uploadMaterialCover: async (id, file) => {
    const body = new FormData();
    body.append('file', file);
    // Not `request`: it sets a JSON content type, and multipart needs the
    // browser to choose its own boundary.
    const { access } = getTokens();
    const res = await fetch(`${API_BASE_URL}/library/materials/${id}/cover`, {
      method: 'POST',
      headers: access ? { Authorization: `Bearer ${access}` } : {},
      body,
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail
                                 || 'That picture would not upload.');
    return res.json();
  },

  // Admin (gated server-side by ADMIN_USERNAMES; getAdminMe returns is_admin:false
  // for everyone else, so the UI stays hidden rather than erroring)
  getAdminMe: () => request('/admin/me'),
  getAdminUsers: () => request('/admin/users'),
  disableUser: (id) => request(`/admin/users/${id}/disable`, { method: 'POST' }),
  enableUser: (id) => request(`/admin/users/${id}/enable`, { method: 'POST' }),
  deleteUser: (id) => request(`/admin/users/${id}`, { method: 'DELETE' }),
};
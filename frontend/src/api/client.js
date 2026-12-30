import axios from 'axios';
import { apiUrl, getApiRoot } from '../config/api';

let access = null;
let pendingRefresh;
const SESSION = 'hasSession';
const authOptions = {
  withCredentials: true,
  headers: { 'X-Requested-With': 'XMLHttpRequest' },
};

// Serialize cookie rotation with login/logout, including across tabs when available.
function withSessionLock(action) {
  return navigator.locks ? navigator.locks.request('session', action) : action();
}

export function getAccessToken() {
  return access;
}

export function clearTokens() {
  access = null;
  localStorage.removeItem(SESSION);
  window.dispatchEvent(new Event('auth:logout'));
}

export function loginSession(username, password) {
  return withSessionLock(async () => {
    const { data } = await axios.post(apiUrl('/api/token/'), { username, password }, authOptions);
    access = data.access;
    // A non-secret marker avoids a failing refresh request on every guest visit.
    localStorage.setItem(SESSION, String(Date.now()));
  });
}

export function logoutSession() {
  return withSessionLock(async () => {
    await axios.post(apiUrl('/api/token/logout/'), {}, authOptions);
    clearTokens();
  });
}

export function refreshSession() {
  if (!pendingRefresh) {
    const session = localStorage.getItem(SESSION);
    pendingRefresh = withSessionLock(async () => {
      if (!session || localStorage.getItem(SESSION) !== session) return null;
      try {
        const { data } = await axios.post(apiUrl('/api/token/refresh/'), {}, authOptions);
        if (localStorage.getItem(SESSION) !== session) return null;
        access = data.access;
        return access;
      } catch (error) {
        if (error.response?.status === 401 && localStorage.getItem(SESSION) === session) clearTokens();
        throw error;
      }
    }).finally(() => { pendingRefresh = null; });
  }
  return pendingRefresh;
}

export function restoreSession() {
  localStorage.removeItem('access');
  localStorage.removeItem('refresh');
  return refreshSession();
}

export function onSessionChange(event) {
  if (event.key === SESSION) window.location.reload();
}

const apiClient = axios.create({ baseURL: getApiRoot() });
apiClient.interceptors.request.use((config) => {
  if (access) config.headers.Authorization = `Bearer ${access}`;
  return config;
});

apiClient.interceptors.response.use(undefined, async (error) => {
  if (error.response?.status === 429) notifyLimit(error.response.headers['retry-after']);
  const request = error.config;
  if (error.response?.status !== 401 || !request || request._retry) throw error;
  request._retry = true;
  if (!access || request.headers.Authorization === `Bearer ${access}`) {
    if (!await refreshSession()) throw error;
  }
  return apiClient(request);
});

function notifyLimit(seconds) {
  window.dispatchEvent(new CustomEvent('api:limited', { detail: seconds }));
}

// Public pages stay usable when a session expires.
export async function marketFetch(path, { signal } = {}) {
  const url = apiUrl(path);
  const token = access;
  const send = jwt => fetch(url, {
    signal,
    ...(jwt && { headers: { Authorization: `Bearer ${jwt}` } }),
  });
  let response = await send(token);
  if (token && response.status === 401) {
    if (access === token) await refreshSession().catch(() => null);
    response = await send(access !== token ? access : null);
  }
  if (response.status === 429) {
    notifyLimit(response.headers.get('Retry-After'));
  }
  return response;
}

export default apiClient;

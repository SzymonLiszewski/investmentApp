import axios from 'axios';
import { afterEach, expect, it, vi } from 'vitest';
import {
  clearTokens, getAccessToken, loginSession, logoutSession, marketFetch,
  refreshSession, restoreSession,
} from './client';

afterEach(() => {
  clearTokens();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it('keeps JWTs out of localStorage and requests cookie revocation', async () => {
  const post = vi.spyOn(axios, 'post').mockResolvedValue({ data: { access: 'jwt' } });
  await loginSession('alice', 'password');
  expect(getAccessToken()).toBe('jwt');
  expect(localStorage.getItem('access')).toBeNull();
  expect(localStorage.getItem('refresh')).toBeNull();
  await logoutSession();
  expect(post).toHaveBeenLastCalledWith(expect.stringContaining('/token/logout/'), {},
    expect.objectContaining({ withCredentials: true }));
  expect(getAccessToken()).toBeNull();
  expect(localStorage.getItem('hasSession')).toBeNull();
});

it('restores a session with a single cookie refresh for concurrent requests', async () => {
  localStorage.setItem('hasSession', 'yes');
  const post = vi.spyOn(axios, 'post').mockResolvedValue({ data: { access: 'new' } });
  await Promise.all([restoreSession(), refreshSession()]);
  expect(post).toHaveBeenCalledTimes(1);
  expect(post).toHaveBeenCalledWith(expect.stringContaining('/token/refresh/'), {}, {
    withCredentials: true, headers: { 'X-Requested-With': 'XMLHttpRequest' },
  });
  expect(getAccessToken()).toBe('new');
});

it('removes legacy tokens and skips refresh for guests', async () => {
  localStorage.setItem('refresh', 'old');
  const post = vi.spyOn(axios, 'post');
  await restoreSession();
  expect(post).not.toHaveBeenCalled();
  expect(localStorage.getItem('refresh')).toBeNull();
});

it('retains the session on 429 and forgets a revoked refresh on 401', async () => {
  localStorage.setItem('hasSession', 'yes');
  vi.spyOn(axios, 'post').mockRejectedValueOnce({ response: { status: 429 } })
    .mockRejectedValueOnce({ response: { status: 401 } });
  await expect(refreshSession()).rejects.toBeDefined();
  expect(localStorage.getItem('hasSession')).toBe('yes');
  await expect(refreshSession()).rejects.toBeDefined();
  expect(localStorage.getItem('hasSession')).toBeNull();
});

it('retries public data anonymously after session expiry', async () => {
  vi.spyOn(axios, 'post').mockResolvedValueOnce({ data: { access: 'jwt' } })
    .mockRejectedValueOnce({ response: { status: 401 } });
  await loginSession('alice', 'password');
  const request = vi.fn().mockResolvedValueOnce({ status: 401 }).mockResolvedValueOnce({ status: 200 });
  vi.stubGlobal('fetch', request);
  expect((await marketFetch('/api/basic/AAPL/')).status).toBe(200);
  expect(request.mock.calls[0][1].headers.Authorization).toBe('Bearer jwt');
  expect(request.mock.calls[1][1]).toEqual({});
});

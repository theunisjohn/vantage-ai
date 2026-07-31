import { env } from '$env/dynamic/private';
import type { Handle } from '@sveltejs/kit';
import {
  MODE_COOKIE,
  THEME_COOKIE,
  readPreferencesFromCookie,
  usesNeutralChrome
} from '$lib/theme/cookie';
import { DEFAULT_MODE, DEFAULT_THEME } from '$lib/theme/themes';
import { cookieSecure } from '$lib/server/cookieSecure';

const API_BASE_URL =
  env.VANTAGE_API_BASE_URL ?? env.BACKEND_API_URL ?? 'http://localhost:8000';

const ACCESS_TOKEN = 'access_token';
const REFRESH_TOKEN = 'refresh_token';
const ACCESS_TOKEN_MAX_AGE = 30 * 60;
const REFRESH_TOKEN_MAX_AGE = 7 * 24 * 60 * 60;

function backendUrl(path: string): string {
  const base = API_BASE_URL.replace(/\/$/, '');
  const tail = path.startsWith('/') ? path : `/${path}`;
  return `${base}${tail}`;
}

function buildCookieHeader(pairs: Array<[string, string | undefined]>): string {
  return pairs
    .filter((pair): pair is [string, string] => Boolean(pair[1]))
    .map(([name, value]) => `${name}=${value}`)
    .join('; ');
}

function setCookieHeaders(headers: Headers): string[] {
  const maybe = headers as Headers & { getSetCookie?: () => string[] };
  if (typeof maybe.getSetCookie === 'function') {
    return maybe.getSetCookie();
  }

  const raw = headers.get('set-cookie');
  return raw ? raw.split(/,(?=\s*[^;,=]+=[^;,]+)/) : [];
}

function pickCookie(headers: Headers, name: string): string | undefined {
  for (const header of setCookieHeaders(headers)) {
    const match = header.match(new RegExp(`(?:^|;\\s*)${name}=([^;]*)`));
    if (match?.[1]) return match[1];
  }
  return undefined;
}

export const handle: Handle = async ({ event, resolve }) => {
  const secure = cookieSecure();
  let refreshInFlight: Promise<boolean> | null = null;

  async function refreshOnce(): Promise<boolean> {
    if (refreshInFlight) return refreshInFlight;

    refreshInFlight = (async () => {
      const refreshToken = event.cookies.get(REFRESH_TOKEN);
      if (!refreshToken) return false;

      let response: Response;
      try {
        response = await fetch(backendUrl('/auth/refresh'), {
          method: 'POST',
          headers: {
            accept: 'application/json',
            cookie: buildCookieHeader([[REFRESH_TOKEN, refreshToken]])
          }
        });
      } catch {
        return false;
      }

      if (!response.ok) {
        // Refresh failed — clear local cookies so the next loader sees an
        // unauthenticated request and the standard 401 path runs.
        event.cookies.delete(ACCESS_TOKEN, { path: '/' });
        event.cookies.delete(REFRESH_TOKEN, { path: '/' });
        return false;
      }

      let body: { access_token?: string } = {};
      try {
        body = (await response.json()) as { access_token?: string };
      } catch {
        return false;
      }

      if (!body.access_token) return false;

      event.cookies.set(ACCESS_TOKEN, body.access_token, {
        httpOnly: true,
        maxAge: ACCESS_TOKEN_MAX_AGE,
        path: '/',
        sameSite: 'lax',
        secure
      });

      const newRefresh = pickCookie(response.headers, REFRESH_TOKEN);
      if (newRefresh) {
        event.cookies.set(REFRESH_TOKEN, newRefresh, {
          httpOnly: true,
          maxAge: REFRESH_TOKEN_MAX_AGE,
          path: '/',
          sameSite: 'lax',
          secure
        });
      }

      return true;
    })().finally(() => {
      // Allow a fresh attempt later in the same request if a subsequent
      // call still 401s (which would only happen with a server-side issue).
      refreshInFlight = null;
    });

    return refreshInFlight;
  }

  async function callBackend(path: string, init: RequestInit): Promise<Response> {
    const access = event.cookies.get(ACCESS_TOKEN);
    const refresh = event.cookies.get(REFRESH_TOKEN);
    const cookieHeader = buildCookieHeader([
      [ACCESS_TOKEN, access],
      [REFRESH_TOKEN, refresh]
    ]);

    const headers = new Headers(init.headers);
    if (cookieHeader && !headers.has('cookie')) {
      headers.set('cookie', cookieHeader);
    }

    return fetch(backendUrl(path), { ...init, headers });
  }

  event.locals.backendFetch = async (path, init = {}) => {
    let response = await callBackend(path, init);

    if (response.status !== 401) return response;
    if (!event.cookies.get(REFRESH_TOKEN)) return response;

    // Drain the body so the connection can be reused.
    try {
      await response.arrayBuffer();
    } catch {
      // ignore
    }

    const refreshed = await refreshOnce();
    if (!refreshed) return response;

    response = await callBackend(path, init);
    return response;
  };

  const preferences = usesNeutralChrome(event.url.pathname)
    ? { theme: DEFAULT_THEME, mode: DEFAULT_MODE }
    : readPreferencesFromCookie(
        event.cookies.get(THEME_COOKIE),
        event.cookies.get(MODE_COOKIE)
      );

  return resolve(event, {
    transformPageChunk: ({ html }) =>
      html
        .replace('data-theme="vantage"', `data-theme="${preferences.theme}"`)
        .replace('data-mode="light"', `data-mode="${preferences.mode}"`)
  });
};

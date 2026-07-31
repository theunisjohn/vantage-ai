import { env } from '$env/dynamic/private';
import { fail, redirect, type Actions } from '@sveltejs/kit';
import { CONSUMER_STYLE_COOKIE, isConsumerStyle } from '$lib/components/consumer/style';
import { loadUiRole } from '$lib/server/uirole';
import { writePreferencesToCookies } from '$lib/theme/cookie';
import { DEFAULT_MODE, DEFAULT_THEME, isModeName, isThemeName } from '$lib/theme/themes';
import { cookieSecure } from '$lib/server/cookieSecure';

const ACCESS_TOKEN_MAX_AGE = 30 * 60;
const REFRESH_TOKEN_MAX_AGE = 7 * 24 * 60 * 60;

function backendAuthUrl(): string {
  const baseUrl = env.VANTAGE_API_BASE_URL ?? env.BACKEND_API_URL ?? 'http://localhost:8000';
  return `${baseUrl.replace(/\/$/, '')}/auth/login`;
}

function setCookieHeaders(headers: Headers): string[] {
  const maybe = headers as Headers & { getSetCookie?: () => string[] };
  if (typeof maybe.getSetCookie === 'function') return maybe.getSetCookie();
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

export const actions: Actions = {
  default: async ({ cookies, locals, request }) => {
    const formData = await request.formData();
    const email = String(formData.get('email') ?? '').trim();
    const password = String(formData.get('password') ?? '');

    if (!email || !password) {
      return fail(400, {
        message: 'Email and password are required.',
        values: { email }
      });
    }

    let response: Response;
    try {
      response = await fetch(backendAuthUrl(), {
        method: 'POST',
        headers: {
          accept: 'application/json',
          'content-type': 'application/json'
        },
        body: JSON.stringify({ email, password })
      });
    } catch {
      return fail(502, {
        message: 'Unable to reach the authentication service. Please try again shortly.',
        values: { email }
      });
    }

    if (!response.ok) {
      let detail = 'Unable to sign in. Please check your details and try again.';
      try {
        const body = (await response.json()) as { detail?: unknown };
        if (typeof body.detail === 'string') detail = body.detail;
      } catch {
        // ignore
      }
      return fail(response.status, { message: detail, values: { email } });
    }

    let parsed: { access_token?: string } = {};
    try {
      parsed = (await response.json()) as { access_token?: string };
    } catch {
      parsed = {};
    }

    const secure = cookieSecure();

    if (parsed.access_token) {
      cookies.set('access_token', parsed.access_token, {
        httpOnly: true,
        maxAge: ACCESS_TOKEN_MAX_AGE,
        path: '/',
        sameSite: 'lax',
        secure
      });
    }

    const refreshToken = pickCookie(response.headers, 'refresh_token');
    if (refreshToken) {
      cookies.set('refresh_token', refreshToken, {
        httpOnly: true,
        maxAge: REFRESH_TOKEN_MAX_AGE,
        path: '/',
        sameSite: 'lax',
        secure
      });
    }

    // Apply the account's stored UI preferences to the theme cookies so the
    // user's last chosen look greets them right away — and so a previous
    // user's theme on this browser never carries over. Best-effort:
    // theming must never block a login.
    try {
      const prefsResp = await locals.backendFetch('/auth/me/prefs');
      const prefs = prefsResp.ok
        ? ((await prefsResp.json()) as {
            theme?: string;
            mode?: string;
            consumer_style?: string;
          })
        : {};
      writePreferencesToCookies(
        (name, value, opts) => cookies.set(name, value, opts),
        {
          theme: isThemeName(prefs.theme) ? prefs.theme : DEFAULT_THEME,
          mode: isModeName(prefs.mode) ? prefs.mode : DEFAULT_MODE
        },
        secure
      );
      if (isConsumerStyle(prefs.consumer_style)) {
        cookies.set(CONSUMER_STYLE_COOKIE, prefs.consumer_style, {
          path: '/',
          maxAge: 60 * 60 * 24 * 365,
          sameSite: 'lax',
          httpOnly: false,
          secure
        });
      } else {
        cookies.delete(CONSUMER_STYLE_COOKIE, { path: '/' });
      }
    } catch {
      // ignore — cosmetic only
    }

    // Look up the role to find this user's dashboard route. locals.backendFetch
    // now picks up the cookies we just set on the response.
    let dashboard = 'admin/dashboard';
    try {
      const role = await loadUiRole(locals.backendFetch);
      if (role.dashboard_route) {
        dashboard = role.dashboard_route.replace(/^\/+/, '');
      }
    } catch {
      // Fall back to admin/dashboard. The role gate on the destination will
      // catch any mismatch and surface a 403 if appropriate.
    }

    redirect(303, `/${dashboard}`);
  }
};

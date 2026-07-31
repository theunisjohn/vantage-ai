import { env } from '$env/dynamic/private';
import { fail, redirect, type Actions } from '@sveltejs/kit';
import type { PageServerLoad } from './$types';
import { isValidPassword, PASSWORD_RULE_MESSAGE } from '$lib/password';
import { cookieSecure } from '$lib/server/cookieSecure';
import { rootAdminExists } from '$lib/server/bootstrap';

// Once a root admin exists the setup wizard is permanently closed: creating a
// second root is a 403 on the backend, so don't even render the form. Send
// visitors to the login screen — the layout gate forwards an already
// authenticated admin on to their dashboard from there.
export const load: PageServerLoad = async () => {
  if (await rootAdminExists()) {
    redirect(307, '/login/admin');
  }
  return {};
};

const ACCESS_TOKEN_MAX_AGE = 30 * 60;
const REFRESH_TOKEN_MAX_AGE = 7 * 24 * 60 * 60;

function backendUrl(path: string): string {
  const baseUrl = env.VANTAGE_API_BASE_URL ?? env.BACKEND_API_URL ?? 'http://localhost:8000';
  return `${baseUrl.replace(/\/$/, '')}${path}`;
}

// Cookie extraction mirrors /login/admin: the backend sets refresh_token via
// Set-Cookie, which we re-issue on our own response so the SvelteKit proxy
// fetch picks it up on subsequent requests.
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
  default: async ({ cookies, request }) => {
    const formData = await request.formData();
    const fullName = String(formData.get('full_name') ?? '').trim();
    const email = String(formData.get('email') ?? '').trim();
    const password = String(formData.get('password') ?? '');

    if (!email || !password) {
      return fail(400, {
        message: 'Email and password are required.',
        values: { full_name: fullName, email }
      });
    }

    if (!isValidPassword(password)) {
      return fail(400, {
        message: PASSWORD_RULE_MESSAGE,
        values: { full_name: fullName, email }
      });
    }

    let setupResponse: Response;
    try {
      setupResponse = await fetch(backendUrl('/auth/setup'), {
        method: 'POST',
        headers: { accept: 'application/json', 'content-type': 'application/json' },
        body: JSON.stringify({ email, full_name: fullName || null, password })
      });
    } catch {
      return fail(502, {
        message: 'Unable to reach the backend. Please try again shortly.',
        values: { full_name: fullName, email }
      });
    }

    if (!setupResponse.ok) {
      let detail = 'Unable to create the admin account.';
      try {
        const body = (await setupResponse.json()) as { detail?: unknown };
        if (typeof body.detail === 'string') detail = body.detail;
      } catch {
        // ignore
      }
      return fail(setupResponse.status, {
        message: detail,
        values: { full_name: fullName, email }
      });
    }

    // Sign the fresh admin in right away so the provider setup step (which
    // needs an authenticated session) follows without a login detour.
    let loginResponse: Response | null = null;
    try {
      loginResponse = await fetch(backendUrl('/auth/login'), {
        method: 'POST',
        headers: { accept: 'application/json', 'content-type': 'application/json' },
        body: JSON.stringify({ email, password })
      });
    } catch {
      loginResponse = null;
    }

    if (!loginResponse?.ok) {
      // Account exists but auto-login failed; fall back to the login screen.
      redirect(303, '/login/admin');
    }

    let parsed: { access_token?: string } = {};
    try {
      parsed = (await loginResponse.json()) as { access_token?: string };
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

    const refreshToken = pickCookie(loginResponse.headers, 'refresh_token');
    if (refreshToken) {
      cookies.set('refresh_token', refreshToken, {
        httpOnly: true,
        maxAge: REFRESH_TOKEN_MAX_AGE,
        path: '/',
        sameSite: 'lax',
        secure
      });
    }

    redirect(303, '/setup/providers/completion');
  }
};

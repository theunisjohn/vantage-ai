import { env } from '$env/dynamic/private';
import { json, type RequestHandler } from '@sveltejs/kit';
import { cookieSecure } from '$lib/server/cookieSecure';

type BackendLoginResponse = {
  access_token?: string;
  token_type?: string;
};

const ACCESS_TOKEN_MAX_AGE = 30 * 60;
const REFRESH_TOKEN_MAX_AGE = 7 * 24 * 60 * 60;

function backendAuthUrl() {
  const baseUrl = env.BACKEND_API_URL ?? 'http://localhost:8000';
  return `${baseUrl.replace(/\/$/, '')}/auth/login`;
}

function setCookieHeaders(headers: Headers) {
  const maybeHeaders = headers as Headers & { getSetCookie?: () => string[] };
  if (typeof maybeHeaders.getSetCookie === 'function') {
    return maybeHeaders.getSetCookie();
  }

  const setCookie = headers.get('set-cookie');
  return setCookie ? setCookie.split(/,(?=\s*[^;,=]+=[^;,]+)/) : [];
}

function cookieValue(headers: Headers, name: string) {
  for (const header of setCookieHeaders(headers)) {
    const match = header.match(new RegExp(`(?:^|;\\s*)${name}=([^;]*)`));
    if (match?.[1]) return match[1];
  }

  return undefined;
}

export const POST: RequestHandler = async ({ cookies, request }) => {
  const body = await request.text();

  let backendResponse: Response;
  try {
    backendResponse = await fetch(backendAuthUrl(), {
      method: 'POST',
      headers: {
        accept: 'application/json',
        'content-type': request.headers.get('content-type') ?? 'application/json'
      },
      body
    });
  } catch {
    return json(
      { detail: 'Unable to reach the authentication service. Please try again shortly.' },
      { status: 502 }
    );
  }

  const responseBody = await backendResponse.text();
  const contentType = backendResponse.headers.get('content-type') ?? 'application/json';

  if (backendResponse.ok) {
    const secure = cookieSecure();
    let parsedBody: BackendLoginResponse = {};

    try {
      parsedBody = JSON.parse(responseBody) as BackendLoginResponse;
    } catch {
      parsedBody = {};
    }

    if (parsedBody.access_token) {
      cookies.set('access_token', parsedBody.access_token, {
        httpOnly: true,
        maxAge: ACCESS_TOKEN_MAX_AGE,
        path: '/',
        sameSite: 'lax',
        secure
      });
    }

    const refreshToken = cookieValue(backendResponse.headers, 'refresh_token');
    if (refreshToken) {
      cookies.set('refresh_token', refreshToken, {
        httpOnly: true,
        maxAge: REFRESH_TOKEN_MAX_AGE,
        path: '/',
        sameSite: 'lax',
        secure
      });
    }
  }

  return new Response(responseBody, {
    status: backendResponse.status,
    headers: {
      'content-type': contentType
    }
  });
};

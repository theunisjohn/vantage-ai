import { fail, type Actions } from '@sveltejs/kit';
import type { PageServerLoad } from './$types';
import {
  MODE_COOKIE,
  THEME_COOKIE,
  readPreferencesFromCookie
} from '$lib/theme/cookie';
import { isModeName, isThemeName } from '$lib/theme/themes';
import { cookieSecure } from '$lib/server/cookieSecure';

export const load: PageServerLoad = async ({ cookies }) => {
  // /preferences is allowlisted in the root layout gate, so it works whether
  // or not the user is authenticated. `role` is provided by the parent layout
  // (null when unauthenticated).
  const preferences = readPreferencesFromCookie(
    cookies.get(THEME_COOKIE),
    cookies.get(MODE_COOKIE)
  );

  return { preferences };
};

const COOKIE_MAX_AGE = 60 * 60 * 24 * 365;

export const actions: Actions = {
  save: async ({ cookies, request }) => {
    const formData = await request.formData();
    const theme = formData.get('theme');
    const mode = formData.get('mode');

    if (!isThemeName(theme) || !isModeName(mode)) {
      return fail(400, { message: 'Invalid theme or mode value.' });
    }

    const opts = {
      path: '/',
      maxAge: COOKIE_MAX_AGE,
      sameSite: 'lax' as const,
      httpOnly: false,
      secure: cookieSecure()
    };

    cookies.set(THEME_COOKIE, theme, opts);
    cookies.set(MODE_COOKIE, mode, opts);

    return { success: true, preferences: { theme, mode } };
  }
};

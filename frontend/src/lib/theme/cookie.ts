import {
  DEFAULT_MODE,
  DEFAULT_THEME,
  isModeName,
  isThemeName,
  type ModeName,
  type ThemeName
} from '$lib/theme/themes';

export const THEME_COOKIE = 'vantage_theme';
export const MODE_COOKIE = 'vantage_mode';
const COOKIE_MAX_AGE = 60 * 60 * 24 * 365; // 1 year

export type ThemePreferences = {
  theme: ThemeName;
  mode: ModeName;
};

export function readPreferencesFromCookie(
  rawTheme: string | undefined,
  rawMode: string | undefined
): ThemePreferences {
  return {
    theme: isThemeName(rawTheme) ? rawTheme : DEFAULT_THEME,
    mode: isModeName(rawMode) ? rawMode : DEFAULT_MODE
  };
}

/** Auth-facing pages (login, invite acceptance, password reset) always render
 *  in the neutral default look — never a previous user's stored theme.
 *
 *  Both the HTML transform in hooks.server.ts and the layout load must agree
 *  on this: if the load hands the client the cookie's theme while the served
 *  document was neutralised, the store and the DOM disagree from the first
 *  paint and the mismatch only surfaces on the next full page load. */
export function usesNeutralChrome(pathname: string): boolean {
  return (
    pathname.startsWith('/login') ||
    pathname.startsWith('/invite') ||
    pathname.startsWith('/reset')
  );
}

type CookieSetter = (
  name: string,
  value: string,
  options: {
    path: string;
    maxAge: number;
    sameSite: 'lax';
    httpOnly: false;
    secure: boolean;
  }
) => void;

export function writePreferencesToCookies(
  setCookie: CookieSetter,
  prefs: ThemePreferences,
  secure: boolean
): void {
  const opts = {
    path: '/',
    maxAge: COOKIE_MAX_AGE,
    sameSite: 'lax' as const,
    httpOnly: false as const,
    secure
  };
  setCookie(THEME_COOKIE, prefs.theme, opts);
  setCookie(MODE_COOKIE, prefs.mode, opts);
}

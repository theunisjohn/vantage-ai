import {
  DEFAULT_MODE,
  DEFAULT_THEME,
  type ModeName,
  type ThemeName
} from '$lib/theme/themes';
import { THEME_COOKIE, MODE_COOKIE } from '$lib/theme/cookie';

const COOKIE_MAX_AGE = 60 * 60 * 24 * 365;

class ThemePreferences {
  theme = $state<ThemeName>(DEFAULT_THEME);
  mode = $state<ModeName>(DEFAULT_MODE);

  /** Initialize from SSR-provided values. Called from +layout.svelte on every
   *  load, including client-side navigations after a login redirect.
   *
   *  The document attributes are re-applied, not just the store fields: the
   *  login flow writes the account's stored theme to the cookies *after* the
   *  login page's HTML was already served in the neutral look, and a
   *  client-side redirect never re-renders <html>. Without this the DOM keeps
   *  the login page's mode until the next full page load (e.g. the
   *  agent-builder create form's native POST), which then snapped the whole
   *  UI to the cookie's mode with no user action. */
  hydrate(initial: { theme: ThemeName; mode: ModeName }) {
    this.theme = initial.theme;
    this.mode = initial.mode;
    this.applyToDocument();
  }

  setTheme(theme: ThemeName) {
    this.theme = theme;
    this.persist();
    this.applyToDocument();
  }

  setMode(mode: ModeName) {
    this.mode = mode;
    this.persist();
    this.applyToDocument();
  }

  toggleMode() {
    this.setMode(this.mode === 'dark' ? 'light' : 'dark');
  }

  applyToDocument() {
    if (typeof document === 'undefined') return;
    document.documentElement.setAttribute('data-theme', this.theme);
    document.documentElement.setAttribute('data-mode', this.mode);
  }

  private persist() {
    if (typeof document === 'undefined') return;
    const secure = location.protocol === 'https:' ? '; Secure' : '';
    document.cookie = `${THEME_COOKIE}=${this.theme}; path=/; max-age=${COOKIE_MAX_AGE}; SameSite=Lax${secure}`;
    document.cookie = `${MODE_COOKIE}=${this.mode}; path=/; max-age=${COOKIE_MAX_AGE}; SameSite=Lax${secure}`;
    // Also store per user server-side so the last chosen look follows the
    // account across browsers (reapplied at login). Best-effort.
    void fetch('/api/auth/prefs', {
      method: 'PATCH',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ theme: this.theme, mode: this.mode })
    }).catch(() => {});
  }
}

export const themePreferences = new ThemePreferences();

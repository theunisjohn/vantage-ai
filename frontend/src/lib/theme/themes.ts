/* Vantage is the only palette; the user-facing choice is light vs dark.
 * THEME_NAMES stays an array so stale palette cookies ('oceanic', 'slate')
 * simply fail validation and fall back to the default. */
export const THEME_NAMES = ['vantage'] as const;
export const MODE_NAMES = ['light', 'dark'] as const;

export type ThemeName = (typeof THEME_NAMES)[number];
export type ModeName = (typeof MODE_NAMES)[number];

export const DEFAULT_THEME: ThemeName = 'vantage';
export const DEFAULT_MODE: ModeName = 'light';

export function isThemeName(value: unknown): value is ThemeName {
  return typeof value === 'string' && (THEME_NAMES as readonly string[]).includes(value);
}

export function isModeName(value: unknown): value is ModeName {
  return typeof value === 'string' && (MODE_NAMES as readonly string[]).includes(value);
}

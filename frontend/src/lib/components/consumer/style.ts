/** Consumer-dashboard visual styles.
 *
 *  These are scoped to the consumer surface only — they are deliberately
 *  independent from the global `data-theme`/`data-mode` contract that the
 *  admin/ML/DE consoles read, so switching them never touches those
 *  dashboards. The selection persists in its own cookie so SSR can render
 *  the right shell without a flash. */
export const CONSUMER_STYLES = ['standard', 'atelier', 'terminal', 'playhouse'] as const;
export type ConsumerStyle = (typeof CONSUMER_STYLES)[number];

export const DEFAULT_CONSUMER_STYLE: ConsumerStyle = 'standard';
export const CONSUMER_STYLE_COOKIE = 'vantage_consumer_style';

export const CONSUMER_STYLE_META: Record<
  ConsumerStyle,
  { label: string; tagline: string; fontsHref: string }
> = {
  standard: {
    label: 'Standard',
    tagline: 'Vantage house style · follows light/dark',
    // Uses the app's bundled fonts; nothing external to load.
    fontsHref: ''
  },
  atelier: {
    label: 'Atelier',
    tagline: 'Editorial · serif · ivory & bordeaux',
    fontsHref:
      'https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=Playfair+Display:ital,wght@0,400;0,500;0,600;0,700;1,400&display=swap'
  },
  terminal: {
    label: 'Terminal',
    tagline: 'Ops console · mono · matrix green',
    fontsHref:
      'https://fonts.googleapis.com/css2?family=JetBrains+Mono:ital,wght@0,400;0,500;0,700;1,400&family=Orbitron:wght@600;800&display=swap'
  },
  playhouse: {
    label: 'Playhouse',
    tagline: 'Clay · rounded · tangerine & blueberry',
    fontsHref:
      'https://fonts.googleapis.com/css2?family=Fredoka:wght@400;500;600;700&family=Nunito:wght@400;500;600;700;800&display=swap'
  }
};

export function isConsumerStyle(value: unknown): value is ConsumerStyle {
  return typeof value === 'string' && (CONSUMER_STYLES as readonly string[]).includes(value);
}

/** Persist the chosen style client-side (cookie for SSR) and per user
 *  server-side so it follows the account across browsers. */
export function persistConsumerStyle(style: ConsumerStyle) {
  if (typeof document === 'undefined') return;
  const secure = location.protocol === 'https:' ? '; Secure' : '';
  document.cookie = `${CONSUMER_STYLE_COOKIE}=${style}; path=/; max-age=${60 * 60 * 24 * 365}; SameSite=Lax${secure}`;
  void fetch('/api/auth/prefs', {
    method: 'PATCH',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ consumer_style: style })
  }).catch(() => {});
}

/** Shared sign-out used by every style's /me menu. */
export async function signOut() {
  try {
    await fetch('/api/auth/logout', { method: 'POST' });
  } catch {
    // ignore — endpoint always clears local cookies; navigation handles the rest
  }
  window.location.href = '/login/admin';
}

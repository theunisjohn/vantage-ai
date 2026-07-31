/**
 * Route access-control helpers used by the root layout gate.
 *
 * The gate runs only for **page loads** (via `+layout.server.ts`). Server
 * endpoint handlers (`+server.ts`) authenticate via `locals.backendFetch`
 * and the backend's own role checks; they don't go through this gate.
 *
 * Matching rule for `resolveNavId`: longest path-component prefix wins,
 * so `/llm` matches `/llm/foo` but never `/llmrouter`.
 */

import { isNavLink, type UiNavItem, type UiNavLink } from '$lib/types/uirole';

/** Patterns are matched as exact paths, unless they end with `/*`, in which
 *  case the prefix (minus `/*`) is matched as a path-component prefix. */
export const PUBLIC_PATH_PATTERNS: readonly string[] = [
  '/',
  '/login/admin',
  '/login/forgot',
  '/setup/admin',
  '/setup/providers/*',
  '/preferences',
  '/api/auth/*',
  // Invite acceptance: the invitee has no account session yet by definition.
  '/invite/*',
  // Password reset: the whole point is that the user can't sign in.
  '/reset/*'
];

function normalisePath(pathname: string): string {
  if (!pathname) return '/';
  if (pathname === '/') return '/';
  return pathname.endsWith('/') ? pathname.slice(0, -1) : pathname;
}

export function isPublicPath(pathname: string): boolean {
  const p = normalisePath(pathname);
  for (const pattern of PUBLIC_PATH_PATTERNS) {
    if (pattern.endsWith('/*')) {
      const prefix = pattern.slice(0, -2);
      if (p === prefix || p.startsWith(prefix + '/')) return true;
    } else if (p === pattern) {
      return true;
    }
  }
  return false;
}

/** Resolve the current pathname to the longest-matching navitem id.
 *
 *  Returns `null` when no navitem path is a component-prefix of `pathname`.
 *  The caller (the layout gate) treats `null` as "not authorised" and throws
 *  403. Note: every URL the app should reach must have *some* navitem entry
 *  whose `path` is a component-prefix of it. Detail routes such as
 *  `/agentbuilder/<id>` therefore require a navitem with `path:
 *  "/agentbuilder"` — even if the sidebar links elsewhere.
 */
export function resolveNavId(
  pathname: string,
  navitems: readonly UiNavItem[]
): string | null {
  const p = normalisePath(pathname);
  let best: UiNavLink | null = null;
  for (const nav of navitems) {
    if (!nav || !isNavLink(nav)) continue;
    if (!nav.path || nav.path === '/') continue;
    const navPath = normalisePath(nav.path);
    if (p === navPath || p.startsWith(navPath + '/')) {
      if (!best || navPath.length > normalisePath(best.path).length) {
        best = nav;
      }
    }
  }
  return best?.id ?? null;
}

/** True when `pathname` is (under) the role's own landing dashboard route.
 *
 *  Each role's `dashboard_route` (e.g. "mlengineer/dashboard") is where the
 *  logo / login lands them, but it isn't necessarily a sidebar navitem — so
 *  the gate would otherwise 403 it. Authorising the route here lets every
 *  role reach its own dashboard without needing a (visible) nav entry.
 */
export function isRoleDashboardRoute(
  pathname: string,
  dashboardRoute: string | undefined | null
): boolean {
  if (!dashboardRoute) return false;
  const route = dashboardRoute.startsWith('/') ? dashboardRoute : `/${dashboardRoute}`;
  const target = normalisePath(route);
  const p = normalisePath(pathname);
  return p === target || p.startsWith(target + '/');
}

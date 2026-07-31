import { error, redirect } from '@sveltejs/kit';
import type { LayoutServerLoad } from './$types';
import {
  MODE_COOKIE,
  THEME_COOKIE,
  readPreferencesFromCookie,
  usesNeutralChrome
} from '$lib/theme/cookie';
import { DEFAULT_MODE, DEFAULT_THEME } from '$lib/theme/themes';
import { loadCurrentUser, loadUiRole } from '$lib/server/uirole';
import { isPublicPath, isRoleDashboardRoute, resolveNavId } from '$lib/server/access';
import { completionProviderMissing, rootAdminMissing } from '$lib/server/bootstrap';

export const load: LayoutServerLoad = async ({ cookies, locals, url }) => {
  // Mirrors the HTML transform in hooks.server.ts — the client store must
  // hydrate with exactly what was painted into the served document.
  const preferences = usesNeutralChrome(url.pathname)
    ? { theme: DEFAULT_THEME, mode: DEFAULT_MODE }
    : readPreferencesFromCookie(cookies.get(THEME_COOKIE), cookies.get(MODE_COOKIE));

  const pathname = url.pathname;

  // Blank-install gate: until the root admin exists, the only reachable page
  // is the admin setup screen — login, invites, and every app route redirect
  // there. The provider setup step that follows needs no exception: by the
  // time it loads, the root exists and the gate is off.
  const normalised = pathname !== '/' && pathname.endsWith('/')
    ? pathname.slice(0, -1)
    : pathname;
  if (normalised !== '/setup/admin' && (await rootAdminMissing())) {
    redirect(307, '/setup/admin');
  }

  // Second init stage: root exists but no completion provider is configured
  // yet — only the provider setup screen is reachable. /setup/admin stays
  // allowed (its own gate above handles the pre-root case; excluding it here
  // would bounce the two setup screens off each other), and the login/reset
  // pages stay allowed because the provider screen itself requires a session:
  // redirecting them here would loop an unauthenticated visitor forever.
  const allowedDuringProviderSetup =
    normalised === '/setup/admin' ||
    normalised === '/setup/providers/completion' ||
    normalised.startsWith('/login') ||
    normalised.startsWith('/reset');
  if (!allowedDuringProviderSetup && (await completionProviderMissing(locals.backendFetch))) {
    redirect(307, '/setup/providers/completion');
  }

  const user = await loadCurrentUser(locals.backendFetch);

  if (isPublicPath(pathname)) {
    return { preferences, user, role: null, activeNavId: null };
  }

  if (!user) {
    redirect(307, '/login/admin');
  }

  // Consumer-facing pages are authenticated but live outside the
  // admin-driven ui_roles nav tree. They still need the user's role for
  // chrome and chat (e.g. require_minimum_role on the backend), but they
  // shouldn't 403 just because the route isn't listed in navitems.
  if (pathname === '/consumer' || pathname.startsWith('/consumer/')) {
    const role = await loadUiRole(locals.backendFetch).catch(() => null);
    return { preferences, user, role, activeNavId: null };
  }

  const role = await loadUiRole(locals.backendFetch);
  const activeNavId = resolveNavId(pathname, role.navitems ?? []);
  // The role's own landing dashboard (dashboard_route) is reachable even when
  // it isn't a sidebar navitem — otherwise e.g. /mlengineer/dashboard 403s.
  if (activeNavId === null && !isRoleDashboardRoute(pathname, role.dashboard_route)) {
    throw error(403, 'You are not authorised to view this page.');
  }

  return { preferences, user, role, activeNavId };
};

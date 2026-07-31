import { env } from '$env/dynamic/private';

export type BootstrapChecks = {
  hasRootAdmin: boolean;
  hasCompletionProvider: boolean;
  needsAuthentication: boolean;
};

type ProviderResponse = {
  llm_type?: string;
  is_activated?: boolean;
};

type BackendFetch = (path: string, init?: RequestInit) => Promise<Response>;

const API_BASE_URL =
  env.VANTAGE_API_BASE_URL ?? env.BACKEND_API_URL ?? 'http://localhost:8000';

export function resolveBootstrapRoute(checks: BootstrapChecks) {
  if (!checks.hasRootAdmin) {
    return '/setup/admin';
  }

  if (checks.needsAuthentication) {
    return '/login/admin';
  }

  if (!checks.hasCompletionProvider) {
    return '/setup/providers/completion';
  }

  return '/admin/dashboard';
}

export async function getBootstrapChecks(
  backendFetch: BackendFetch
): Promise<BootstrapChecks> {
  const hasRootAdmin = await getHasRootAdmin();

  if (!hasRootAdmin) {
    return {
      hasRootAdmin,
      hasCompletionProvider: false,
      needsAuthentication: false
    };
  }

  const providers = await getProviders(backendFetch);

  if (providers === 'unauthorized') {
    return {
      hasRootAdmin,
      hasCompletionProvider: false,
      needsAuthentication: true
    };
  }

  return {
    hasRootAdmin,
    hasCompletionProvider: providers.some(
      (provider) => provider.llm_type === 'completion' && provider.is_activated !== false
    ),
    needsAuthentication: false
  };
}

// The init-gate probes run on every page load, so cache a positive answer
// briefly. Deliberately no process-lifetime memo: databases get wiped (dev
// resets, restores), and a stale "already initialised" would disable the
// gate until the frontend server restarts.
const INIT_PROBE_CACHE_MS = 10_000;
let rootSeenAt = 0;
let completionProviderSeenAt = 0;

/** True only when the backend positively reports that no root admin exists.
 *  Backend errors fail open (false) so an outage doesn't trap every page
 *  behind the setup screen. */
export async function rootAdminMissing(): Promise<boolean> {
  if (Date.now() - rootSeenAt < INIT_PROBE_CACHE_MS) return false;

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL.replace(/\/$/, '')}/auth/hasroot`);
  } catch {
    return false;
  }

  if (!response.ok) return false;

  try {
    const body = (await response.json()) as { has_root?: boolean };
    if (body.has_root) {
      rootSeenAt = Date.now();
      return false;
    }
    return true;
  } catch {
    return false;
  }
}

/** True only when the backend positively reports that no activated completion
 *  provider exists yet. Unauthenticated (401/403) and failed responses fail
 *  open (false): auth is the login gate's job, and an outage must not trap
 *  every page behind the setup screen. */
export async function completionProviderMissing(
  backendFetch: BackendFetch
): Promise<boolean> {
  if (Date.now() - completionProviderSeenAt < INIT_PROBE_CACHE_MS) return false;

  let response: Response;
  try {
    response = await backendFetch('/llm/providers');
  } catch {
    return false;
  }

  if (!response.ok) return false;

  let providers: ProviderResponse[];
  try {
    providers = (await response.json()) as ProviderResponse[];
  } catch {
    return false;
  }

  const hasCompletion = providers.some(
    (provider) => provider.llm_type === 'completion' && provider.is_activated !== false
  );
  if (hasCompletion) {
    completionProviderSeenAt = Date.now();
    return false;
  }
  return true;
}

/** True only when the backend positively confirms a root admin exists.
 *  Unreachable backends and non-OK/unparseable responses return false so a
 *  transient outage never traps a genuine blank install behind a redirect
 *  away from the setup wizard. Used to close the wizard once root exists. */
export async function rootAdminExists(): Promise<boolean> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL.replace(/\/$/, '')}/auth/hasroot`);
  } catch {
    return false;
  }

  if (!response.ok) return false;

  try {
    const body = (await response.json()) as { has_root?: boolean };
    return Boolean(body.has_root);
  } catch {
    return false;
  }
}

async function getHasRootAdmin(): Promise<boolean> {
  let response: Response;

  try {
    response = await fetch(`${API_BASE_URL.replace(/\/$/, '')}/auth/hasroot`);
  } catch {
    return false;
  }

  if (!response.ok) {
    return true;
  }

  const body = (await response.json()) as { has_root?: boolean };
  return Boolean(body.has_root);
}

async function getProviders(backendFetch: BackendFetch) {
  let response: Response;

  try {
    response = await backendFetch('/llm/providers');
  } catch {
    return [];
  }

  if (response.status === 401 || response.status === 403) {
    return 'unauthorized' as const;
  }

  if (!response.ok) {
    return [];
  }

  return (await response.json()) as ProviderResponse[];
}

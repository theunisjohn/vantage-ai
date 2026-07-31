import { redirect } from '@sveltejs/kit';
import { env } from '$env/dynamic/private';
import type { UiRole } from '$lib/types/uirole';
import type { CurrentUser } from '$lib/types/user';

const API_BASE_URL =
  env.VANTAGE_API_BASE_URL ?? env.BACKEND_API_URL ?? 'http://localhost:8000';

export function backendUrl(path: string): string {
  const base = API_BASE_URL.replace(/\/$/, '');
  const tail = path.startsWith('/') ? path : `/${path}`;
  return `${base}${tail}`;
}

type BackendFetch = (path: string, init?: RequestInit) => Promise<Response>;

export async function loadUiRole(backendFetch: BackendFetch): Promise<UiRole> {
  let response: Response;
  try {
    response = await backendFetch('/auth/uiroles');
  } catch {
    redirect(307, '/login/admin');
  }

  if (response.status === 401 || response.status === 403) {
    redirect(307, '/login/admin');
  }

  if (!response.ok) {
    throw new Error(`Failed to load UI role (status ${response.status})`);
  }

  return (await response.json()) as UiRole;
}

export async function loadCurrentUser(
  backendFetch: BackendFetch
): Promise<CurrentUser | null> {
  let response: Response;
  try {
    response = await backendFetch('/auth/me');
  } catch {
    return null;
  }

  if (!response.ok) return null;
  return (await response.json()) as CurrentUser;
}

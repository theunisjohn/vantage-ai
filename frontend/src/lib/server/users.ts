import { fetchBackendJson } from './dataconnectors';
import type { AdminUser, AdminUserDetail } from '$lib/types/user';

type BackendFetch = (path: string, init?: RequestInit) => Promise<Response>;

export function fetchUsers(backendFetch: BackendFetch) {
  return fetchBackendJson<AdminUser[]>(backendFetch, '/auth/users');
}

export function fetchUser(backendFetch: BackendFetch, id: string) {
  return fetchBackendJson<AdminUserDetail>(backendFetch, `/auth/users/${id}`);
}

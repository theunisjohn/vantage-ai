import { fetchBackendJson } from './dataconnectors';
import type {
  SecurityGroup,
  SecurityGroupDetail,
  SecurityRole
} from '$lib/types/group';

type BackendFetch = (path: string, init?: RequestInit) => Promise<Response>;

export function fetchGroups(backendFetch: BackendFetch) {
  return fetchBackendJson<SecurityGroup[]>(backendFetch, '/auth/groups');
}

export function fetchGroup(backendFetch: BackendFetch, id: string) {
  return fetchBackendJson<SecurityGroupDetail>(backendFetch, `/auth/groups/${id}`);
}

export function fetchRoles(backendFetch: BackendFetch) {
  return fetchBackendJson<SecurityRole[]>(backendFetch, '/auth/roles');
}

export type DocumentCollectionOption = {
  id: string;
  name: string;
};

export function fetchDocumentCollections(backendFetch: BackendFetch) {
  return fetchBackendJson<DocumentCollectionOption[]>(backendFetch, '/data/collections');
}

import { fetchBackendJson } from './dataconnectors';
import type { Skill, SkillRegistryEntry } from '$lib/types/skill';

type BackendFetch = (path: string, init?: RequestInit) => Promise<Response>;

export function fetchSkillRegistry(backendFetch: BackendFetch) {
  return fetchBackendJson<SkillRegistryEntry[]>(
    backendFetch,
    '/workspaces/skills/registry'
  );
}

export function fetchSkills(backendFetch: BackendFetch) {
  return fetchBackendJson<Skill[]>(backendFetch, '/workspaces/skills');
}

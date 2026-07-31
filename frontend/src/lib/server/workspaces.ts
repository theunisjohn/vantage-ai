import { fetchBackendJson } from './dataconnectors';
import type { WorkspaceListItem } from '$lib/types/workspace';

type BackendFetch = (path: string, init?: RequestInit) => Promise<Response>;

export function fetchWorkspaces(backendFetch: BackendFetch) {
  return fetchBackendJson<WorkspaceListItem[]>(backendFetch, '/workspaces');
}

/** Workspaces visible to the calling user via their group memberships.
 *  Used by the consumer dashboard; admins use {@link fetchWorkspaces}. */
export function fetchMyWorkspaces(backendFetch: BackendFetch) {
  return fetchBackendJson<WorkspaceListItem[]>(backendFetch, '/workspaces/mine');
}

export function fetchWorkspace(backendFetch: BackendFetch, id: string) {
  return fetchBackendJson<WorkspaceListItem>(backendFetch, `/workspaces/${id}`);
}

/** Setup-journey step: ask the backend to place the just-created completion
 *  provider and the default system prompt on the default workspace's canvas.
 *  The backend is idempotent (an already-wired canvas is left alone), so this
 *  is safe to call on every setup run. Throws on a non-OK response — callers
 *  in the wizard treat that as non-fatal. */
export async function seedDefaultWorkspaceCanvas(
  backendFetch: BackendFetch,
  llmProviderId: string | null
) {
  const response = await backendFetch('/workspaces/seed-default-canvas', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ llm_provider_id: llmProviderId })
  });
  if (!response.ok) {
    throw new Error(`seed-default-canvas failed (status ${response.status})`);
  }
}

export type PromptListItem = {
  id: string;
  domain: string;
  title: string;
  prompt_text: string;
  workspaces: string[];
};

export function fetchPrompts(backendFetch: BackendFetch) {
  return fetchBackendJson<PromptListItem[]>(backendFetch, '/prompts');
}

import { fetchBackendJson } from './dataconnectors';
import type { LlmProvider } from '$lib/types/dataconnector';
import type { LlmProviderCatalogueEntry } from '$lib/types/llmprovider';

type BackendFetch = (path: string, init?: RequestInit) => Promise<Response>;

export function fetchLlmProviderCatalogue(backendFetch: BackendFetch) {
  return fetchBackendJson<LlmProviderCatalogueEntry[]>(
    backendFetch,
    '/llm/catalogue'
  );
}

export function fetchLlmProvider(backendFetch: BackendFetch, id: string) {
  return fetchBackendJson<LlmProvider>(backendFetch, `/llm/providers/${id}`);
}

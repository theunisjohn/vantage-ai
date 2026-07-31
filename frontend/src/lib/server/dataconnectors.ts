import { redirect } from '@sveltejs/kit';
import type {
  DataConnector,
  DataConnectorCatalogueEntry,
  DataSource,
  DocumentCollection,
  Ingestion,
  LlmProvider,
  PrefectDeployment,
  PrefectFlow,
  PrefectFlowRun
} from '$lib/types/dataconnector';

type BackendFetch = (path: string, init?: RequestInit) => Promise<Response>;

export async function fetchBackendJson<T>(
  backendFetch: BackendFetch,
  path: string
): Promise<T> {
  const response = await backendFetch(path);

  if (response.status === 401 || response.status === 403) {
    redirect(307, '/login/admin');
  }

  if (!response.ok) {
    throw new Error(`Failed to fetch ${path} (status ${response.status})`);
  }

  return (await response.json()) as T;
}

export function fetchConnectors(backendFetch: BackendFetch) {
  return fetchBackendJson<DataConnector[]>(backendFetch, '/data/connectors');
}

export function fetchCatalogue(backendFetch: BackendFetch) {
  return fetchBackendJson<DataConnectorCatalogueEntry[]>(
    backendFetch,
    '/data/catalogue'
  );
}

export function fetchDataSources(backendFetch: BackendFetch) {
  return fetchBackendJson<DataSource[]>(backendFetch, '/data/sources');
}

export function fetchCollections(backendFetch: BackendFetch) {
  return fetchBackendJson<DocumentCollection[]>(backendFetch, '/data/collections');
}

export function fetchDataSource(backendFetch: BackendFetch, id: string) {
  return fetchBackendJson<DataSource>(backendFetch, `/data/sources/${id}`);
}

export function fetchIngestions(backendFetch: BackendFetch) {
  return fetchBackendJson<Ingestion[]>(backendFetch, '/ingestions');
}

export function fetchIngestionsForDataSource(backendFetch: BackendFetch, id: string) {
  return fetchBackendJson<Ingestion[]>(backendFetch, `/data/sources/${id}/ingestions`);
}

export function fetchIngestion(backendFetch: BackendFetch, id: string) {
  return fetchBackendJson<Ingestion>(backendFetch, `/ingestions/${id}`);
}

export function fetchLlmProviders(backendFetch: BackendFetch) {
  return fetchBackendJson<LlmProvider[]>(backendFetch, '/llm/providers');
}

export function fetchPrefectFlows(backendFetch: BackendFetch) {
  return fetchBackendJson<PrefectFlow[]>(backendFetch, '/prefect/flows');
}

export function fetchPrefectDeployments(backendFetch: BackendFetch) {
  return fetchBackendJson<PrefectDeployment[]>(
    backendFetch,
    '/prefect/deployments'
  );
}

export function fetchPrefectFlowRuns(backendFetch: BackendFetch) {
  return fetchBackendJson<PrefectFlowRun[]>(backendFetch, '/prefect/flow-runs');
}

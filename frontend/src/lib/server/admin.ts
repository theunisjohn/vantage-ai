import { fetchBackendJson } from './dataconnectors';

type BackendFetch = (path: string, init?: RequestInit) => Promise<Response>;

/** Shape of `GET /v1/admin/dashboard/overview`. Mirrors the backend
 *  `admin_dashboard_overview` builder; loose because the inner Prefect
 *  shape is large and we only project a subset on the page. */
export type AdminOverviewSystemSummary = {
  turns: number;
  tokens_in_total: number;
  tokens_out_total: number;
  avg_elapsed_seconds: number | null;
  window_start: string | null;
  window_end: string | null;
};

export type AdminOverviewProviderRow = {
  llm_provider_id: string | null;
  provider_name: string;
  tokens_in_total: number;
  tokens_out_total: number;
  turns: number;
};

export type AdminOverviewPrefectRun = {
  id: string;
  name: string | null;
  flow_id: string;
  flow_name: string | null;
  deployment_id: string | null;
  state_type: string | null;
  state_name: string | null;
  start_time: string | null;
  end_time: string | null;
  expected_start_time: string | null;
  total_run_time: number | null;
  estimated_run_time: number | null;
  created: string | null;
};

export type AdminOverviewSystemEvent = {
  id: string;
  source: string;
  level: string;
  message: string;
  created_at: string | null;
};

export type AdminOverviewContentStats = {
  documents: number;
  documents_bytes: number;
  chunks: number;
  chunks_bytes: number;
  collections: number;
  users: number;
  groups: number;
};

export type AdminOverview = {
  active_agents: number;
  window_hours: number;
  /** Null when the backend's content-stats queries fail (it degrades
   *  rather than 500s), and absent against an older backend. */
  content?: AdminOverviewContentStats | null;
  system: AdminOverviewSystemSummary;
  providers: AdminOverviewProviderRow[];
  prefect_runs: AdminOverviewPrefectRun[];
  alerts: {
    prefect_failures: AdminOverviewPrefectRun[];
    system_events: AdminOverviewSystemEvent[];
  };
};

export function fetchAdminOverview(backendFetch: BackendFetch) {
  return fetchBackendJson<AdminOverview>(backendFetch, '/admin/dashboard/overview');
}

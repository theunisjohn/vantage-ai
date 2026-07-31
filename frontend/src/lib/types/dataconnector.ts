export type DataConnectorConfigField = {
  key: string;
  display_label?: string | null;
  description?: string | null;
  icon?: string | null;
  field_type?: 'password' | 'boolean' | 'list' | 'json' | null;
  placeholder?: string | null;
  /** Registry-supplied value used to pre-fill a text field on create (a saved
   *  value always wins in edit mode). */
  default_value?: string | null;
};

export type DataConnectorLocationConfigField = DataConnectorConfigField & {
  required?: boolean;
};

export type DataConnectorLocationConfig = {
  fields: DataConnectorLocationConfigField[];
};

export type DataConnectorDataSourceSpec = {
  location_config: DataConnectorLocationConfig;
  required_config_fields: DataConnectorConfigField[];
  optional_config_fields: DataConnectorConfigField[];
  supported_file_types: string[];
};

export type DataConnectorCatalogueEntry = {
  key: string;
  display_label: string;
  description?: string | null;
  icon?: string | null;
  required_credentials_fields: DataConnectorConfigField[];
  optional_credentials_fields: DataConnectorConfigField[];
  data_source: DataConnectorDataSourceSpec;
};

export type DataConnector = {
  id: string;
  name: string;
  vendor: string;
  identifier: string;
  config: Record<string, unknown> | null;
};

export type DataSource = {
  id: string;
  name: string;
  data_connector_id: string;
  config: Record<string, unknown> | null;
};

export type DocumentCollection = {
  id: string;
  name: string;
};

export type IngestionPolicy = 'reingest' | 'skip';
export type IngestionKind = 'rag' | 'graph' | 'tabular';

export type Ingestion = {
  id: string;
  data_source_id: string;
  kind: IngestionKind;
  name: string | null;
  ingestion_policy: IngestionPolicy;
  share_prepared_docs: boolean;
  embedding_provider_id: string | null;
  llm_provider_id: string | null;
  config: Record<string, unknown> | null;
  /** Canvas node positions (per-ingestion subset of nodes + edges). Lives
   *  on the row separate from the versioned IngestionConfig.config blob;
   *  shape mirrors the frontend's PipelineLayout type. */
  config_layout: Record<string, unknown> | null;
};

export type LlmProviderType = 'completion' | 'embedding';

export type LlmProvider = {
  id: string;
  name: string;
  provider: string;
  llm_type: LlmProviderType | string;
  is_activated: boolean;
  is_default: boolean;
  /** Fixed providers are part of the system setup and cannot be deleted. */
  is_fixed?: boolean;
  config: Record<string, unknown> | null;
};

export type PrefectFlowSpec = {
  prefect_flow_id: string;
  name: string;
  data_source_id: string;
  request_body?: Record<string, unknown>;
};

export type PrefectFlow = {
  id: string;
  name: string;
  spec: PrefectFlowSpec | null;
};

export type PrefectFlowRun = {
  id: string;
  name?: string | null;
  flow_id: string;
  flow_name?: string | null;
  deployment_id?: string | null;
  state_type: string | null;
  state_name: string | null;
  tags?: string[];
  parameters?: Record<string, unknown>;
  work_pool_name?: string | null;
  work_queue_name?: string | null;
  run_count?: number;
  start_time: string | null;
  end_time: string | null;
  expected_start_time: string | null;
  next_scheduled_start_time: string | null;
  total_run_time?: number | null;
  estimated_run_time?: number | null;
  created?: string | null;
  updated?: string | null;
};

export type PrefectDeployment = {
  id: string;
  name: string;
  flow_id: string;
  flow_name: string | null;
  description: string | null;
  paused: boolean;
  status: string | null;
  tags: string[];
  parameters: Record<string, unknown>;
  job_variables: Record<string, unknown>;
  work_pool_name: string | null;
  work_queue_name: string | null;
  entrypoint: string | null;
  path: string | null;
  schedules: Record<string, unknown>[];
  created: string | null;
  updated: string | null;
  last_polled: string | null;
};

export type PrefectTaskRun = {
  id: string;
  name: string | null;
  flow_run_id: string | null;
  task_key: string | null;
  state_type: string | null;
  state_name: string | null;
  state_message: string | null;
  tags: string[];
  start_time: string | null;
  end_time: string | null;
  expected_start_time: string | null;
  total_run_time: number | null;
  estimated_run_time: number | null;
  created: string | null;
  updated: string | null;
};

export type PrefectLog = {
  id: string;
  name: string;
  level: number;
  message: string;
  timestamp: string;
  flow_run_id: string | null;
  task_run_id: string | null;
  created: string | null;
  updated: string | null;
};

export type PrefectRunError = {
  source: string;
  message: string;
  timestamp: string | null;
  level: number | null;
  flow_run_id: string | null;
  task_run_id: string | null;
  state_type: string | null;
  state_name: string | null;
};

export type IngestionLogTraceRow = {
  id: string;
  document_id: string | null;
  document_name: string | null;
  pipeline: string;
  step: string;
  status: string;
  error_message: string | null;
  message: string | null;
  duration_ms: number | null;
  num_chunks: number | null;
  embedding_provider_id: string | null;
  embedding_provider_name: string | null;
  created_at: string;
};

export type AppLogTraceRow = {
  id: string;
  source: string;
  level: string;
  message: string;
  document_id: string | null;
  workspace_id: string | null;
  thread_id: string | null;
  data_source_id: string | null;
  ingestion_id: string | null;
  experiment_id: string | null;
  user_id: string | null;
  context: Record<string, unknown> | null;
  created_at: string;
};

export type PrefectFlowRunTrace = {
  flow_run: PrefectFlowRun;
  task_runs: PrefectTaskRun[];
  logs: PrefectLog[];
  errors: PrefectRunError[];
  ingestion_logs: IngestionLogTraceRow[];
  app_logs: AppLogTraceRow[];
  graph: Record<string, unknown> | null;
};

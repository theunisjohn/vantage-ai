export type WorkspaceListItem = {
  id: string;
  name: string;
  slug: string;
  description: string | null;
  config: Record<string, unknown> | null;
  config_layout: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
  /** When set, the workspace is published (visible to consumers); null = unpublished. */
  published_at: string | null;
  llm_providers: { id: string; llm_provider_id: string; is_default: boolean }[];
  skills: { id: string; skill_id: string }[];
  data_sources: { id: string; data_source_id: string }[];
  prompt_stores: { prompt_store_id: string; prompt_type: string }[];
  groups: string[];
};

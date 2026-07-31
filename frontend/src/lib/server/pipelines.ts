import { fail, redirect, type ActionFailure } from '@sveltejs/kit';
import type { IngestionKind, IngestionPolicy } from '$lib/types/dataconnector';

type BackendFetch = (path: string, init?: RequestInit) => Promise<Response>;

export type PipelineFormValues = Record<string, string>;

export type PipelinePayload = {
  data_source_id: string;
  kind: IngestionKind;
  name: string | null;
  ingestion_policy: IngestionPolicy;
  share_prepared_docs: boolean;
  embedding_provider_id: string | null;
  llm_provider_id: string | null;
  config: Record<string, unknown>;
  /** Canvas node positions for this ingestion. Persisted on the Ingestion
   *  row (not the versioned IngestionConfig). Null = leave server-side
   *  value as-is. */
  config_layout?: Record<string, unknown> | null;
};

export type ParseResult =
  | { ok: true; payload: PipelinePayload }
  | { ok: false; failure: ActionFailure<{ message: string; values: PipelineFormValues }> };

const VALID_KINDS: IngestionKind[] = ['rag', 'graph', 'tabular'];
const VALID_POLICIES: IngestionPolicy[] = ['reingest', 'skip'];
const VALID_CHUNK_STRATEGIES = ['character', 'recursive', 'sentence', 'token', 'semantic'] as const;
const VALID_CLASSIFICATIONS = [
  'UNCLASSIFIED',
  'INTERNAL',
  'CONFIDENTIAL',
  'SECRET',
  'TOP_SECRET'
] as const;

export function parsePipelineForm(formData: FormData): ParseResult {
  const data_source_id = String(formData.get('data_source_id') ?? '').trim();
  const kindRaw = String(formData.get('kind') ?? '').trim();
  const policyRaw = String(formData.get('ingestion_policy') ?? 'skip').trim();
  const name = String(formData.get('name') ?? '').trim();
  const sharedRaw = formData.get('share_prepared_docs');
  const embeddingId = String(formData.get('embedding_provider_id') ?? '').trim();
  const llmId = String(formData.get('llm_provider_id') ?? '').trim();
  const collectionId = String(formData.get('collection_id') ?? '').trim();
  const classification = String(formData.get('classification') ?? 'UNCLASSIFIED').trim();
  const chunkerStrategy = String(formData.get('chunker_strategy') ?? 'character').trim();
  const chunkerSize = String(formData.get('chunker_size') ?? '').trim();
  const chunkerOverlap = String(formData.get('chunker_overlap') ?? '').trim();
  const chunkerBreakpointPercentile = String(
    formData.get('chunker_breakpoint_percentile') ?? ''
  ).trim();
  const chunkerLanguage = String(formData.get('chunker_language') ?? '').trim();
  const chunkerTokenizerProviderId = String(
    formData.get('chunker_tokenizer_provider_id') ?? ''
  ).trim();
  const chunkerEmbeddingProviderId = String(
    formData.get('chunker_embedding_provider_id') ?? ''
  ).trim();
  const entityTypes = String(formData.get('entity_types') ?? '').trim();
  const relationTypes = String(formData.get('relation_types') ?? '').trim();
  const tablesRaw = String(formData.get('tables') ?? '').trim();
  const configRaw = String(formData.get('config') ?? '').trim();
  const configLayoutRaw = String(formData.get('config_layout') ?? '').trim();

  const values: PipelineFormValues = {
    data_source_id,
    kind: kindRaw,
    ingestion_policy: policyRaw,
    name,
    embedding_provider_id: embeddingId,
    llm_provider_id: llmId,
    collection_id: collectionId,
    classification,
    chunker_strategy: chunkerStrategy,
    chunker_size: chunkerSize,
    chunker_overlap: chunkerOverlap,
    chunker_breakpoint_percentile: chunkerBreakpointPercentile,
    chunker_language: chunkerLanguage,
    chunker_tokenizer_provider_id: chunkerTokenizerProviderId,
    chunker_embedding_provider_id: chunkerEmbeddingProviderId,
    entity_types: entityTypes,
    relation_types: relationTypes,
    tables: tablesRaw,
    config: configRaw
  };

  if (!data_source_id) {
    return {
      ok: false,
      failure: fail(400, { message: 'Data source is required.', values })
    };
  }

  if (!VALID_KINDS.includes(kindRaw as IngestionKind)) {
    return {
      ok: false,
      failure: fail(400, { message: `Kind must be one of ${VALID_KINDS.join(', ')}.`, values })
    };
  }
  const kind = kindRaw as IngestionKind;

  if (!VALID_POLICIES.includes(policyRaw as IngestionPolicy)) {
    return {
      ok: false,
      failure: fail(400, {
        message: `Ingestion policy must be one of ${VALID_POLICIES.join(', ')}.`,
        values
      })
    };
  }
  const ingestion_policy = policyRaw as IngestionPolicy;

  let config: Record<string, unknown> = {};
  if (configRaw) {
    try {
      const parsed = JSON.parse(configRaw);
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
        config = parsed as Record<string, unknown>;
      } else {
        return {
          ok: false,
          failure: fail(400, { message: 'Config must be a JSON object.', values })
        };
      }
    } catch {
      return {
        ok: false,
        failure: fail(400, { message: 'Config must be valid JSON.', values })
      };
    }
  }

  // Provider requirements:
  //   rag      → embedding_provider_id required
  //   graph    → llm_provider_id required
  //   tabular  → neither
  if (kind === 'rag' && !embeddingId) {
    return {
      ok: false,
      failure: fail(400, {
        message: 'Embedding provider is required for RAG pipelines.',
        values
      })
    };
  }

  if ((kind === 'rag' || kind === 'graph') && !collectionId) {
    return {
      ok: false,
      failure: fail(400, {
        message: 'Collection is required for RAG and Graph pipelines.',
        values
      })
    };
  }
  if (kind === 'graph' && !llmId) {
    return {
      ok: false,
      failure: fail(400, {
        message: 'LLM provider is required for Graph pipelines.',
        values
      })
    };
  }

  // Collection + classification are governance fields that apply to EVERY
  // kind, including tabular (its typed nodes/edges carry collection_id).
  if (!VALID_CLASSIFICATIONS.includes(classification as (typeof VALID_CLASSIFICATIONS)[number])) {
    return {
      ok: false,
      failure: fail(400, {
        message: `Classification must be one of ${VALID_CLASSIFICATIONS.join(', ')}.`,
        values
      })
    };
  }
  config.collection_id = collectionId || null;
  config.classification = classification || 'UNCLASSIFIED';

  if (kind === 'rag' || kind === 'graph') {
    // clean_text moved off the data source and onto the per-pipeline
    // IngestionConfig — prepare.py reads it from there. Tabular has its
    // own non-text path, so we never emit clean_text for kind=tabular.
    const cleanRaw = formData.get('clean_text');
    if (cleanRaw !== null) {
      config.clean_text = { enabled: String(cleanRaw) === 'true' };
    }
  }

  if (kind === 'rag') {
    if (!VALID_CHUNK_STRATEGIES.includes(chunkerStrategy as (typeof VALID_CHUNK_STRATEGIES)[number])) {
      return {
        ok: false,
        failure: fail(400, {
          message: `Chunking strategy must be one of ${VALID_CHUNK_STRATEGIES.join(', ')}.`,
          values
        })
      };
    }

    const usesSizeOverlap =
      chunkerStrategy === 'character' ||
      chunkerStrategy === 'recursive' ||
      chunkerStrategy === 'sentence' ||
      chunkerStrategy === 'token';

    const chunker: Record<string, unknown> = { strategy: chunkerStrategy };

    if (usesSizeOverlap) {
      const size = Number.parseInt(chunkerSize, 10);
      const overlap = Number.parseInt(chunkerOverlap, 10);
      if (!Number.isInteger(size) || size <= 0) {
        return {
          ok: false,
          failure: fail(400, { message: 'Chunk size must be a positive integer.', values })
        };
      }
      if (!Number.isInteger(overlap) || overlap < 0 || overlap >= size) {
        return {
          ok: false,
          failure: fail(400, {
            message: 'Chunk overlap must be a non-negative integer smaller than the chunk size.',
            values
          })
        };
      }
      chunker.size = size;
      chunker.overlap = overlap;
    }

    if (chunkerStrategy === 'semantic') {
      const pct = Number.parseFloat(chunkerBreakpointPercentile || '95');
      if (!Number.isFinite(pct) || pct <= 0 || pct > 100) {
        return {
          ok: false,
          failure: fail(400, {
            message: 'Breakpoint percentile must be in (0, 100].',
            values
          })
        };
      }
      chunker.breakpoint_percentile = pct;
    }

    if (chunkerStrategy === 'sentence' || chunkerStrategy === 'semantic') {
      if (chunkerLanguage) chunker.language = chunkerLanguage;
    }

    if (chunkerStrategy === 'token' && chunkerTokenizerProviderId) {
      chunker.tokenizer_provider_id = chunkerTokenizerProviderId;
    }

    if (chunkerStrategy === 'semantic' && chunkerEmbeddingProviderId) {
      chunker.embedding_provider_id = chunkerEmbeddingProviderId;
    }

    config.chunker = chunker;
  }

  if (kind === 'graph') {
    config.entity_types = entityTypes
      .split(',')
      .map((value) => value.trim())
      .filter(Boolean);
    // relation_types parallels entity_types — backend's
    // ``ingestion_config.relation_types`` controls the predicates the
    // graph extractor may emit. When the form leaves the textarea blank
    // we omit the key entirely so the backend's
    // ``settings.graph_relation_types`` fallback applies. Strip non-empty
    // tokens, dedupe is left to the backend.
    const parsedRelations = relationTypes
      .split(',')
      .map((value) => value.trim())
      .filter(Boolean);
    if (parsedRelations.length > 0) {
      config.relation_types = parsedRelations;
    }
  }

  if (kind === 'tabular') {
    // The structured editor in PipelineForm serializes its rows into a JSON
    // string on a hidden field; here we parse it and merge into config.tables.
    // If the user also pasted a tables block in the Advanced JSON textarea
    // (configRaw), the structured editor wins — it's the canonical surface.
    if (!tablesRaw) {
      return {
        ok: false,
        failure: fail(400, {
          message: 'At least one table mapping is required for tabular pipelines.',
          values
        })
      };
    }
    let parsedTables: unknown;
    try {
      parsedTables = JSON.parse(tablesRaw);
    } catch {
      return {
        ok: false,
        failure: fail(400, {
          message: 'Tables payload must be valid JSON.',
          values
        })
      };
    }
    if (
      !parsedTables ||
      typeof parsedTables !== 'object' ||
      Array.isArray(parsedTables) ||
      Object.keys(parsedTables as Record<string, unknown>).length === 0
    ) {
      return {
        ok: false,
        failure: fail(400, {
          message: 'At least one table mapping is required for tabular pipelines.',
          values
        })
      };
    }
    config.tables = parsedTables;
  }

  let configLayout: Record<string, unknown> | null | undefined = undefined;
  if (configLayoutRaw) {
    try {
      const parsed = JSON.parse(configLayoutRaw);
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
        configLayout = parsed as Record<string, unknown>;
      }
    } catch {
      // Malformed layout JSON — just drop it; layout is best-effort UI state.
      configLayout = undefined;
    }
  }

  const payload: PipelinePayload = {
    data_source_id,
    kind,
    name: name || null,
    ingestion_policy,
    share_prepared_docs:
      sharedRaw === 'true' || sharedRaw === 'on' || sharedRaw === '1',
    embedding_provider_id: embeddingId || null,
    llm_provider_id: llmId || null,
    config,
    ...(configLayout !== undefined ? { config_layout: configLayout } : {})
  };

  return { ok: true, payload };
}

export async function postPipelineCreate(
  backendFetch: BackendFetch,
  payload: PipelinePayload
): Promise<Response> {
  return backendFetch('/ingestions', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(payload)
  });
}

export async function patchPipeline(
  backendFetch: BackendFetch,
  id: string,
  payload: PipelinePayload
): Promise<Response> {
  return backendFetch(`/ingestions/${id}`, {
    method: 'PATCH',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(payload)
  });
}

export async function handlePipelineResponse(
  response: Response,
  values: PipelineFormValues
): Promise<ActionFailure<{ message: string; values: PipelineFormValues }> | null> {
  if (response.status === 401 || response.status === 403) {
    redirect(307, '/login/admin');
  }
  if (response.ok || response.status === 204) return null;

  let detail = `Backend error (status ${response.status})`;
  try {
    const body = (await response.json()) as { detail?: string };
    if (body.detail) detail = body.detail;
  } catch {
    // ignore
  }
  return fail(response.status, { message: detail, values });
}

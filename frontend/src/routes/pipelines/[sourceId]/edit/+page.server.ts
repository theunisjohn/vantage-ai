import { error, fail, redirect, type Actions } from '@sveltejs/kit';
import type { PageServerLoad } from './$types';
import type { DataSource } from '$lib/types/dataconnector';
import {
  fetchCatalogue,
  fetchCollections,
  fetchConnectors,
  fetchDataSource,
  fetchIngestion,
  fetchIngestionsForDataSource,
  fetchLlmProviders
} from '$lib/server/dataconnectors';
import { vendorSupportsConfigKey } from '$lib/server/datasources';
import {
  handlePipelineResponse,
  parsePipelineForm,
  patchPipeline,
  postPipelineCreate
} from '$lib/server/pipelines';

/**
 * Datasource-scoped pipeline canvas.
 *
 * Loads the data source + every Ingestion row that belongs to it +
 * providers + collections. The canvas treats the datasource as the
 * editable unit; the save action multiplexes per-pipeline POST / PATCH /
 * DELETE based on what the canvas serialises into the form.
 */

export const load: PageServerLoad = async ({ locals, params }) => {
  const id = params.sourceId;
  if (!id) throw error(400, 'Missing data source id');

  // Try as a data source first. If that fails, the URL might be a legacy
  // per-ingestion deep link (`/pipelines/<ingestion_id>/edit`) — resolve
  // the parent data source and redirect to the canonical canvas URL.
  let source = await fetchDataSource(locals.backendFetch, id).catch(() => null);
  if (!source) {
    const ingestion = await fetchIngestion(locals.backendFetch, id).catch(() => null);
    if (ingestion?.data_source_id) {
      redirect(303, `/pipelines/${ingestion.data_source_id}/edit`);
    }
    throw error(404, 'Data source not found');
  }

  const [ingestions, providers, collections] = await Promise.all([
    fetchIngestionsForDataSource(locals.backendFetch, id).catch(() => []),
    fetchLlmProviders(locals.backendFetch).catch(() => []),
    fetchCollections(locals.backendFetch).catch(() => [])
  ]);

  return { source, ingestions, providers, collections };
};

/** Each `pipeline_<index>` block in the form represents one canvas
 *  Pipeline node. We extract them and dispatch to the relevant backend
 *  endpoint (create / update / delete) based on the carried ingestion id. */
type CanvasPipeline = {
  ingestion_id: string | null;  // null = newly-added, must POST
  removed: boolean;             // true = existing row to DELETE
  formData: FormData;           // the per-pipeline subset of form fields
};

/**
 * DataSource.config keys that the connector registry used to declare but no
 * longer accepts. Saving any pipeline does a read-modify-write on the
 * data-source config; without this allowlist a stale key from before the
 * migration round-trips back to the backend and triggers a 400 like
 * ``Unknown data source config fields for '<vendor>': ['clean_text']``.
 *
 * Surgically dropping the known-removed keys here lets legacy rows save
 * cleanly and gradually self-heals the DB on first save.
 */
const LEGACY_DATASOURCE_CONFIG_KEYS = ['clean_text'] as const;

function splitCanvasForm(formData: FormData): {
  pipelines: CanvasPipeline[];
} {
  // The canvas serialises every pipeline's fields with a `pipeline_<i>__`
  // prefix so a single submit carries all of them. We accumulate keys
  // per-prefix and rebuild a FormData each.
  const buckets: Record<string, FormData> = {};
  const meta: Record<string, { id: string; removed: boolean }> = {};

  for (const [key, value] of formData.entries()) {
    const m = key.match(/^pipeline_(\d+)__(.+)$/);
    if (!m) continue;
    const [, idxRaw, field] = m;
    const idx = idxRaw;
    buckets[idx] ??= new FormData();
    if (field === '_ingestion_id') {
      meta[idx] = { id: String(value ?? ''), removed: meta[idx]?.removed ?? false };
    } else if (field === '_removed') {
      meta[idx] = {
        id: meta[idx]?.id ?? '',
        removed: String(value ?? '') === 'true'
      };
    } else {
      buckets[idx].set(field, value);
    }
  }

  const pipelines: CanvasPipeline[] = Object.keys(buckets)
    .sort((a, b) => Number(a) - Number(b))
    .map((idx) => ({
      ingestion_id: meta[idx]?.id || null,
      removed: meta[idx]?.removed === true,
      formData: buckets[idx]
    }));

  return { pipelines };
}

export const actions: Actions = {
  save: async ({ locals, params, request }) => {
    const sourceId = params.sourceId;
    if (!sourceId) throw error(400, 'Missing data source id');

    const formData = await request.formData();
    const { pipelines } = splitCanvasForm(formData);

    const errors: string[] = [];
    const warnings: string[] = [];
    let created = 0;
    let updated = 0;
    let deleted = 0;

    // -- Data source flags (recursive) --------------------------------------
    // The canvas serialises the flag as a top-level field on the form; we
    // read-modify-write the data source's config so any vendor-specific
    // keys we don't manage survive. ``clean_text`` used to live here too
    // but now travels on each pipeline's IngestionConfig (rag/graph only).
    const recursiveRaw = formData.get('datasource_recursive');
    if (recursiveRaw !== null) {
      try {
        let source: DataSource | null = null;
        try {
          source = await fetchDataSource(locals.backendFetch, sourceId);
        } catch {
          source = null;
        }
        const current: Record<string, unknown> = source?.config
          ? { ...(source.config as Record<string, unknown>) }
          : {};
        // Self-heal: drop any keys we know the connector registry no
        // longer accepts. Legacy DataSource rows still carry ``clean_text``
        // from before we moved it onto IngestionConfig; if we round-trip
        // them back to the backend the PATCH endpoint 400s with
        // "Unknown data source config fields". Saving the pipeline once
        // permanently strips the orphan.
        for (const key of LEGACY_DATASOURCE_CONFIG_KEYS) {
          delete current[key];
        }
        // Only vendors whose spec declares `recursive` accept it
        // (confluence/web sources reject the key outright).
        const [catalogue, connectors] = await Promise.all([
          fetchCatalogue(locals.backendFetch),
          fetchConnectors(locals.backendFetch)
        ]);
        const vendor = connectors.find(
          (c) => c.id === source?.data_connector_id
        )?.vendor;
        if (vendorSupportsConfigKey(catalogue, vendor, 'recursive')) {
          current.recursive = String(recursiveRaw) === 'true';
        } else {
          delete current.recursive;
        }
        const response = await locals.backendFetch(`/data/sources/${sourceId}`, {
          method: 'PATCH',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify({ config: current })
        });
        if (!response.ok && response.status !== 204) {
          try {
            const body = (await response.json()) as { detail?: string };
            errors.push(
              body.detail ?? `Data source update failed (status ${response.status})`
            );
          } catch {
            errors.push(`Data source update failed (status ${response.status})`);
          }
        }
      } catch {
        errors.push('Unable to reach the data sources API.');
      }
    }

    for (const p of pipelines) {
      // DELETE path: an existing pipeline removed from the canvas.
      if (p.removed && p.ingestion_id) {
        try {
          const response = await locals.backendFetch(
            `/ingestions/${p.ingestion_id}`,
            { method: 'DELETE' }
          );
          if (!response.ok && response.status !== 204) {
            try {
              const body = (await response.json()) as { detail?: string };
              errors.push(body.detail ?? `Delete failed (status ${response.status})`);
            } catch {
              errors.push(`Delete failed (status ${response.status})`);
            }
          } else {
            deleted += 1;
          }
        } catch {
          errors.push('Unable to reach the pipelines API.');
        }
        continue;
      }
      if (p.removed) continue; // removed but never persisted: nothing to do.

      // The per-pipeline FormData has every field parsePipelineForm needs.
      // Ensure data_source_id is set (the canvas writes it but be defensive).
      if (!p.formData.has('data_source_id')) {
        p.formData.set('data_source_id', sourceId);
      }

      const parsed = parsePipelineForm(p.formData);
      if (!parsed.ok) {
        const message =
          (parsed.failure as unknown as { data?: { message?: string } })?.data
            ?.message ?? 'Invalid pipeline payload.';
        errors.push(message);
        continue;
      }

      try {
        const response = p.ingestion_id
          ? await patchPipeline(locals.backendFetch, p.ingestion_id, parsed.payload)
          : await postPipelineCreate(locals.backendFetch, parsed.payload);
        // Clone before handlePipelineResponse — it may consume the body to
        // extract an error detail. Reading both error JSON and success JSON
        // off the same Response object would otherwise throw on the second
        // read.
        const cloned = response.clone();
        const failure = await handlePipelineResponse(response, {
          data_source_id: parsed.payload.data_source_id,
          kind: parsed.payload.kind
        });
        if (failure) {
          const message =
            (failure as unknown as { data?: { message?: string } })?.data?.message ??
            'Save failed.';
          errors.push(message);
        } else {
          // Soft warnings (e.g. share_prepared_docs mismatch) are returned
          // alongside a 2xx body. The backend has already saved the row;
          // surface the notice in the post-save banner.
          try {
            const body = (await cloned.json()) as { warning?: string };
            if (typeof body.warning === 'string' && body.warning.length > 0) {
              warnings.push(body.warning);
            }
          } catch {
            // ignore — body might not be JSON
          }
          if (p.ingestion_id) {
            updated += 1;
          } else {
            created += 1;
          }
        }
      } catch {
        errors.push('Unable to reach the pipelines API.');
      }
    }

    if (errors.length > 0) {
      return fail(500, {
        message: errors.join(' · '),
        created,
        updated,
        deleted
      });
    }

    // De-duplicate identical warnings — when ing-A and ing-B both warn about
    // their shared peer the message is essentially the same; one line is enough.
    const uniqueWarnings = Array.from(new Set(warnings));
    if (uniqueWarnings.length > 0) {
      // Stay on the canvas so the user can read the banner and react (e.g.
      // flip the peer too if they meant the flags to match). Save IS already
      // committed; this is purely a soft notice.
      return {
        status: 'warning' as const,
        message: uniqueWarnings.join(' · '),
        created,
        updated,
        deleted
      };
    }

    // Success — stay on the canvas and report "Saved." rather than bouncing
    // back to the overview. The client re-seeds its canvas state from the
    // freshly-loaded data (so newly-created pipelines pick up their ids) and
    // the "List" button returns to the overview when the user is ready.
    return {
      status: 'success' as const,
      message: 'Saved.',
      created,
      updated,
      deleted
    };
  },

  /** Delete every pipeline (Ingestion) attached to this data source. The
   *  data source itself is left intact. Lives on the canvas (not the
   *  overview) so the destructive control sits with the thing it edits.
   *  Re-fetches the ingestion set server-side rather than trusting client
   *  state, so it removes exactly what's persisted right now. */
  deletepipelines: async ({ locals, params }) => {
    const sourceId = params.sourceId;
    if (!sourceId) throw error(400, 'Missing data source id');

    let source: DataSource | null = null;
    try {
      source = await fetchDataSource(locals.backendFetch, sourceId);
    } catch {
      source = null;
    }
    const sourceName = source?.name ?? 'this data source';

    const rows = await fetchIngestionsForDataSource(locals.backendFetch, sourceId).catch(
      () => []
    );
    if (rows.length === 0) {
      return fail(400, {
        status: 'error' as const,
        message: `Nothing to delete for ${sourceName}.`
      });
    }

    // One DELETE per ingestion; collect failures so a partial delete reports
    // what happened rather than aborting on the first error.
    const errors: string[] = [];
    let deleted = 0;
    for (const row of rows) {
      let response: Response;
      try {
        response = await locals.backendFetch(`/ingestions/${row.id}`, { method: 'DELETE' });
      } catch {
        errors.push(`Unable to reach the pipelines API for ingestion ${row.id}.`);
        continue;
      }
      if (!response.ok && response.status !== 204) {
        let detail = `Delete failed (status ${response.status})`;
        try {
          const body = (await response.json()) as { detail?: string };
          if (typeof body.detail === 'string') detail = body.detail;
        } catch {
          // ignore
        }
        errors.push(`${row.id}: ${detail}`);
      } else {
        deleted += 1;
      }
    }

    if (errors.length > 0) {
      return fail(500, {
        status: 'error' as const,
        message:
          `Deleted ${deleted}/${rows.length} pipeline(s) for ${sourceName}. ` +
          `Errors: ${errors.join(' · ')}`
      });
    }

    // Nothing left to edit on this canvas — return to the overview.
    redirect(303, '/pipelines');
  }
};

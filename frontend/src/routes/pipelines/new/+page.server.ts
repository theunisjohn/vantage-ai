import { fail, redirect, type Actions } from '@sveltejs/kit';
import type { PageServerLoad } from './$types';
import {
  fetchCatalogue,
  fetchConnectors,
  fetchDataSource,
  fetchDataSources
} from '$lib/server/dataconnectors';
import { vendorSupportsConfigKey } from '$lib/server/datasources';

/**
 * Minimal "new pipeline" form: pick a Data Source, set Recursive on it,
 * then bounce to the canvas where the user actually creates pipelines by
 * dragging Pipeline nodes off the Datasource.
 *
 * We don't create an Ingestion row here — that happens implicitly when
 * the user drops a Pipeline on the canvas and saves. This mirrors the
 * "workspace-then-canvas" flow agentbuilder uses. ``clean_text`` lives on
 * the per-pipeline Pipeline modal now — it's per-ingestion (rag/graph),
 * not per-data-source.
 */

export const load: PageServerLoad = async ({ locals }) => {
  const sources = await fetchDataSources(locals.backendFetch).catch(() => []);
  return { sources };
};

export const actions: Actions = {
  create: async ({ locals, request }) => {
    const formData = await request.formData();
    const dataSourceId = String(formData.get('data_source_id') ?? '').trim();
    const recursive = formData.get('recursive') === 'on';

    if (!dataSourceId) {
      return fail(400, {
        message: 'Pick a data source.',
        values: { data_source_id: dataSourceId, recursive }
      });
    }

    // Read-modify-write: keep any existing config keys we don't manage here
    // (vendor-specific options) and overlay recursive only for vendors whose
    // spec declares it (confluence/web sources reject it).
    let current: Record<string, unknown> = {};
    try {
      const [source, catalogue, connectors] = await Promise.all([
        fetchDataSource(locals.backendFetch, dataSourceId),
        fetchCatalogue(locals.backendFetch),
        fetchConnectors(locals.backendFetch)
      ]);
      const cfg = (source.config ?? {}) as Record<string, unknown>;
      current = { ...cfg };
      const vendor = connectors.find((c) => c.id === source.data_connector_id)?.vendor;
      if (vendorSupportsConfigKey(catalogue, vendor, 'recursive')) {
        current.recursive = recursive;
      } else {
        delete current.recursive;
      }
    } catch {
      // Source may have been deleted between page load and submit; fall
      // through to the PATCH and let the backend surface the 404.
    }

    let response: Response;
    try {
      response = await locals.backendFetch(`/data/sources/${dataSourceId}`, {
        method: 'PATCH',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ config: current })
      });
    } catch {
      return fail(502, {
        message: 'Unable to reach the data sources API.',
        values: { data_source_id: dataSourceId, recursive }
      });
    }

    if (response.status === 401 || response.status === 403) {
      redirect(307, '/login/admin');
    }
    if (!response.ok) {
      let detail = `Backend error (status ${response.status})`;
      try {
        const body = (await response.json()) as { detail?: string };
        if (body.detail) detail = body.detail;
      } catch {
        // ignore
      }
      return fail(response.status, {
        message: detail,
        values: { data_source_id: dataSourceId, recursive }
      });
    }

    redirect(303, `/pipelines/${dataSourceId}/edit`);
  }
};

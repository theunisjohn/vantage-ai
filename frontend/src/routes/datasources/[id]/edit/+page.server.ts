import { error, fail, redirect, type Actions } from '@sveltejs/kit';
import type { PageServerLoad } from './$types';
import {
  fetchCatalogue,
  fetchConnectors,
  fetchDataSource
} from '$lib/server/dataconnectors';
import {
  handleDataSourceResponse,
  parseDataSourceForm,
  patchDataSource
} from '$lib/server/datasources';

export const load: PageServerLoad = async ({ locals, params }) => {
  const [catalogue, connectors, source] = await Promise.all([
    fetchCatalogue(locals.backendFetch),
    fetchConnectors(locals.backendFetch),
    fetchDataSource(locals.backendFetch, params.id).catch(() => null)
  ]);

  if (!source) {
    throw error(404, 'Data source not found');
  }

  return { catalogue, connectors, source };
};

export const actions: Actions = {
  update: async ({ locals, params, request }) => {
    const id = params.id;
    if (!id) throw error(400, 'Missing source id');

    const [formData, catalogue, connectors] = await Promise.all([
      request.formData(),
      fetchCatalogue(locals.backendFetch),
      fetchConnectors(locals.backendFetch)
    ]);

    const result = parseDataSourceForm(
      formData,
      catalogue,
      (id) => connectors.find((c) => c.id === id)?.vendor,
      { partial: true }
    );

    if (!result.ok) return result.failure;

    let response: Response;
    try {
      response = await patchDataSource(locals.backendFetch, id, result.payload);
    } catch {
      return fail(502, {
        message: 'Unable to reach the data sources API.',
        values: {
          name: result.payload.name,
          data_connector_id: result.payload.data_connector_id
        }
      });
    }

    const failure = await handleDataSourceResponse(response, {
      name: result.payload.name,
      data_connector_id: result.payload.data_connector_id
    });
    if (failure) return failure;

    redirect(303, '/datasources');
  },

  delete: async ({ locals, params }) => {
    const id = params.id;
    if (!id) throw error(400, 'Missing source id');

    let response: Response;
    try {
      response = await locals.backendFetch(`/data/sources/${id}`, {
        method: 'DELETE'
      });
    } catch {
      return fail(502, { message: 'Unable to reach the data sources API.' });
    }

    if (response.status === 401 || response.status === 403) {
      redirect(307, '/login/admin');
    }

    if (!response.ok && response.status !== 204) {
      let detail = `Backend error (status ${response.status})`;
      try {
        const body = (await response.json()) as { detail?: string };
        if (body.detail) detail = body.detail;
      } catch {
        // ignore
      }
      return fail(response.status, { message: detail });
    }

    redirect(303, '/datasources');
  }
};

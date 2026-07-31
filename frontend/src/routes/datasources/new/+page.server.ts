import { redirect, type Actions } from '@sveltejs/kit';
import type { PageServerLoad } from './$types';
import { fetchCatalogue, fetchConnectors } from '$lib/server/dataconnectors';
import {
  handleDataSourceResponse,
  parseDataSourceForm,
  postDataSourceCreate
} from '$lib/server/datasources';

export const load: PageServerLoad = async ({ locals }) => {
  const [catalogue, connectors] = await Promise.all([
    fetchCatalogue(locals.backendFetch),
    fetchConnectors(locals.backendFetch)
  ]);

  return { catalogue, connectors };
};

export const actions: Actions = {
  create: async ({ locals, request }) => {
    const [formData, catalogue, connectors] = await Promise.all([
      request.formData(),
      fetchCatalogue(locals.backendFetch),
      fetchConnectors(locals.backendFetch)
    ]);

    const result = parseDataSourceForm(
      formData,
      catalogue,
      (id) => connectors.find((c) => c.id === id)?.vendor,
      { partial: false }
    );

    if (!result.ok) return result.failure;

    let response: Response;
    try {
      response = await postDataSourceCreate(locals.backendFetch, result.payload);
    } catch {
      return {
        success: false,
        message: 'Unable to reach the data sources API.',
        values: {
          name: result.payload.name,
          data_connector_id: result.payload.data_connector_id
        }
      };
    }

    const failure = await handleDataSourceResponse(response, {
      name: result.payload.name,
      data_connector_id: result.payload.data_connector_id
    });
    if (failure) return failure;

    redirect(303, '/datasources');
  }
};

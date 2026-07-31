import type { PageServerLoad } from './$types';
import { fetchCatalogue, fetchConnectors } from '$lib/server/dataconnectors';

export const load: PageServerLoad = async ({ locals }) => {
  const [catalogue, connectors] = await Promise.all([
    fetchCatalogue(locals.backendFetch),
    fetchConnectors(locals.backendFetch)
  ]);

  return { catalogue, connectors };
};

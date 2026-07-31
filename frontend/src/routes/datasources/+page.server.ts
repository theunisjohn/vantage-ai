import type { PageServerLoad } from './$types';
import {
  fetchCatalogue,
  fetchConnectors,
  fetchDataSources,
  fetchIngestions
} from '$lib/server/dataconnectors';

export const load: PageServerLoad = async ({ locals }) => {
  const [catalogue, connectors, sources, ingestions] = await Promise.all([
    fetchCatalogue(locals.backendFetch),
    fetchConnectors(locals.backendFetch),
    fetchDataSources(locals.backendFetch),
    fetchIngestions(locals.backendFetch).catch(() => [])
  ]);

  return { catalogue, connectors, sources, ingestions };
};

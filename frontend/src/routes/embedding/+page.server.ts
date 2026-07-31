import type { PageServerLoad } from './$types';
import { fetchLlmProviders } from '$lib/server/dataconnectors';
import { fetchLlmProviderCatalogue } from '$lib/server/llmproviders';

export const load: PageServerLoad = async ({ locals }) => {
  const [catalogue, providers] = await Promise.all([
    fetchLlmProviderCatalogue(locals.backendFetch),
    fetchLlmProviders(locals.backendFetch)
  ]);

  // The /llm/providers endpoint returns both completion and embedding rows;
  // this page only shows embedding providers.
  const embedding = providers.filter((p) => p.llm_type === 'embedding');

  return { catalogue, providers: embedding };
};

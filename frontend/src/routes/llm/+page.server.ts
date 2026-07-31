import type { PageServerLoad } from './$types';
import { fetchLlmProviders } from '$lib/server/dataconnectors';
import { fetchLlmProviderCatalogue } from '$lib/server/llmproviders';

export const load: PageServerLoad = async ({ locals }) => {
  const [catalogue, providers] = await Promise.all([
    fetchLlmProviderCatalogue(locals.backendFetch),
    fetchLlmProviders(locals.backendFetch)
  ]);

  // The /llm/providers endpoint returns both LLM and embedding rows;
  // this page only shows completion providers.
  const completion = providers.filter((p) => p.llm_type === 'completion');

  return { catalogue, providers: completion };
};

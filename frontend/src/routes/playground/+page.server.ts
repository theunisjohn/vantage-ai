import type { PageServerLoad } from './$types';
import { fetchWorkspaces } from '$lib/server/workspaces';
import { fetchLlmProviders } from '$lib/server/dataconnectors';

export const load: PageServerLoad = async ({ locals }) => {
  const [workspaces, llmProviders] = await Promise.all([
    fetchWorkspaces(locals.backendFetch),
    fetchLlmProviders(locals.backendFetch)
  ]);
  return { workspaces, llmProviders };
};

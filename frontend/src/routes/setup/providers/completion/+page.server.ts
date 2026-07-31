import type { Actions } from '@sveltejs/kit';
import type { PageServerLoad } from './$types';
import { fetchLlmProviderCatalogue } from '$lib/server/llmproviders';
import { handleProviderCreate } from '$lib/server/providerCreate';
import { seedDefaultWorkspaceCanvas } from '$lib/server/workspaces';

export const load: PageServerLoad = async ({ locals }) => {
  // Requires the freshly-created root admin to be signed in; unauthenticated
  // hits are bounced to /login/admin by the shared fetch helper.
  const catalogue = await fetchLlmProviderCatalogue(locals.backendFetch);
  return { catalogue };
};

export const actions: Actions = {
  create: async ({ locals, request }) =>
    handleProviderCreate({
      backendFetch: locals.backendFetch,
      request,
      llmType: 'completion',
      successRedirect: '/admin/dashboard',
      // Final wizard step: the new provider and the seeded default system
      // prompt land on the default workspace's canvas, so the admin arrives
      // at a workable agent instead of an empty builder.
      onCreated: (created) =>
        seedDefaultWorkspaceCanvas(locals.backendFetch, created.id ?? null)
    })
};

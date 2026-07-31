import type { PageServerLoad } from './$types';
import { fetchWorkspaces } from '$lib/server/workspaces';

export const load: PageServerLoad = async ({ locals }) => {
  const workspaces = await fetchWorkspaces(locals.backendFetch);
  return { workspaces };
};

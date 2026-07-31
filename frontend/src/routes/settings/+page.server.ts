import { isRedirect } from '@sveltejs/kit';
import type { PageServerLoad } from './$types';
import { fetchBackendJson } from '$lib/server/dataconnectors';

type WorkspaceRow = { id: string; name: string };

/** The notifications tab needs the agent (workspace) list for its threshold
 *  matrix. Best-effort: an unreachable backend degrades to an empty list and
 *  the tab explains itself; auth redirects must pass through untouched. */
export const load: PageServerLoad = async ({ locals }) => {
  let agents: WorkspaceRow[] = [];
  try {
    const rows = await fetchBackendJson<WorkspaceRow[]>(locals.backendFetch, '/workspaces');
    agents = rows.map((w) => ({ id: w.id, name: w.name }));
  } catch (err) {
    if (isRedirect(err)) throw err;
    agents = [];
  }
  return { agents };
};

import type { PageServerLoad } from './$types';
import { fetchWorkspaces } from '$lib/server/workspaces';

export const load: PageServerLoad = async ({ locals }) => {
  // Tolerate a missing backend — the page renders a banner rather than
  // crashing the route (mirrors the observability page).
  let workspaces: { id: string; name: string }[] = [];
  try {
    workspaces = await fetchWorkspaces(locals.backendFetch);
  } catch {
    workspaces = [];
  }
  return { workspaces };
};

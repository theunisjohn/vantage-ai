import type { PageServerLoad } from './$types';
import { fetchAdminOverview, type AdminOverview } from '$lib/server/admin';

export const load: PageServerLoad = async ({ locals }) => {
  // The dashboard tolerates a missing backend — the page renders a banner
  // when overview is null instead of crashing the whole route. We swallow
  // both transport errors and non-2xx bodies into a single null sentinel.
  let overview: AdminOverview | null = null;
  try {
    overview = await fetchAdminOverview(locals.backendFetch);
  } catch {
    overview = null;
  }
  return { overview };
};

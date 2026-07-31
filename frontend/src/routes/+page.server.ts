import { redirect } from '@sveltejs/kit';
import type { PageServerLoad } from './$types';
import { getBootstrapChecks, resolveBootstrapRoute } from '$lib/server/bootstrap';

export const load: PageServerLoad = async ({ locals }) => {
  const checks = await getBootstrapChecks(locals.backendFetch);

  redirect(307, resolveBootstrapRoute(checks));
};

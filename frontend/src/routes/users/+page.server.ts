import type { PageServerLoad } from './$types';
import { fetchUsers } from '$lib/server/users';

export const load: PageServerLoad = async ({ locals }) => {
  const users = await fetchUsers(locals.backendFetch);
  return { users };
};

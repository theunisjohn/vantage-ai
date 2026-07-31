import { fail, redirect, type Actions } from '@sveltejs/kit';
import type { PageServerLoad } from './$types';
import { fetchGroups } from '$lib/server/groups';

export const load: PageServerLoad = async ({ locals }) => {
  const groups = await fetchGroups(locals.backendFetch);
  return { groups };
};

export const actions: Actions = {
  delete: async ({ locals, request }) => {
    const formData = await request.formData();
    const groupId = String(formData.get('group_id') ?? '');

    if (!groupId) {
      return fail(400, { message: 'Missing group id.' });
    }

    let response: Response;
    try {
      response = await locals.backendFetch(`/auth/groups/${groupId}`, {
        method: 'DELETE'
      });
    } catch {
      return fail(502, { message: 'Unable to reach the groups API.' });
    }

    if (response.status === 401 || response.status === 403) {
      redirect(307, '/login/admin');
    }

    if (!response.ok && response.status !== 204) {
      let detail = `Backend error (status ${response.status})`;
      try {
        const body = (await response.json()) as { detail?: string };
        if (body.detail) detail = body.detail;
      } catch {
        // ignore
      }
      return fail(response.status, { message: detail });
    }

    return { deleted: true };
  }
};

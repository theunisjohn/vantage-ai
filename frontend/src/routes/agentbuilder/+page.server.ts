import { fail, type Actions } from '@sveltejs/kit';
import type { PageServerLoad } from './$types';
import { fetchWorkspaces } from '$lib/server/workspaces';

export const load: PageServerLoad = async ({ locals }) => {
  const workspaces = await fetchWorkspaces(locals.backendFetch);
  return { workspaces };
};

export const actions: Actions = {
  delete: async ({ locals, request }) => {
    const formData = await request.formData();
    const workspaceId = String(formData.get('workspace_id') ?? '').trim();
    const workspaceName = String(formData.get('workspace_name') ?? '').trim() || 'this workspace';

    if (!workspaceId) {
      return fail(400, {
        status: 'error',
        message: `Missing workspace id for ${workspaceName}.`
      });
    }

    let response: Response;
    try {
      response = await locals.backendFetch(`/workspaces/${workspaceId}`, {
        method: 'DELETE'
      });
    } catch {
      return fail(502, {
        status: 'error',
        message: `Unable to reach the workspaces API while deleting ${workspaceName}.`
      });
    }

    if (!response.ok && response.status !== 204) {
      let detail = `Delete failed (status ${response.status})`;
      try {
        const body = (await response.json()) as { detail?: string };
        if (typeof body.detail === 'string') detail = body.detail;
      } catch {
        // ignore
      }
      return fail(response.status, {
        status: 'error',
        message: `${workspaceName}: ${detail}`
      });
    }

    return {
      status: 'success' as const,
      message: `Deleted workspace ${workspaceName}.`
    };
  }
};

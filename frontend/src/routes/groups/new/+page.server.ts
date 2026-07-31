import { fail, redirect, type Actions } from '@sveltejs/kit';
import type { PageServerLoad } from './$types';
import { fetchDocumentCollections, fetchGroups, fetchRoles } from '$lib/server/groups';
import { fetchWorkspaces } from '$lib/server/workspaces';

export const load: PageServerLoad = async ({ locals }) => {
  const [groups, workspaces, roles, documentCollections] = await Promise.all([
    fetchGroups(locals.backendFetch),
    fetchWorkspaces(locals.backendFetch),
    fetchRoles(locals.backendFetch),
    fetchDocumentCollections(locals.backendFetch)
  ]);
  return { groups, workspaces, roles, documentCollections };
};

function valuesFrom(formData: FormData) {
  return {
    name: String(formData.get('name') ?? '').trim(),
    description: String(formData.get('description') ?? '').trim(),
    classification_level: String(formData.get('classification_level') ?? 'UNCLASSIFIED'),
    parent_group_id: String(formData.get('parent_group_id') ?? '').trim(),
    is_fixed: formData.get('is_fixed') === 'true',
    workspaces: formData.getAll('workspaces').map((value) => String(value)),
    roles: formData.getAll('roles').map((value) => String(value)),
    document_collections: formData
      .getAll('document_collections')
      .map((value) => String(value))
  };
}

async function readError(response: Response, fallback: string): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: string };
    return body.detail ?? fallback;
  } catch {
    return fallback;
  }
}

export const actions: Actions = {
  create: async ({ locals, request }) => {
    const formData = await request.formData();
    const values = valuesFrom(formData);

    if (!values.name || !values.description) {
      return fail(400, {
        message: 'Name and description are required.',
        values
      });
    }

    let response: Response;
    try {
      response = await locals.backendFetch('/auth/groups', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          name: values.name,
          description: values.description,
          classification_level: values.classification_level,
          parent_group_id: values.parent_group_id || null,
          is_fixed: values.is_fixed,
          workspaces: values.workspaces,
          roles: values.roles,
          document_collections: values.document_collections
        })
      });
    } catch {
      return fail(502, {
        message: 'Unable to reach the groups API.',
        values
      });
    }

    if (response.status === 401 || response.status === 403) {
      redirect(307, '/login/admin');
    }

    if (!response.ok) {
      return fail(response.status, {
        message: await readError(response, `Backend error (status ${response.status})`),
        values
      });
    }

    redirect(303, '/groups');
  }
};

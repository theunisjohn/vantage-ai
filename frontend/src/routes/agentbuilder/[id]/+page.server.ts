import { error, fail, redirect, type Actions } from '@sveltejs/kit';
import type { PageServerLoad } from './$types';
import { fetchLlmProviders, fetchDataSources } from '$lib/server/dataconnectors';
import { fetchSkills } from '$lib/server/skills';
import { fetchPrompts, fetchWorkspace } from '$lib/server/workspaces';

export const load: PageServerLoad = async ({ locals, params }) => {
  const [workspace, providers, skills, dataSources, prompts] = await Promise.all([
    fetchWorkspace(locals.backendFetch, params.id).catch(() => null),
    fetchLlmProviders(locals.backendFetch),
    fetchSkills(locals.backendFetch),
    fetchDataSources(locals.backendFetch),
    fetchPrompts(locals.backendFetch)
  ]);

  if (!workspace) throw error(404, 'Workspace not found');

  // Only completion-capable providers belong on the "AI provider" slot.
  const completionProviders = providers.filter((p) => p.llm_type === 'completion');

  return {
    workspace,
    completionProviders,
    allProviders: providers,
    skills,
    dataSources,
    prompts
  };
};

export const actions: Actions = {
  save: async ({ locals, params, request }) => {
    const formData = await request.formData();
    const payloadRaw = String(formData.get('payload') ?? '');
    if (!payloadRaw) {
      return fail(400, { message: 'Missing payload.' });
    }

    let parsed: {
      name: string;
      slug: string;
      description: string | null;
      config: Record<string, unknown>;
      llm_providers: { llm_provider_id: string; is_default: boolean }[];
      skills: { skill_id: string }[];
      data_sources: { data_source_id: string }[];
      prompt_stores: { prompt_store_id: string; prompt_type: string }[];
    };

    try {
      parsed = JSON.parse(payloadRaw);
    } catch {
      return fail(400, { message: 'Invalid payload JSON.' });
    }

    let response: Response;
    try {
      response = await locals.backendFetch(`/workspaces/${params.id}`, {
        method: 'PATCH',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(parsed)
      });
    } catch {
      return fail(502, { message: 'Unable to reach the workspaces API.' });
    }

    if (response.status === 401 || response.status === 403) {
      redirect(307, '/login/admin');
    }

    if (!response.ok) {
      let detail = `Backend error (status ${response.status})`;
      try {
        const body = (await response.json()) as { detail?: string };
        if (body.detail) detail = body.detail;
      } catch {
        // ignore
      }
      return fail(response.status, { message: detail });
    }

    return { ok: true };
  },

  publish: async ({ locals, params, request }) => {
    const formData = await request.formData();
    // The form submits the *desired* state: 'true' to publish, 'false' to unpublish.
    const published = String(formData.get('published') ?? '') === 'true';

    let response: Response;
    try {
      response = await locals.backendFetch(`/workspaces/${params.id}/publish`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ published })
      });
    } catch {
      return fail(502, { message: 'Unable to reach the workspaces API.' });
    }

    if (response.status === 401 || response.status === 403) {
      redirect(307, '/login/admin');
    }
    if (!response.ok) {
      let detail = `Backend error (status ${response.status})`;
      try {
        const body = (await response.json()) as { detail?: string };
        if (body.detail) detail = body.detail;
      } catch {
        // ignore
      }
      return fail(response.status, { message: detail });
    }

    const body = (await response.json()) as { published_at: string | null };
    return { ok: true, published_at: body.published_at };
  }
};

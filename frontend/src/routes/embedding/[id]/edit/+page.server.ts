import { error, fail, redirect, type Actions } from '@sveltejs/kit';
import type { PageServerLoad } from './$types';
import {
  fetchLlmProvider,
  fetchLlmProviderCatalogue
} from '$lib/server/llmproviders';
import type {
  LlmProviderCatalogueEntry,
  LlmProviderConfigField
} from '$lib/types/llmprovider';

export const load: PageServerLoad = async ({ locals, params }) => {
  const [catalogue, provider] = await Promise.all([
    fetchLlmProviderCatalogue(locals.backendFetch),
    fetchLlmProvider(locals.backendFetch, params.id).catch(() => null)
  ]);

  if (!provider) {
    throw error(404, 'Provider not found');
  }

  if (provider.llm_type !== 'embedding') {
    throw error(404, 'Embedding provider not found');
  }

  return { catalogue, provider };
};

function coerceField(
  field: LlmProviderConfigField,
  raw: FormDataEntryValue | null
): string | undefined {
  if (raw === null) return undefined;
  const value = typeof raw === 'string' ? raw.trim() : '';
  if (value === '') return undefined;
  return value;
}

export const actions: Actions = {
  update: async ({ locals, params, request }) => {
    const formData = await request.formData();

    const providerKey = String(formData.get('provider') ?? '');
    const name = String(formData.get('name') ?? '').trim();
    const isActivated = formData.get('is_activated') === 'true';
    const isDefault = formData.get('is_default') === 'true';

    if (!providerKey || !name) {
      return fail(400, {
        message: 'Provider and display name are required.',
        values: { name }
      });
    }

    let catalogue: LlmProviderCatalogueEntry[];
    try {
      catalogue = await fetchLlmProviderCatalogue(locals.backendFetch);
    } catch (err) {
      return fail(502, {
        message: err instanceof Error ? err.message : 'Catalogue unavailable',
        values: { name }
      });
    }

    const spec = catalogue.find((entry) => entry.key === providerKey);
    if (!spec) {
      return fail(400, {
        message: `Unknown provider "${providerKey}".`,
        values: { name }
      });
    }

    const allFields = [
      ...spec.required_config_fields,
      ...spec.optional_config_fields
    ];

    // PATCH only with keys the user filled in. Password fields left blank are
    // intentionally preserved server-side via the secrets vault.
    const config: Record<string, unknown> = {};
    for (const field of allFields) {
      const value = coerceField(field, formData.get(`config.${field.key}`));
      if (value !== undefined) {
        config[field.key] = value;
      }
    }

    let response: Response;
    try {
      response = await locals.backendFetch(`/llm/providers/${params.id}`, {
        method: 'PATCH',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          name,
          is_activated: isActivated,
          is_default: isDefault,
          config
        })
      });
    } catch {
      return fail(502, {
        message: 'Unable to reach the providers API.',
        values: { name }
      });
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
      return fail(response.status, {
        message: detail,
        values: { name }
      });
    }

    // Non-blocking dimension warning (e.g. an embedding model whose dimension
    // couldn't be verified): stay and surface it instead of redirecting and
    // discarding it.
    let warning: string | null = null;
    try {
      const body = (await response.json()) as { dimension_warning?: string | null };
      warning = body.dimension_warning ?? null;
    } catch {
      // ignore
    }

    if (warning) {
      return { success: true, warning, values: { name } };
    }

    redirect(303, '/embedding');
  },

  delete: async ({ locals, params }) => {
    let response: Response;
    try {
      response = await locals.backendFetch(`/llm/providers/${params.id}`, {
        method: 'DELETE'
      });
    } catch {
      return fail(502, { message: 'Unable to reach the providers API.' });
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

    redirect(303, '/embedding');
  }
};

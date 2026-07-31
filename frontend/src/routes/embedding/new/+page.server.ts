import { fail, redirect, type Actions } from '@sveltejs/kit';
import type { PageServerLoad } from './$types';
import { fetchLlmProviderCatalogue } from '$lib/server/llmproviders';
import type {
  LlmProviderCatalogueEntry,
  LlmProviderConfigField
} from '$lib/types/llmprovider';

export const load: PageServerLoad = async ({ locals }) => {
  const catalogue = await fetchLlmProviderCatalogue(locals.backendFetch);
  return { catalogue };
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
  create: async ({ locals, request }) => {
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

    if (!spec.supported_model_types.includes('embedding')) {
      return fail(400, {
        message: `${spec.label} does not support embedding models.`,
        values: { name }
      });
    }

    const config: Record<string, unknown> = {};
    const allFields = [
      ...spec.required_config_fields,
      ...spec.optional_config_fields
    ];
    for (const field of allFields) {
      const value = coerceField(field, formData.get(`config.${field.key}`));
      if (value !== undefined) {
        config[field.key] = value;
      }
    }

    const missing = spec.required_config_fields
      .map((field) => field.key)
      .filter((key) => !(key in config));
    if (missing.length > 0) {
      return fail(400, {
        message: `Missing required field(s): ${missing.join(', ')}`,
        values: { name }
      });
    }

    let response: Response;
    try {
      response = await locals.backendFetch('/llm/providers', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          name,
          provider: providerKey,
          llm_type: 'embedding',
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

    // The provider saved. The backend may return a non-blocking
    // `dimension_warning` (e.g. an embedding model whose dimension couldn't be
    // verified). When present, stay on the page and surface it instead of
    // navigating away and discarding it; otherwise go to the list.
    let warning: string | null = null;
    try {
      const body = (await response.json()) as { dimension_warning?: string | null };
      warning = body.dimension_warning ?? null;
    } catch {
      // ignore — no body / not JSON
    }

    if (warning) {
      return { success: true, warning, values: { name } };
    }

    redirect(303, '/embedding');
  }
};

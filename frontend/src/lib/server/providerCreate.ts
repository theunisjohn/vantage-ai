import { fail, redirect } from '@sveltejs/kit';
import { fetchLlmProviderCatalogue } from '$lib/server/llmproviders';
import type {
  LlmProviderCatalogueEntry,
  LlmProviderConfigField
} from '$lib/types/llmprovider';

type BackendFetch = (path: string, init?: RequestInit) => Promise<Response>;

function coerceField(
  field: LlmProviderConfigField,
  raw: FormDataEntryValue | null
): string | undefined {
  if (raw === null) return undefined;
  const value = typeof raw === 'string' ? raw.trim() : '';
  if (value === '') return undefined;
  return value;
}

/** Shared create-provider form action (same contract as the llm/new and
 *  embedding/new actions): validates against the catalogue, POSTs
 *  /llm/providers, surfaces a non-blocking dimension warning in-place, and
 *  redirects to `successRedirect` on a clean save. Used by the setup-journey
 *  pages so they stay byte-for-byte consistent with the regular Add screens.
 *
 *  `onCreated` runs after a successful save and before the redirect — the
 *  setup journey uses it to seed the default workspace canvas with the
 *  provider it just created. It must not throw: a failure there is logged and
 *  swallowed so a saved provider never surfaces as a failed form. */
export async function handleProviderCreate(opts: {
  backendFetch: BackendFetch;
  request: Request;
  llmType: 'completion' | 'embedding';
  successRedirect: string;
  onCreated?: (created: { id?: string }) => Promise<void>;
}) {
  const { backendFetch, request, llmType, successRedirect, onCreated } = opts;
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
    catalogue = await fetchLlmProviderCatalogue(backendFetch);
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

  if (!spec.supported_model_types.includes(llmType)) {
    return fail(400, {
      message: `${spec.label} does not support ${llmType} models.`,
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
    response = await backendFetch('/llm/providers', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({
        name,
        provider: providerKey,
        llm_type: llmType,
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
  // `dimension_warning` (embedding models only). When present, stay on the
  // page and surface it instead of navigating away and discarding it.
  let warning: string | null = null;
  let created: { id?: string } = {};
  try {
    created = (await response.json()) as { id?: string; dimension_warning?: string | null };
    warning = (created as { dimension_warning?: string | null }).dimension_warning ?? null;
  } catch {
    // ignore — no body / not JSON
  }

  if (onCreated) {
    try {
      await onCreated(created);
    } catch (err) {
      // The provider is saved either way — don't fail the form over a
      // follow-up step the admin can redo from the builder.
      console.warn('provider post-create hook failed', err);
    }
  }

  if (warning) {
    return { success: true, warning, values: { name } };
  }

  redirect(303, successRedirect);
}

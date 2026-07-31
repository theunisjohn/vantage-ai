import { fail, redirect, type Actions } from '@sveltejs/kit';
import type { PageServerLoad } from './$types';
import { fetchCatalogue } from '$lib/server/dataconnectors';
import type {
  DataConnectorCatalogueEntry,
  DataConnectorConfigField
} from '$lib/types/dataconnector';

export const load: PageServerLoad = async ({ locals }) => {
  const catalogue = await fetchCatalogue(locals.backendFetch);
  return { catalogue };
};

function coerceField(
  field: DataConnectorConfigField,
  raw: FormDataEntryValue | null
): unknown | undefined {
  if (raw === null) return undefined;

  const value = typeof raw === 'string' ? raw.trim() : raw;
  if (value === '') return undefined;

  switch (field.field_type) {
    case 'boolean':
      return value === 'true' || value === 'on' || value === '1';
    case 'list':
      return typeof value === 'string'
        ? value
            .split(',')
            .map((s) => s.trim())
            .filter(Boolean)
        : [];
    case 'json':
      if (typeof value !== 'string') return value;
      try {
        return JSON.parse(value);
      } catch {
        throw new Error(`Field "${field.key}" must be valid JSON.`);
      }
    default:
      return value;
  }
}

export const actions: Actions = {
  create: async ({ locals, request }) => {
    const formData = await request.formData();

    const vendor = String(formData.get('vendor') ?? '');
    const name = String(formData.get('name') ?? '').trim();
    const identifier = String(formData.get('identifier') ?? '').trim();

    if (!vendor || !name || !identifier) {
      return fail(400, {
        message: 'Vendor, name and identifier are required.',
        values: { vendor, name, identifier }
      });
    }

    let catalogue: DataConnectorCatalogueEntry[];
    try {
      catalogue = await fetchCatalogue(locals.backendFetch);
    } catch (err) {
      return fail(502, {
        message: err instanceof Error ? err.message : 'Catalogue unavailable',
        values: { vendor, name, identifier }
      });
    }

    const spec = catalogue.find((entry) => entry.key === vendor);
    if (!spec) {
      return fail(400, {
        message: `Unknown connector vendor "${vendor}".`,
        values: { vendor, name, identifier }
      });
    }

    const config: Record<string, unknown> = {};
    const allFields = [
      ...spec.required_credentials_fields,
      ...spec.optional_credentials_fields
    ];

    try {
      for (const field of allFields) {
        const value = coerceField(field, formData.get(`config.${field.key}`));
        if (value !== undefined) {
          config[field.key] = value;
        }
      }
    } catch (err) {
      return fail(400, {
        message: err instanceof Error ? err.message : 'Invalid field value',
        values: { vendor, name, identifier }
      });
    }

    const missing = spec.required_credentials_fields
      .map((field) => field.key)
      .filter((key) => !(key in config));
    if (missing.length > 0) {
      return fail(400, {
        message: `Missing required field(s): ${missing.join(', ')}`,
        values: { vendor, name, identifier }
      });
    }

    let response: Response;
    try {
      response = await locals.backendFetch('/data/connectors', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ name, vendor, identifier, config })
      });
    } catch {
      return fail(502, {
        message: 'Unable to reach the connectors API.',
        values: { vendor, name, identifier }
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
        values: { vendor, name, identifier }
      });
    }

    redirect(303, '/dataconnectors');
  }
};

import { error, fail, redirect, type Actions } from '@sveltejs/kit';
import type { PageServerLoad } from './$types';
import { fetchBackendJson, fetchCatalogue } from '$lib/server/dataconnectors';
import type {
  DataConnector,
  DataConnectorCatalogueEntry,
  DataConnectorConfigField
} from '$lib/types/dataconnector';

export const load: PageServerLoad = async ({ locals, params }) => {
  const [catalogue, connector] = await Promise.all([
    fetchCatalogue(locals.backendFetch),
    fetchBackendJson<DataConnector>(
      locals.backendFetch,
      `/data/connectors/${params.id}`
    ).catch(() => null)
  ]);

  if (!connector) {
    throw error(404, 'Connector not found');
  }

  return { catalogue, connector };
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
  update: async ({ locals, params, request }) => {
    const formData = await request.formData();

    const vendor = String(formData.get('vendor') ?? '');
    const name = String(formData.get('name') ?? '').trim();

    if (!vendor || !name) {
      return fail(400, {
        message: 'Vendor and display name are required.',
        values: { name }
      });
    }

    let catalogue: DataConnectorCatalogueEntry[];
    try {
      catalogue = await fetchCatalogue(locals.backendFetch);
    } catch (err) {
      return fail(502, {
        message: err instanceof Error ? err.message : 'Catalogue unavailable',
        values: { name }
      });
    }

    const spec = catalogue.find((entry) => entry.key === vendor);
    if (!spec) {
      return fail(400, {
        message: `Unknown connector vendor "${vendor}".`,
        values: { name }
      });
    }

    const allFields = [
      ...spec.required_credentials_fields,
      ...spec.optional_credentials_fields
    ];

    // For PATCH we only send keys the user actually filled in. Secret fields
    // (password) left blank are intentionally preserved server-side.
    const config: Record<string, unknown> = {};
    try {
      for (const field of allFields) {
        const value = coerceField(field, formData.get(`config.${field.key}`));
        if (value !== undefined) {
          config[field.key] = value;
        } else if (field.field_type === 'boolean') {
          // Unchecked checkboxes don't appear in FormData — record as false
          // so the user can turn a previously-true flag off.
          config[field.key] = false;
        }
      }
    } catch (err) {
      return fail(400, {
        message: err instanceof Error ? err.message : 'Invalid field value',
        values: { name }
      });
    }

    let response: Response;
    try {
      response = await locals.backendFetch(`/data/connectors/${params.id}`, {
        method: 'PATCH',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ name, config })
      });
    } catch {
      return fail(502, {
        message: 'Unable to reach the connectors API.',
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

    redirect(303, '/dataconnectors');
  },

  delete: async ({ locals, params }) => {
    let response: Response;
    try {
      response = await locals.backendFetch(`/data/connectors/${params.id}`, {
        method: 'DELETE'
      });
    } catch {
      return fail(502, { message: 'Unable to reach the connectors API.' });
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

    redirect(303, '/dataconnectors');
  }
};

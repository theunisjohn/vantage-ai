import { fail, redirect, type ActionFailure } from '@sveltejs/kit';
import type {
  DataConnectorCatalogueEntry,
  DataConnectorConfigField
} from '$lib/types/dataconnector';

type BackendFetch = (path: string, init?: RequestInit) => Promise<Response>;

export type DataSourceFormValues = Record<string, string>;

export type DataSourcePayload = {
  name: string;
  data_connector_id: string;
  config: Record<string, unknown>;
};

export function coerceDataSourceField(
  field: DataConnectorConfigField,
  raw: FormDataEntryValue | null
): unknown | null | undefined {
  if (raw === null) return undefined;

  const value = typeof raw === 'string' ? raw.trim() : raw;
  // Present but emptied: null signals "clear this key" on partial updates.
  if (value === '') return null;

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

export function vendorSupportsConfigKey(
  catalogue: DataConnectorCatalogueEntry[],
  vendor: string | undefined,
  key: string
): boolean {
  const spec = catalogue.find((entry) => entry.key === vendor)?.data_source;
  if (!spec) return false;
  return [
    ...(spec.location_config?.fields ?? []),
    ...spec.required_config_fields,
    ...spec.optional_config_fields
  ].some((field) => field.key === key);
}

export type ParseResult =
  | { ok: true; payload: DataSourcePayload }
  | { ok: false; failure: ActionFailure<{ message: string; values: DataSourceFormValues }> };

export function parseDataSourceForm(
  formData: FormData,
  catalogue: DataConnectorCatalogueEntry[],
  vendorOf: (connectorId: string) => string | undefined,
  options: { partial: boolean }
): ParseResult {
  const name = String(formData.get('name') ?? '').trim();
  const data_connector_id = String(formData.get('data_connector_id') ?? '').trim();

  const values: DataSourceFormValues = { name, data_connector_id };

  if (!name || !data_connector_id) {
    return {
      ok: false,
      failure: fail(400, {
        message: 'Display name and connector are required.',
        values
      })
    };
  }

  const vendor = vendorOf(data_connector_id);
  if (!vendor) {
    return {
      ok: false,
      failure: fail(400, {
        message: 'Selected data connector could not be resolved.',
        values
      })
    };
  }

  const spec = catalogue.find((entry) => entry.key === vendor)?.data_source;
  if (!spec) {
    return {
      ok: false,
      failure: fail(400, {
        message: `Catalogue has no data-source spec for vendor "${vendor}".`,
        values
      })
    };
  }

  const locationFields = spec.location_config?.fields ?? [];
  const allFields: DataConnectorConfigField[] = [
    ...locationFields,
    ...spec.required_config_fields,
    ...spec.optional_config_fields
  ];

  const config: Record<string, unknown> = {};
  try {
    for (const field of allFields) {
      const value = coerceDataSourceField(field, formData.get(`config.${field.key}`));
      if (value === null) {
        // Field was submitted empty. On edits, pass null through so the
        // backend removes the key; on create, just omit it.
        if (options.partial) config[field.key] = null;
      } else if (value !== undefined) {
        config[field.key] = value;
      } else if (field.field_type === 'boolean') {
        // Unchecked checkboxes don't appear in FormData.
        config[field.key] = false;
      }
    }
  } catch (err) {
    return {
      ok: false,
      failure: fail(400, {
        message: err instanceof Error ? err.message : 'Invalid field value',
        values
      })
    };
  }

  if (!options.partial) {
    const requiredLocationKeys = locationFields
      .filter((f) => f.required === true)
      .map((f) => f.key);
    const requiredBehaviorKeys = spec.required_config_fields.map((f) => f.key);
    const missing = [...requiredLocationKeys, ...requiredBehaviorKeys].filter(
      (key) => !(key in config)
    );
    if (missing.length > 0) {
      return {
        ok: false,
        failure: fail(400, {
          message: `Missing required field(s): ${missing.join(', ')}`,
          values
        })
      };
    }
  }

  return {
    ok: true,
    payload: { name, data_connector_id, config }
  };
}

export async function postDataSourceCreate(
  backendFetch: BackendFetch,
  payload: DataSourcePayload
): Promise<Response> {
  return backendFetch('/data/sources', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(payload)
  });
}

export async function patchDataSource(
  backendFetch: BackendFetch,
  id: string,
  payload: DataSourcePayload
): Promise<Response> {
  return backendFetch(`/data/sources/${id}`, {
    method: 'PATCH',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(payload)
  });
}

export async function handleDataSourceResponse(
  response: Response,
  values: DataSourceFormValues
): Promise<ActionFailure<{ message: string; values: DataSourceFormValues }> | null> {
  if (response.status === 401 || response.status === 403) {
    redirect(307, '/login/admin');
  }
  if (response.ok || response.status === 204) return null;

  let detail = `Backend error (status ${response.status})`;
  try {
    const body = (await response.json()) as { detail?: string };
    if (body.detail) detail = body.detail;
  } catch {
    // ignore
  }
  return fail(response.status, { message: detail, values });
}

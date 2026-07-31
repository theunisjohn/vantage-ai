import { fail, redirect, type Actions } from '@sveltejs/kit';
import type { PageServerLoad } from './$types';
import { fetchSkillRegistry, fetchSkills } from '$lib/server/skills';
import type { SkillRegistryEntry, SkillRegistryField } from '$lib/types/skill';

export const load: PageServerLoad = async ({ locals }) => {
  const [registry, skills] = await Promise.all([
    fetchSkillRegistry(locals.backendFetch),
    fetchSkills(locals.backendFetch)
  ]);

  return { registry, skills };
};

function coerceField(
  field: SkillRegistryField,
  raw: FormDataEntryValue | null
): unknown | undefined {
  if (raw === null) return undefined;
  const value = typeof raw === 'string' ? raw.trim() : raw;
  if (value === '') return undefined;

  switch (field.field_type) {
    case 'boolean':
      return value === 'true' || value === 'on' || value === '1';
    case 'numeric': {
      if (typeof value !== 'string') return value;
      const num = Number(value);
      if (Number.isNaN(num)) {
        throw new Error(`Field "${field.key}" must be a number.`);
      }
      return num;
    }
    default:
      return value;
  }
}

function buildConfig(
  spec: SkillRegistryEntry,
  formData: FormData
): { config: Record<string, unknown>; missing: string[] } {
  const config: Record<string, unknown> = {};
  const allFields = [
    ...spec.required_config_keys,
    ...spec.optional_config_keys
  ];
  for (const field of allFields) {
    const value = coerceField(field, formData.get(`config.${field.key}`));
    if (value !== undefined) {
      config[field.key] = value;
    }
  }
  // Pass through internal/backend-managed keys (underscore prefix) that
  // the registry doesn't declare. Used by the MCP skill to ship a freshly
  // discovered tool cache (config._discovered_tools) through to the
  // backend's underscore-passthrough in validate_skill_config.
  for (const [key, raw] of formData.entries()) {
    if (!key.startsWith('config._')) continue;
    if (typeof raw !== 'string') continue;
    const trimmed = raw.trim();
    if (!trimmed) continue;
    try {
      config[key.slice('config.'.length)] = JSON.parse(trimmed);
    } catch {
      // If it's not JSON, store as a string — the backend will reject if
      // the value shape is wrong, which surfaces as a normal 400.
      config[key.slice('config.'.length)] = trimmed;
    }
  }
  // Skip required fields whose ``visible_when`` clause isn't satisfied by
  // the submitted config — the form never rendered them, so demanding
  // them in the payload would block valid saves of the *other* variant.
  const missing = spec.required_config_keys
    .filter((field) => isFieldActive(field, config))
    .map((field) => field.key)
    .filter((key) => !(key in config));
  return { config, missing };
}

function isFieldActive(
  field: SkillRegistryField,
  config: Record<string, unknown>
): boolean {
  const clause = field.visible_when;
  if (!clause) return true;
  for (const [siblingKey, allowed] of Object.entries(clause)) {
    const live = config[siblingKey];
    if (typeof live !== 'string' || !allowed.includes(live)) return false;
  }
  return true;
}

async function readError(response: Response, fallback: string): Promise<string> {
  let detail = fallback;
  try {
    const body = (await response.json()) as { detail?: string };
    if (body.detail) detail = body.detail;
  } catch {
    // ignore
  }
  return detail;
}

export const actions: Actions = {
  create: async ({ locals, request }) => {
    const formData = await request.formData();
    const identifier = String(formData.get('identifier') ?? '').trim();
    const name = String(formData.get('name') ?? '').trim();
    const description = String(formData.get('description') ?? '').trim();

    if (!identifier || !name) {
      return fail(400, {
        action: 'create',
        message: 'Skill type and name are required.',
        values: { identifier, name, description }
      });
    }

    let registry: SkillRegistryEntry[];
    try {
      registry = await fetchSkillRegistry(locals.backendFetch);
    } catch (err) {
      return fail(502, {
        action: 'create',
        message: err instanceof Error ? err.message : 'Skill registry unavailable',
        values: { identifier, name, description }
      });
    }

    const spec = registry.find((entry) => entry.key === identifier);
    if (!spec) {
      return fail(400, {
        action: 'create',
        message: `Unknown skill type "${identifier}".`,
        values: { identifier, name, description }
      });
    }

    let built: { config: Record<string, unknown>; missing: string[] };
    try {
      built = buildConfig(spec, formData);
    } catch (err) {
      return fail(400, {
        action: 'create',
        message: err instanceof Error ? err.message : 'Invalid field value',
        values: { identifier, name, description }
      });
    }

    if (built.missing.length > 0) {
      return fail(400, {
        action: 'create',
        message: `Missing required field(s): ${built.missing.join(', ')}`,
        values: { identifier, name, description }
      });
    }

    let response: Response;
    try {
      response = await locals.backendFetch('/workspaces/skills', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          name,
          identifier,
          description: description || null,
          config: built.config,
          is_fixed: false
        })
      });
    } catch {
      return fail(502, {
        action: 'create',
        message: 'Unable to reach the skills API.',
        values: { identifier, name, description }
      });
    }

    if (response.status === 401 || response.status === 403) {
      redirect(307, '/login/admin');
    }

    if (!response.ok) {
      const detail = await readError(response, `Backend error (status ${response.status})`);
      return fail(response.status, {
        action: 'create',
        message: detail,
        values: { identifier, name, description }
      });
    }

    const created = (await response.json()) as { id: string };
    redirect(303, `/agentskills?selected=${created.id}`);
  },

  update: async ({ locals, request }) => {
    const formData = await request.formData();
    const skillId = String(formData.get('skill_id') ?? '').trim();
    const identifier = String(formData.get('identifier') ?? '').trim();
    const name = String(formData.get('name') ?? '').trim();
    const description = String(formData.get('description') ?? '').trim();

    if (!skillId || !identifier || !name) {
      return fail(400, {
        action: 'update',
        skillId,
        message: 'Skill id, type and name are required.',
        values: { identifier, name, description }
      });
    }

    let registry: SkillRegistryEntry[];
    try {
      registry = await fetchSkillRegistry(locals.backendFetch);
    } catch (err) {
      return fail(502, {
        action: 'update',
        skillId,
        message: err instanceof Error ? err.message : 'Skill registry unavailable',
        values: { identifier, name, description }
      });
    }

    const spec = registry.find((entry) => entry.key === identifier);
    if (!spec) {
      return fail(400, {
        action: 'update',
        skillId,
        message: `Unknown skill type "${identifier}".`,
        values: { identifier, name, description }
      });
    }

    let built: { config: Record<string, unknown>; missing: string[] };
    try {
      built = buildConfig(spec, formData);
    } catch (err) {
      return fail(400, {
        action: 'update',
        skillId,
        message: err instanceof Error ? err.message : 'Invalid field value',
        values: { identifier, name, description }
      });
    }

    if (built.missing.length > 0) {
      return fail(400, {
        action: 'update',
        skillId,
        message: `Missing required field(s): ${built.missing.join(', ')}`,
        values: { identifier, name, description }
      });
    }

    let response: Response;
    try {
      response = await locals.backendFetch(`/workspaces/skills/${skillId}`, {
        method: 'PATCH',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          name,
          identifier,
          description: description || null,
          config: built.config
        })
      });
    } catch {
      return fail(502, {
        action: 'update',
        skillId,
        message: 'Unable to reach the skills API.',
        values: { identifier, name, description }
      });
    }

    if (response.status === 401 || response.status === 403) {
      redirect(307, '/login/admin');
    }

    if (!response.ok) {
      const detail = await readError(response, `Backend error (status ${response.status})`);
      return fail(response.status, {
        action: 'update',
        skillId,
        message: detail,
        values: { identifier, name, description }
      });
    }

    redirect(303, `/agentskills?selected=${skillId}`);
  },

  delete: async ({ locals, request }) => {
    const formData = await request.formData();
    const skillId = String(formData.get('skill_id') ?? '').trim();

    if (!skillId) {
      return fail(400, { action: 'delete', message: 'Skill id is required.' });
    }

    let response: Response;
    try {
      response = await locals.backendFetch(`/workspaces/skills/${skillId}`, {
        method: 'DELETE'
      });
    } catch {
      return fail(502, {
        action: 'delete',
        skillId,
        message: 'Unable to reach the skills API.'
      });
    }

    if (response.status === 401 || response.status === 403) {
      redirect(307, '/login/admin');
    }

    if (!response.ok && response.status !== 204) {
      const detail = await readError(response, `Backend error (status ${response.status})`);
      return fail(response.status, {
        action: 'delete',
        skillId,
        message: detail
      });
    }

    redirect(303, '/agentskills');
  }
};

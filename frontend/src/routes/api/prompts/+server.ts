import { json, type RequestHandler } from '@sveltejs/kit';

export const GET: RequestHandler = async ({ locals, url }) => {
  const params = new URLSearchParams();
  const domain = url.searchParams.get('domain');
  const search = url.searchParams.get('search');
  const workspaceId = url.searchParams.get('workspace_id');
  if (domain) params.set('domain', domain);
  if (search) params.set('search', search);
  if (workspaceId) params.set('workspace_id', workspaceId);
  const qs = params.toString();
  const path = qs ? `/prompts?${qs}` : '/prompts';

  const response = await locals.backendFetch(path);
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse prompts response.' };
  }
  return json(payload, { status: response.status });
};

export const POST: RequestHandler = async ({ locals, request }) => {
  const body = await request.text();
  const response = await locals.backendFetch('/prompts', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body
  });

  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse create response.' };
  }
  return json(payload, { status: response.status });
};

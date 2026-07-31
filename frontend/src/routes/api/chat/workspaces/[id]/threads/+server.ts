import { json, type RequestHandler } from '@sveltejs/kit';

export const GET: RequestHandler = async ({ locals, params }) => {
  const response = await locals.backendFetch(
    `/chat/workspaces/${params.id}/threads`
  );
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse threads response.' };
  }
  return json(payload, { status: response.status });
};

export const POST: RequestHandler = async ({ locals, params, request }) => {
  const body = await request.text();
  const response = await locals.backendFetch(
    `/chat/workspaces/${params.id}/threads`,
    {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body
    }
  );
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse create response.' };
  }
  return json(payload, { status: response.status });
};

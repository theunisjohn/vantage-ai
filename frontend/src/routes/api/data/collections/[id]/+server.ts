import { json, type RequestHandler } from '@sveltejs/kit';

export const PATCH: RequestHandler = async ({ locals, params, request }) => {
  const body = await request.text();
  const response = await locals.backendFetch(`/data/collections/${params.id}`, {
    method: 'PATCH',
    headers: { 'content-type': 'application/json' },
    body
  });
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse update response.' };
  }
  return json(payload, { status: response.status });
};

export const DELETE: RequestHandler = async ({ locals, params }) => {
  const response = await locals.backendFetch(`/data/collections/${params.id}`, {
    method: 'DELETE'
  });
  if (response.status === 204) {
    return new Response(null, { status: 204 });
  }
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse delete response.' };
  }
  return json(payload, { status: response.status });
};

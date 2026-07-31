import { json, type RequestHandler } from '@sveltejs/kit';

export const GET: RequestHandler = async ({ locals }) => {
  const response = await locals.backendFetch('/auth/me/prefs');
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse prefs response.' };
  }
  return json(payload, { status: response.status });
};

export const PATCH: RequestHandler = async ({ locals, request }) => {
  const body = await request.text();
  const response = await locals.backendFetch('/auth/me/prefs', {
    method: 'PATCH',
    headers: { 'content-type': 'application/json' },
    body
  });
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse prefs response.' };
  }
  return json(payload, { status: response.status });
};

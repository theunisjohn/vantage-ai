import { json, type RequestHandler } from '@sveltejs/kit';

export const PATCH: RequestHandler = async ({ locals, request }) => {
  const body = await request.text();
  const response = await locals.backendFetch('/auth/me/profile', {
    method: 'PATCH',
    headers: { 'content-type': 'application/json' },
    body
  });
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse profile response.' };
  }
  return json(payload, { status: response.status });
};

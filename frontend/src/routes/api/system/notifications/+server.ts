import { json, type RequestHandler } from '@sveltejs/kit';

export const GET: RequestHandler = async ({ locals }) => {
  const response = await locals.backendFetch('/system/settings/notifications');
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse notification settings response.' };
  }
  return json(payload, { status: response.status });
};

export const PUT: RequestHandler = async ({ locals, request }) => {
  const body = await request.text();
  const response = await locals.backendFetch('/system/settings/notifications', {
    method: 'PUT',
    headers: { 'content-type': 'application/json' },
    body
  });
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse notification settings response.' };
  }
  return json(payload, { status: response.status });
};

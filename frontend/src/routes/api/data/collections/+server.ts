import { json, type RequestHandler } from '@sveltejs/kit';

export const GET: RequestHandler = async ({ locals }) => {
  const response = await locals.backendFetch('/data/collections');
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = [];
  }
  return json(payload, { status: response.status });
};

export const POST: RequestHandler = async ({ locals, request }) => {
  const body = await request.text();
  const response = await locals.backendFetch('/data/collections', {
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

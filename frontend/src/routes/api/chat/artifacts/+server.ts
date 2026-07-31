import { json, type RequestHandler } from '@sveltejs/kit';

export const GET: RequestHandler = async ({ locals }) => {
  const response = await locals.backendFetch('/chat/artifacts');
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse artifacts response.' };
  }
  return json(payload, { status: response.status });
};

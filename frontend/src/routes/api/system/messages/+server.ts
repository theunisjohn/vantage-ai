import { json, type RequestHandler } from '@sveltejs/kit';

export const GET: RequestHandler = async ({ locals }) => {
  const response = await locals.backendFetch('/system/messages');
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse system messages response.' };
  }
  return json(payload, { status: response.status });
};

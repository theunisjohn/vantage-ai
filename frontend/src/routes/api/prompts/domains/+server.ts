import { json, type RequestHandler } from '@sveltejs/kit';

export const GET: RequestHandler = async ({ locals }) => {
  const response = await locals.backendFetch('/prompts/domains');
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse domains response.' };
  }
  return json(payload, { status: response.status });
};

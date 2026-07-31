import { json, type RequestHandler } from '@sveltejs/kit';

export const GET: RequestHandler = async ({ locals, url }) => {
  const qs = url.searchParams.toString();
  const response = await locals.backendFetch(`/system/logs${qs ? `?${qs}` : ''}`);
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse logs response.' };
  }
  return json(payload, { status: response.status });
};

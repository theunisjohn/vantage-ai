import { json, type RequestHandler } from '@sveltejs/kit';

export const PATCH: RequestHandler = async ({ locals, params, request }) => {
  const body = await request.text();
  const response = await locals.backendFetch(
    `/chat/messages/${params.id}/rating`,
    {
      method: 'PATCH',
      headers: { 'content-type': 'application/json' },
      body
    }
  );
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse rating response.' };
  }
  return json(payload, { status: response.status });
};

import { json, type RequestHandler } from '@sveltejs/kit';

export const POST: RequestHandler = async ({ locals, params, request }) => {
  const body = await request.text();
  const response = await locals.backendFetch(
    `/chat/threads/${params.id}/toybox/transform`,
    {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body
    }
  );
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse toybox response.' };
  }
  return json(payload, { status: response.status });
};

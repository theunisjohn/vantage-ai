import { json, type RequestHandler } from '@sveltejs/kit';

export const POST: RequestHandler = async ({ locals, params }) => {
  const response = await locals.backendFetch(`/system/messages/${params.id}/dismiss`, {
    method: 'POST'
  });
  if (response.status === 204) {
    return new Response(null, { status: 204 });
  }
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse dismiss response.' };
  }
  return json(payload, { status: response.status });
};

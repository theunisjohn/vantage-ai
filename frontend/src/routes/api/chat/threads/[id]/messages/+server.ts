import { json, type RequestHandler } from '@sveltejs/kit';

export const GET: RequestHandler = async ({ locals, params }) => {
  const response = await locals.backendFetch(
    `/chat/threads/${params.id}/messages`
  );
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse messages response.' };
  }
  return json(payload, { status: response.status });
};

export const DELETE: RequestHandler = async ({ locals, params }) => {
  const response = await locals.backendFetch(
    `/chat/threads/${params.id}/messages`,
    { method: 'DELETE' }
  );
  if (response.status === 204) {
    return new Response(null, { status: 204 });
  }
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse clear-history response.' };
  }
  return json(payload, { status: response.status });
};

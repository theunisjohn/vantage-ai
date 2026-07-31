import { json, type RequestHandler } from '@sveltejs/kit';

export const DELETE: RequestHandler = async ({ locals, params }) => {
  const response = await locals.backendFetch(`/chat/artifacts/${params.id}`, {
    method: 'DELETE'
  });
  if (response.status === 204) {
    return new Response(null, { status: 204 });
  }
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse delete-artifact response.' };
  }
  return json(payload, { status: response.status });
};

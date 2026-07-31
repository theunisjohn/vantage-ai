import { json, type RequestHandler } from '@sveltejs/kit';

export const POST: RequestHandler = async ({ locals, params }) => {
  const response = await locals.backendFetch(`/chat/threads/${params.id}/fork`, {
    method: 'POST'
  });
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse fork response.' };
  }
  return json(payload, { status: response.status });
};

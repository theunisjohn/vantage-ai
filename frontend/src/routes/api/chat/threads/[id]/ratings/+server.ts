import { json, type RequestHandler } from '@sveltejs/kit';

export const GET: RequestHandler = async ({ locals, params }) => {
  const response = await locals.backendFetch(
    `/chat/threads/${params.id}/ratings`
  );
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse ratings response.' };
  }
  return json(payload, { status: response.status });
};

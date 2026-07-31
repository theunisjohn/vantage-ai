import { json, type RequestHandler } from '@sveltejs/kit';

export const GET: RequestHandler = async ({ locals, params }) => {
  const response = await locals.backendFetch(
    `/chat/messages/${params.id}/stats`
  );
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse stats response.' };
  }
  return json(payload, { status: response.status });
};

import { json, type RequestHandler } from '@sveltejs/kit';

/** Consumer-side endpoint: only the calling user's threads in this
 *  workspace. Proxies to the backend's user-scoped variant. */
export const GET: RequestHandler = async ({ locals, params }) => {
  const response = await locals.backendFetch(
    `/chat/workspaces/${params.id}/threads/mine`
  );
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse threads response.' };
  }
  return json(payload, { status: response.status });
};

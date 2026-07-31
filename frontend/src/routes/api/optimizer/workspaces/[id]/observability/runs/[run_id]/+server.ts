import { json, type RequestHandler } from '@sveltejs/kit';

export const GET: RequestHandler = async ({ locals, params }) => {
  const response = await locals.backendFetch(
    `/optimizer/workspaces/${params.id}/observability/runs/${params.run_id}`
  );
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse run detail response.' };
  }
  return json(payload, { status: response.status });
};

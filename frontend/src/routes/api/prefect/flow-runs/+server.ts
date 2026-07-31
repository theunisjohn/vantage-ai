import { json, type RequestHandler } from '@sveltejs/kit';

// Lightweight read-only endpoint so the pipelines overview can refresh the
// latest Prefect flow-run state client-side (status, last/next run times)
// without a full page reload.
export const GET: RequestHandler = async ({ locals }) => {
  const response = await locals.backendFetch('/prefect/flow-runs');

  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { message: 'Unable to parse flow-runs response.' };
  }

  return json(payload, { status: response.status });
};

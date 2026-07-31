import { json, type RequestHandler } from '@sveltejs/kit';

/**
 * Proxy to POST /data/skills/{id}/train-sql on the backend. The SkillForm
 * calls this from the in-form "Train Now" button for sql skills. Forwards
 * the optional ?llm_provider_id= query param so the form can let an admin
 * pick which model writes the summary, and the JSON body carrying the live
 * form config so unsaved edits are honoured for the training run.
 */
export const POST: RequestHandler = async ({ locals, params, url, request }) => {
  const llmProviderId = url.searchParams.get('llm_provider_id')?.trim();
  const target = llmProviderId
    ? `/data/skills/${params.id}/train-sql?llm_provider_id=${encodeURIComponent(llmProviderId)}`
    : `/data/skills/${params.id}/train-sql`;
  const body = await request.text();
  const response = await locals.backendFetch(target, {
    method: 'POST',
    ...(body ? { headers: { 'content-type': 'application/json' }, body } : {})
  });

  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse train response.' };
  }
  return json(payload, { status: response.status });
};

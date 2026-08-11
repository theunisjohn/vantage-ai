import { json, type RequestHandler } from '@sveltejs/kit';

/** Additive workspace↔prompt link. Unlike PATCH /prompts/[id], this touches
 *  only the one workspace's link, so it can carry the role (system/preamble/
 *  classifier) without disturbing the prompt's links to other workspaces. */
export const POST: RequestHandler = async ({ locals, params, url }) => {
  const promptType = url.searchParams.get('prompt_type');
  const query = promptType ? `?prompt_type=${encodeURIComponent(promptType)}` : '';
  const response = await locals.backendFetch(
    `/prompts/${params.id}/workspaces/${params.workspaceId}${query}`,
    { method: 'POST' }
  );

  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse link response.' };
  }
  return json(payload, { status: response.status });
};

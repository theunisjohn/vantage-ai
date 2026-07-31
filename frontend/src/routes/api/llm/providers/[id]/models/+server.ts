import { json, type RequestHandler } from '@sveltejs/kit';

/** List models for an already-saved provider using its stored credentials, so
 *  the edit form can browse models without re-entering the (secret) API key. */
export const GET: RequestHandler = async ({ locals, params, url }) => {
  const type = url.searchParams.get('type') ?? 'completion';
  const response = await locals.backendFetch(
    `/llm/providers/${params.id}/models?type=${encodeURIComponent(type)}`
  );

  const text = await response.text();
  let payload: unknown;
  try {
    payload = text ? JSON.parse(text) : { detail: `Lookup failed (status ${response.status}).` };
  } catch {
    payload = { detail: text.slice(0, 300) || `Lookup failed (status ${response.status}).` };
  }
  return json(payload, { status: response.status });
};

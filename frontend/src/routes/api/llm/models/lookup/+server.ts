import { json, type RequestHandler } from '@sveltejs/kit';

export const POST: RequestHandler = async ({ locals, request }) => {
  const body = await request.text();

  const response = await locals.backendFetch('/llm/models/lookup', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body
  });

  // Read as text first so a non-JSON error body (timeout / HTML / empty) is
  // surfaced to the user instead of a generic "unable to parse" message.
  const text = await response.text();
  let payload: unknown;
  try {
    payload = text ? JSON.parse(text) : { detail: `Lookup failed (status ${response.status}).` };
  } catch {
    payload = {
      detail: text.slice(0, 300) || `Lookup failed (status ${response.status}).`
    };
  }

  return json(payload, { status: response.status });
};

import { json } from '@sveltejs/kit';

/** Forward a backend Response as a SvelteKit JSON response, preserving the
 *  status. Tolerates empty/204 bodies (returns null). */
export async function relay(response: Response) {
  if (response.status === 204) {
    // 204 = No Content: the response MUST have an empty body. Using
    // SvelteKit's json() here would attach a "null" body, which is an invalid
    // 204 and makes the runtime throw a 500 on send. Return a bare 204.
    return new Response(null, { status: 204 });
  }
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }
  return json(payload, { status: response.status });
}

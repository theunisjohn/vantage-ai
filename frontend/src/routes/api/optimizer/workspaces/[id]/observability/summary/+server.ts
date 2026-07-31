import { json, type RequestHandler } from '@sveltejs/kit';

export const GET: RequestHandler = async ({ locals, params, url }) => {
  const search = url.searchParams.toString();
  const path = `/optimizer/workspaces/${params.id}/observability/summary${
    search ? `?${search}` : ''
  }`;
  const response = await locals.backendFetch(path);
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse summary response.' };
  }
  return json(payload, { status: response.status });
};

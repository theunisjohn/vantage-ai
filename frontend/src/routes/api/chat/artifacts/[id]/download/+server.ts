import type { RequestHandler } from '@sveltejs/kit';

// Binary passthrough: the backend streams the stored artifact with the
// content-disposition header the browser download needs to keep.
export const GET: RequestHandler = async ({ locals, params }) => {
  const upstream = await locals.backendFetch(`/chat/artifacts/${params.id}/download`);

  const headers = new Headers();
  const contentType = upstream.headers.get('content-type');
  if (contentType) headers.set('content-type', contentType);
  const disposition = upstream.headers.get('content-disposition');
  if (disposition) headers.set('content-disposition', disposition);

  return new Response(upstream.body, { status: upstream.status, headers });
};

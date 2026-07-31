import type { RequestHandler } from '@sveltejs/kit';

// Streams the backend-generated .xlsx through verbatim. The shared relay()
// helper only handles JSON, so the binary body and download headers are
// forwarded by hand here.
export const GET: RequestHandler = async ({ locals, params }) => {
  const resp = await locals.backendFetch(`/optimizer/experiments/${params.id}/results/export`);
  const body = await resp.arrayBuffer();
  const headers = new Headers();
  const contentType = resp.headers.get('content-type');
  if (contentType) headers.set('content-type', contentType);
  const disposition = resp.headers.get('content-disposition');
  if (disposition) headers.set('content-disposition', disposition);
  return new Response(body, { status: resp.status, headers });
};

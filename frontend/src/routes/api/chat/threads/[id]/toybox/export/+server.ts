import type { RequestHandler } from '@sveltejs/kit';

// Binary passthrough: the backend streams the generated file (MD/PDF/PPTX)
// with a content-disposition header the browser download needs to keep.
export const POST: RequestHandler = async ({ locals, params, request }) => {
  const body = await request.text();
  const upstream = await locals.backendFetch(
    `/chat/threads/${params.id}/toybox/export`,
    {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body
    }
  );

  const headers = new Headers();
  const contentType = upstream.headers.get('content-type');
  if (contentType) headers.set('content-type', contentType);
  const disposition = upstream.headers.get('content-disposition');
  if (disposition) headers.set('content-disposition', disposition);

  return new Response(upstream.body, { status: upstream.status, headers });
};

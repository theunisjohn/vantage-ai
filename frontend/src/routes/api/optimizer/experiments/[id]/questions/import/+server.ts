import type { RequestHandler } from '@sveltejs/kit';
import { relay } from '../../../_proxy';

// Forwards the multipart upload (the ground-truth .xlsx + skip_first_row flag)
// to the backend verbatim — the original content-type carries the multipart
// boundary, so it must be preserved.
export const POST: RequestHandler = async ({ locals, params, request }) => {
  const contentType = request.headers.get('content-type') ?? 'application/octet-stream';
  return relay(
    await locals.backendFetch(`/optimizer/experiments/${params.id}/questions/import`, {
      method: 'POST',
      headers: { 'content-type': contentType },
      body: await request.arrayBuffer()
    })
  );
};

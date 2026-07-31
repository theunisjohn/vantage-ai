import type { RequestHandler } from '@sveltejs/kit';
import { relay } from '../../_proxy';

export const POST: RequestHandler = async ({ locals, params, request }) => {
  return relay(
    await locals.backendFetch(`/optimizer/experiments/${params.id}/questions`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: await request.text()
    })
  );
};

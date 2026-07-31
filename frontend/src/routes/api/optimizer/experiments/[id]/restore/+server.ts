import type { RequestHandler } from '@sveltejs/kit';
import { relay } from '../../_proxy';

export const POST: RequestHandler = async ({ locals, params }) => {
  return relay(
    await locals.backendFetch(`/optimizer/experiments/${params.id}/restore`, {
      method: 'POST'
    })
  );
};

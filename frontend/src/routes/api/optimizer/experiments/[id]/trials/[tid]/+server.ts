import type { RequestHandler } from '@sveltejs/kit';
import { relay } from '../../../_proxy';

export const DELETE: RequestHandler = async ({ locals, params }) => {
  return relay(
    await locals.backendFetch(
      `/optimizer/experiments/${params.id}/trials/${params.tid}`,
      { method: 'DELETE' }
    )
  );
};

export const PATCH: RequestHandler = async ({ locals, params, request }) => {
  const body = await request.text();
  return relay(
    await locals.backendFetch(
      `/optimizer/experiments/${params.id}/trials/${params.tid}`,
      {
        method: 'PATCH',
        headers: { 'content-type': 'application/json' },
        body
      }
    )
  );
};

import type { RequestHandler } from '@sveltejs/kit';
import { relay } from '../_proxy';

export const GET: RequestHandler = async ({ locals, params }) => {
  return relay(await locals.backendFetch(`/optimizer/experiments/${params.id}`));
};

export const DELETE: RequestHandler = async ({ locals, params }) => {
  return relay(
    await locals.backendFetch(`/optimizer/experiments/${params.id}`, { method: 'DELETE' })
  );
};

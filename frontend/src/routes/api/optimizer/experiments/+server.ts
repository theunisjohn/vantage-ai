import type { RequestHandler } from '@sveltejs/kit';
import { relay } from './_proxy';

export const GET: RequestHandler = async ({ locals, url }) => {
  const search = url.searchParams.toString();
  return relay(
    await locals.backendFetch(`/optimizer/experiments${search ? `?${search}` : ''}`)
  );
};

export const POST: RequestHandler = async ({ locals, request }) => {
  return relay(
    await locals.backendFetch('/optimizer/experiments', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: await request.text()
    })
  );
};

import type { RequestHandler } from '@sveltejs/kit';

// Pass the SSE stream from the backend through to the browser without
// buffering. SvelteKit wraps the body as-is; we forward the content-type
// and cache-control headers so the browser's EventSource sees a proper SSE
// stream.
export const POST: RequestHandler = async ({ locals, params, request }) => {
  const body = await request.text();
  const upstream = await locals.backendFetch(
    `/chat/threads/${params.id}/chats/stream`,
    {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body,
    }
  );

  // Return the backend SSE body directly — don't read it into memory.
  return new Response(upstream.body, {
    status: upstream.status,
    headers: {
      'content-type': 'text/event-stream',
      'cache-control': 'no-cache',
      'x-accel-buffering': 'no',
    },
  });
};

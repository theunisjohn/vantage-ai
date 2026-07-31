import { json, type RequestHandler } from '@sveltejs/kit';

export const POST: RequestHandler = async ({ cookies, locals }) => {
  // Best-effort backend logout — even if it fails (e.g. expired access),
  // we still clear the local cookies so the browser ends up signed-out.
  try {
    await locals.backendFetch('/auth/logout', { method: 'POST' });
  } catch {
    // ignore — local cleanup is what matters
  }

  cookies.delete('access_token', { path: '/' });
  cookies.delete('refresh_token', { path: '/' });

  return json({ ok: true });
};

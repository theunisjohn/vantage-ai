import { json, type RequestHandler } from '@sveltejs/kit';

/**
 * Proxy to POST /workspaces/skills/discover-mcp on the backend. The
 * SkillForm calls this from the in-form "Discover" button to live-list
 * the tools advertised by a remote MCP server without committing the
 * skill config to the DB.
 */
export const POST: RequestHandler = async ({ locals, request }) => {
  const body = await request.text();
  const response = await locals.backendFetch('/workspaces/skills/discover-mcp', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body
  });

  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { detail: 'Unable to parse discovery response.' };
  }
  return json(payload, { status: response.status });
};

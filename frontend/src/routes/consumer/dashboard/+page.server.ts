import { isRedirect } from '@sveltejs/kit';
import type { PageServerLoad } from './$types';
import { fetchMyWorkspaces } from '$lib/server/workspaces';
import type { WorkspaceListItem } from '$lib/types/workspace';
import {
  CONSUMER_STYLE_COOKIE,
  DEFAULT_CONSUMER_STYLE,
  isConsumerStyle,
  type ConsumerStyle
} from '$lib/components/consumer/style';

/** Consumer dashboard load.
 *
 *  Workspaces come from the user-scoped backend endpoint
 *  (`GET /workspaces/mine`) so users only see workspaces tied to their
 *  groups. LLM-provider metadata is NOT loaded here — the LLM router still
 *  gates `/llm/providers` behind the admin role; the consumer surface
 *  doesn't show per-message provider icons today, so we just skip it.
 *
 *  Fetch is best-effort — the page degrades to a banner when the backend
 *  is unreachable rather than crashing the whole route. SvelteKit
 *  redirects (thrown by ``fetchBackendJson`` on 401/403) must be re-raised
 *  so the framework can follow them to ``/login/admin``; catching them
 *  would render the dashboard with a useless "[object Object]" error.
 *
 *  The dashboard style cookie is consumer-only; stale/unknown values fall
 *  back to the default so removed styles never break the page. */
export const load: PageServerLoad = async ({ locals, cookies }) => {
  let workspaces: WorkspaceListItem[] = [];
  let loadError: string | null = null;
  try {
    workspaces = await fetchMyWorkspaces(locals.backendFetch);
  } catch (err) {
    if (isRedirect(err)) throw err;
    loadError = err instanceof Error ? err.message : String(err);
  }

  const rawStyle = cookies.get(CONSUMER_STYLE_COOKIE);
  const dashboardStyle: ConsumerStyle = isConsumerStyle(rawStyle)
    ? rawStyle
    : DEFAULT_CONSUMER_STYLE;

  return { workspaces, loadError, dashboardStyle };
};

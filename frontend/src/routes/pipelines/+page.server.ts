import { fail, type Actions } from '@sveltejs/kit';
import type { PageServerLoad } from './$types';
import {
  fetchDataSources,
  fetchIngestions,
  fetchLlmProviders,
  fetchPrefectDeployments,
  fetchPrefectFlowRuns,
  fetchPrefectFlows
} from '$lib/server/dataconnectors';

export const load: PageServerLoad = async ({ locals }) => {
  const [sources, ingestions, providers, flows, deployments, flowRuns] = await Promise.all([
    fetchDataSources(locals.backendFetch).catch(() => []),
    fetchIngestions(locals.backendFetch).catch(() => []),
    fetchLlmProviders(locals.backendFetch).catch(() => []),
    fetchPrefectFlows(locals.backendFetch).catch(() => []),
    fetchPrefectDeployments(locals.backendFetch).catch(() => []),
    fetchPrefectFlowRuns(locals.backendFetch).catch(() => [])
  ]);

  return {
    sources,
    ingestions,
    providers,
    flows,
    deployments,
    flowRuns,
    currentTimestamp: Date.now()
  };
};

export const actions: Actions = {
  quickrun: async ({ locals, request }) => {
    const formData = await request.formData();
    const deploymentId = String(formData.get('deployment_id') ?? '').trim();
    const sourceName = String(formData.get('source_name') ?? '').trim() || 'pipeline';

    if (!deploymentId) {
      return fail(400, {
        status: 'error',
        message: `A Prefect deployment must exist before ${sourceName} can be triggered from the overview.`
      });
    }

    let response: Response;
    try {
      response = await locals.backendFetch(`/prefect/deployments/${deploymentId}/run`, {
        method: 'POST'
      });
    } catch {
      return fail(502, {
        status: 'error',
        message: 'Unable to reach the Prefect API.'
      });
    }

    if (!response.ok) {
      let detail = `Backend error (status ${response.status})`;
      try {
        const body = (await response.json()) as { detail?: string | { message?: string } };
        if (typeof body.detail === 'string') {
          detail = body.detail;
        } else if (body.detail && typeof body.detail.message === 'string') {
          detail = body.detail.message;
        }
      } catch {
        // ignore
      }

      return fail(response.status, {
        status: 'error',
        message: detail
      });
    }

    return {
      status: 'success',
      message: `Quick run queued in Prefect for ${sourceName}.`
    };
  }
};

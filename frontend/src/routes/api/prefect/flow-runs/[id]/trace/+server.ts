import { json, type RequestHandler } from '@sveltejs/kit';

export const GET: RequestHandler = async ({ locals, params, url }) => {
  const taskRunsLimit = url.searchParams.get('task_runs_limit') ?? '200';
  const logsLimit = url.searchParams.get('logs_limit') ?? '200';
  const includeGraph = url.searchParams.get('include_graph') ?? 'false';
  const query = new URLSearchParams({
    task_runs_limit: taskRunsLimit,
    logs_limit: logsLimit,
    include_graph: includeGraph
  });

  const response = await locals.backendFetch(
    `/prefect/flow-runs/${params.id}/trace?${query.toString()}`
  );

  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = { message: 'Unable to parse trace response.' };
  }

  return json(payload, { status: response.status });
};

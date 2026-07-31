import { error, fail, redirect, type Actions } from '@sveltejs/kit';
import type { PageServerLoad } from './$types';
import {
  fetchDataSource,
  fetchPrefectDeployments,
  fetchPrefectFlowRuns,
  fetchPrefectFlows
} from '$lib/server/dataconnectors';
import type {
  PrefectDeployment,
  PrefectFlow,
  PrefectFlowRun
} from '$lib/types/dataconnector';

type BackendFetch = (path: string, init?: RequestInit) => Promise<Response>;

type ScheduleValues = {
  minute: string;
  hour: string;
  dayOfMonth: string;
  month: string;
  dayOfWeek: string;
  timezone: string;
  active: boolean;
};

type FormValues = ScheduleValues & {
  name: string;
  work_pool_name: string;
};

const DEFAULT_SCHEDULE: ScheduleValues = {
  minute: '0',
  hour: '2',
  dayOfMonth: '*',
  month: '*',
  dayOfWeek: '*',
  timezone: 'Europe/Brussels',
  active: true
};

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function scheduleFromDeployment(deployment: PrefectDeployment | null): ScheduleValues {
  const item = asRecord(deployment?.schedules?.[0]);
  const schedule = asRecord(item.schedule);
  const cron = String(schedule.cron ?? item.cron ?? '0 2 * * *');
  const [minute, hour, dayOfMonth, month, dayOfWeek] = cron.split(/\s+/);

  return {
    minute: minute || DEFAULT_SCHEDULE.minute,
    hour: hour || DEFAULT_SCHEDULE.hour,
    dayOfMonth: dayOfMonth || DEFAULT_SCHEDULE.dayOfMonth,
    month: month || DEFAULT_SCHEDULE.month,
    dayOfWeek: dayOfWeek || DEFAULT_SCHEDULE.dayOfWeek,
    timezone: String(schedule.timezone ?? item.timezone ?? DEFAULT_SCHEDULE.timezone),
    active: typeof item.active === 'boolean'
      ? item.active
      : typeof schedule.active === 'boolean'
        ? schedule.active
        : DEFAULT_SCHEDULE.active
  };
}

function slugifyName(name: string): string {
  return name
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
}

function flowForSource(
  flows: PrefectFlow[],
  deployments: PrefectDeployment[],
  sourceId: string
): PrefectFlow | null {
  const sourceFlows = flows.filter((flow) => flow.spec?.data_source_id === sourceId);
  return (
    sourceFlows.find((flow) =>
      deployments.some((deployment) => deployment.flow_id === flow.id)
    ) ??
    sourceFlows[0] ??
    null
  );
}

function deploymentForFlow(
  deployments: PrefectDeployment[],
  flow: PrefectFlow | null
): PrefectDeployment | null {
  if (!flow) return null;
  return deployments.find((deployment) => deployment.flow_id === flow.id) ?? null;
}

/** Name of the most recently started Prefect flow run for this source's
 *  flow(s), used to deep-link the "View in Prefect" button straight to that
 *  run. Null when the source has no runs yet. */
function lastRunNameForSource(
  flows: PrefectFlow[],
  flowRuns: PrefectFlowRun[],
  sourceId: string
): string | null {
  const flowIds = new Set(
    flows.filter((flow) => flow.spec?.data_source_id === sourceId).map((flow) => flow.id)
  );
  const latest = flowRuns
    .filter((run) => flowIds.has(run.flow_id) && run.start_time)
    .map((run) => ({ run, time: Date.parse(run.start_time as string) }))
    .filter((entry) => !Number.isNaN(entry.time))
    .sort((a, b) => b.time - a.time)[0]?.run;
  return latest?.name ?? null;
}

function parseForm(formData: FormData): FormValues {
  return {
    name: String(formData.get('name') ?? '').trim(),
    work_pool_name: String(formData.get('work_pool_name') ?? 'default-agent-pool').trim(),
    minute: String(formData.get('minute') ?? DEFAULT_SCHEDULE.minute),
    hour: String(formData.get('hour') ?? DEFAULT_SCHEDULE.hour),
    dayOfMonth: String(formData.get('day_of_month') ?? DEFAULT_SCHEDULE.dayOfMonth),
    month: String(formData.get('month') ?? DEFAULT_SCHEDULE.month),
    dayOfWeek: String(formData.get('day_of_week') ?? DEFAULT_SCHEDULE.dayOfWeek),
    timezone: String(formData.get('timezone') ?? DEFAULT_SCHEDULE.timezone),
    active: formData.get('active') === 'true'
  };
}

async function readBackendFailure(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown; message?: string };
    if (typeof body.message === 'string') return body.message;
    if (typeof body.detail === 'string') return body.detail;
    if (body.detail && typeof body.detail === 'object') {
      const detail = body.detail as { message?: string };
      if (typeof detail.message === 'string') return detail.message;
      return JSON.stringify(body.detail);
    }
  } catch {
    // fall through
  }
  return `Backend error (status ${response.status})`;
}

async function sendBackendJson<T>(
  backendFetch: BackendFetch,
  path: string,
  init: RequestInit
): Promise<{ ok: true; data: T } | { ok: false; status: number; message: string }> {
  let response: Response;
  try {
    response = await backendFetch(path, {
      ...init,
      headers: {
        'content-type': 'application/json',
        ...(init.headers ?? {})
      }
    });
  } catch {
    return { ok: false, status: 502, message: 'Unable to reach the backend API.' };
  }

  if (response.status === 401 || response.status === 403) {
    redirect(307, '/login/admin');
  }

  if (!response.ok) {
    return {
      ok: false,
      status: response.status,
      message: await readBackendFailure(response)
    };
  }

  return { ok: true, data: (await response.json()) as T };
}

async function sendBackendRequest(
  backendFetch: BackendFetch,
  path: string,
  init: RequestInit
): Promise<{ ok: true } | { ok: false; status: number; message: string }> {
  let response: Response;
  try {
    response = await backendFetch(path, init);
  } catch {
    return { ok: false, status: 502, message: 'Unable to reach the backend API.' };
  }

  if (response.status === 401 || response.status === 403) {
    redirect(307, '/login/admin');
  }

  if (!response.ok && response.status !== 204) {
    return {
      ok: false,
      status: response.status,
      message: await readBackendFailure(response)
    };
  }

  return { ok: true };
}

export const load: PageServerLoad = async ({ locals, params }) => {
  const sourceId = params.sourceId;
  if (!sourceId) throw error(400, 'Missing data source id');

  const [source, flows, deployments, flowRuns] = await Promise.all([
    fetchDataSource(locals.backendFetch, sourceId).catch(() => null),
    fetchPrefectFlows(locals.backendFetch).catch(() => []),
    fetchPrefectDeployments(locals.backendFetch).catch(() => []),
    fetchPrefectFlowRuns(locals.backendFetch).catch(() => [])
  ]);

  if (!source) throw error(404, 'Data source not found');

  const currentFlow = flowForSource(flows, deployments, sourceId);
  const currentDeployment = deploymentForFlow(deployments, currentFlow);
  const currentSchedule = scheduleFromDeployment(currentDeployment);

  return {
    source,
    currentFlow,
    currentDeployment,
    currentSchedule,
    lastRunName: lastRunNameForSource(flows, flowRuns, sourceId),
    initialValues: {
      name: currentDeployment?.name ?? currentFlow?.name ?? source.name,
      work_pool_name: currentDeployment?.work_pool_name ?? 'default-agent-pool',
      ...currentSchedule
    }
  };
};

export const actions: Actions = {
  save: async ({ locals, params, request }) => {
    const sourceId = params.sourceId;
    if (!sourceId) throw error(400, 'Missing data source id');

    const formData = await request.formData();
    const values = parseForm(formData);
    const slug = slugifyName(values.name);
    if (!slug) {
      return fail(400, {
        message: 'Name must contain at least one letter or number.',
        values
      });
    }

    const [flows, deployments] = await Promise.all([
      fetchPrefectFlows(locals.backendFetch).catch(() => []),
      fetchPrefectDeployments(locals.backendFetch).catch(() => [])
    ]);

    const currentFlow = flowForSource(flows, deployments, sourceId);
    const currentDeployment = deploymentForFlow(deployments, currentFlow);
    const cron = [
      values.minute,
      values.hour,
      values.dayOfMonth,
      values.month,
      values.dayOfWeek
    ].join(' ');

    let flowId = currentFlow?.id;
    if (flowId) {
      const flowUpdate = await sendBackendJson<PrefectFlow>(
        locals.backendFetch,
        `/prefect/flows/${flowId}`,
        {
          method: 'PATCH',
          body: JSON.stringify({
            description: '',
            data_source_id: sourceId,
            tags: ['ingestion', 'data-source'],
            request_body: {},
            headers: {},
            timeout_seconds: 60,
            verify_tls: true
          })
        }
      );
      if (!flowUpdate.ok) {
        return fail(flowUpdate.status, { message: flowUpdate.message, values });
      }
    } else {
      const flowCreate = await sendBackendJson<PrefectFlow>(
        locals.backendFetch,
        '/prefect/flows',
        {
          method: 'POST',
          body: JSON.stringify({
            name: slug,
            description: '',
            data_source_id: sourceId,
            tags: ['ingestion', 'data-source'],
            labels: { environment: 'local' },
            request_body: {},
            headers: {},
            timeout_seconds: 60,
            verify_tls: true
          })
        }
      );
      if (!flowCreate.ok) {
        return fail(flowCreate.status, { message: flowCreate.message, values });
      }
      flowId = flowCreate.data.id;
    }

    const deploymentPayload = {
      name: slug,
      work_pool_name: values.work_pool_name || 'default-agent-pool',
      schedule: {
        cron,
        timezone: values.timezone,
        active: values.active
      },
      parameters: {}
    };

    if (currentDeployment) {
      const deploymentUpdate = await sendBackendJson<PrefectDeployment>(
        locals.backendFetch,
        `/prefect/deployments/${currentDeployment.id}`,
        {
          method: 'PATCH',
          body: JSON.stringify(deploymentPayload)
        }
      );
      if (!deploymentUpdate.ok) {
        return fail(deploymentUpdate.status, {
          message: deploymentUpdate.message,
          values
        });
      }
    } else {
      const deploymentCreate = await sendBackendJson<PrefectDeployment>(
        locals.backendFetch,
        '/prefect/deployments',
        {
          method: 'POST',
          body: JSON.stringify({
            ...deploymentPayload,
            flow_id: flowId
          })
        }
      );
      if (!deploymentCreate.ok) {
        return fail(deploymentCreate.status, {
          message: deploymentCreate.message,
          values
        });
      }
    }

    redirect(303, '/pipelines');
  },

  delete: async ({ locals, params }) => {
    const sourceId = params.sourceId;
    if (!sourceId) throw error(400, 'Missing data source id');

    const [flows, deployments] = await Promise.all([
      fetchPrefectFlows(locals.backendFetch).catch(() => []),
      fetchPrefectDeployments(locals.backendFetch).catch(() => [])
    ]);

    const currentFlow = flowForSource(flows, deployments, sourceId);
    const currentDeployment = deploymentForFlow(deployments, currentFlow);

    if (!currentFlow && !currentDeployment) {
      return fail(404, { message: 'No Prefect schedule exists for this data source.' });
    }

    if (currentDeployment) {
      const deploymentDelete = await sendBackendRequest(
        locals.backendFetch,
        `/prefect/deployments/${currentDeployment.id}`,
        { method: 'DELETE' }
      );
      if (!deploymentDelete.ok) {
        return fail(deploymentDelete.status, { message: deploymentDelete.message });
      }
    }

    if (currentFlow) {
      const flowDelete = await sendBackendRequest(
        locals.backendFetch,
        `/prefect/flows/${currentFlow.id}`,
        { method: 'DELETE' }
      );
      if (!flowDelete.ok) {
        return fail(flowDelete.status, { message: flowDelete.message });
      }
    }

    redirect(303, '/pipelines');
  }
};

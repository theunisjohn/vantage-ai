import { error, fail, redirect, type Actions } from '@sveltejs/kit';
import type { PageServerLoad } from './$types';
import { isValidPassword, PASSWORD_RULE_MESSAGE } from '$lib/password';
import { fetchGroups } from '$lib/server/groups';
import { fetchUser } from '$lib/server/users';

export const load: PageServerLoad = async ({ locals, params }) => {
  const [groups, user] = await Promise.all([
    fetchGroups(locals.backendFetch),
    fetchUser(locals.backendFetch, params.id).catch(() => null)
  ]);

  if (!user) {
    throw error(404, 'User not found');
  }

  return { groups, user };
};

function valuesFrom(formData: FormData) {
  return {
    email: String(formData.get('email') ?? '').trim(),
    full_name: String(formData.get('full_name') ?? '').trim(),
    password: String(formData.get('password') ?? ''),
    status: String(formData.get('status') ?? '').trim(),
    allow_api: formData.get('allow_api') === 'true',
    groups: formData.getAll('groups').map((value) => String(value))
  };
}

async function readError(response: Response, fallback: string): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: string };
    return body.detail ?? fallback;
  } catch {
    return fallback;
  }
}

export const actions: Actions = {
  update: async ({ locals, params, request }) => {
    const formData = await request.formData();
    const values = valuesFrom(formData);

    if (!values.email) {
      return fail(400, {
        message: 'Email is required.',
        values
      });
    }

    if (values.password && !isValidPassword(values.password)) {
      return fail(400, {
        message: PASSWORD_RULE_MESSAGE,
        values
      });
    }

    const payload: Record<string, unknown> = {
      email: values.email,
      full_name: values.full_name || null,
      allow_api: values.allow_api,
      groups: values.groups
    };
    if (values.status) {
      payload.status = values.status;
    }
    if (values.password) {
      payload.password = values.password;
    }

    let response: Response;
    try {
      response = await locals.backendFetch(`/auth/users/${params.id}`, {
        method: 'PATCH',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(payload)
      });
    } catch {
      return fail(502, {
        message: 'Unable to reach the users API.',
        values
      });
    }

    if (response.status === 401 || response.status === 403) {
      redirect(307, '/login/admin');
    }

    if (!response.ok) {
      return fail(response.status, {
        message: await readError(response, `Backend error (status ${response.status})`),
        values
      });
    }

    redirect(303, '/users');
  },

  reinvite: async ({ locals, params, url }) => {
    let response: Response;
    try {
      response = await locals.backendFetch(`/auth/users/${params.id}/invite`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ invite_base_url: url.origin })
      });
    } catch {
      return fail(502, { message: 'Unable to reach the users API.' });
    }

    if (response.status === 401 || response.status === 403) {
      redirect(307, '/login/admin');
    }
    if (!response.ok) {
      return fail(response.status, {
        message: await readError(response, `Backend error (status ${response.status})`)
      });
    }

    const body = (await response.json()) as {
      invite_token: string;
      email_sent: boolean;
      email_error: string | null;
    };
    // Surfaced once to the form; the raw token is never returned again.
    return {
      inviteToken: body.invite_token,
      emailSent: body.email_sent,
      emailError: body.email_error
    };
  },

  generateKey: async ({ locals, params }) => {
    let response: Response;
    try {
      response = await locals.backendFetch(`/auth/users/${params.id}/api-key`, {
        method: 'POST'
      });
    } catch {
      return fail(502, { message: 'Unable to reach the users API.' });
    }

    if (response.status === 401 || response.status === 403) {
      redirect(307, '/login/admin');
    }
    if (!response.ok) {
      return fail(response.status, {
        message: await readError(response, `Backend error (status ${response.status})`)
      });
    }

    const body = (await response.json()) as { api_key: string; api_key_prefix: string };
    // Surfaced once to the form; the raw key is never returned again.
    return { apiKey: body.api_key };
  },

  revokeKey: async ({ locals, params }) => {
    let response: Response;
    try {
      response = await locals.backendFetch(`/auth/users/${params.id}/api-key`, {
        method: 'DELETE'
      });
    } catch {
      return fail(502, { message: 'Unable to reach the users API.' });
    }

    if (response.status === 401 || response.status === 403) {
      redirect(307, '/login/admin');
    }
    if (!response.ok && response.status !== 204) {
      return fail(response.status, {
        message: await readError(response, `Backend error (status ${response.status})`)
      });
    }

    redirect(303, `/users/${params.id}/edit`);
  }
};

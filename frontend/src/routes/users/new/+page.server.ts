import { fail, redirect, type Actions } from '@sveltejs/kit';
import type { PageServerLoad } from './$types';
import { fetchGroups } from '$lib/server/groups';

export const load: PageServerLoad = async ({ locals }) => {
  const groups = await fetchGroups(locals.backendFetch);
  return { groups };
};

function valuesFrom(formData: FormData) {
  return {
    email: String(formData.get('email') ?? '').trim(),
    full_name: String(formData.get('full_name') ?? '').trim(),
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
  invite: async ({ locals, request, url }) => {
    const formData = await request.formData();
    const values = valuesFrom(formData);

    if (!values.email) {
      return fail(400, {
        message: 'Email is required.',
        values
      });
    }

    let response: Response;
    try {
      response = await locals.backendFetch('/auth/users/invite', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          email: values.email,
          full_name: values.full_name || null,
          groups: values.groups,
          allow_api: values.allow_api,
          // The backend composes and emails <origin>/invite/<token>.
          invite_base_url: url.origin
        })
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

    const body = (await response.json()) as {
      email: string;
      invite_token: string;
      email_sent: boolean;
      email_error: string | null;
    };
    // No redirect: the form confirms the emailed invite — or, when the mail
    // couldn't be sent, shows the one-time link as a manual fallback.
    return {
      inviteToken: body.invite_token,
      invitedEmail: body.email,
      emailSent: body.email_sent,
      emailError: body.email_error
    };
  }
};

import { fail, type Actions } from '@sveltejs/kit';
import type { PageServerLoad } from './$types';
import { isValidPassword, PASSWORD_RULE_MESSAGE } from '$lib/password';

async function readError(response: Response, fallback: string): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: string };
    return body.detail ?? fallback;
  } catch {
    return fallback;
  }
}

/** Public page: validates the reset token server-side so the form only
 *  renders for a live link. No auth cookies are needed. */
export const load: PageServerLoad = async ({ locals, params }) => {
  let response: Response;
  try {
    response = await locals.backendFetch(`/auth/password/reset/${params.token}`);
  } catch {
    return { invalid: true, reason: 'The reset service is unreachable. Try again shortly.' };
  }

  if (!response.ok) {
    return {
      invalid: true,
      reason: await readError(
        response,
        'This reset link is not valid. Request a new one from the sign-in page.'
      )
    };
  }

  const info = (await response.json()) as { email: string };
  return { invalid: false, email: info.email };
};

export const actions: Actions = {
  reset: async ({ locals, params, request }) => {
    const formData = await request.formData();
    const password = String(formData.get('password') ?? '');
    const confirm = String(formData.get('confirm') ?? '');

    if (!isValidPassword(password)) {
      return fail(400, { message: PASSWORD_RULE_MESSAGE });
    }
    if (password !== confirm) {
      return fail(400, { message: 'Passwords do not match.' });
    }

    let response: Response;
    try {
      response = await locals.backendFetch(`/auth/password/reset/${params.token}`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ password })
      });
    } catch {
      return fail(502, { message: 'The reset service is unreachable. Try again shortly.' });
    }

    if (!response.ok) {
      return fail(response.status, {
        message: await readError(response, `Could not reset the password (status ${response.status}).`)
      });
    }

    return { done: true };
  }
};

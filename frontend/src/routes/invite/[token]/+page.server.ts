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

/** Public page: validates the invite token server-side so the form only
 *  renders for a live invite. No auth cookies are needed. */
export const load: PageServerLoad = async ({ locals, params }) => {
  let response: Response;
  try {
    response = await locals.backendFetch(`/auth/invite/${params.token}`);
  } catch {
    return { invalid: true, reason: 'The invite service is unreachable. Try again shortly.' };
  }

  if (!response.ok) {
    return {
      invalid: true,
      reason: await readError(
        response,
        'This invite link is not valid. Ask your administrator for a new one.'
      )
    };
  }

  const info = (await response.json()) as { email: string; full_name: string | null };
  return { invalid: false, email: info.email, fullName: info.full_name };
};

export const actions: Actions = {
  accept: async ({ locals, params, request }) => {
    const formData = await request.formData();
    const fullName = String(formData.get('full_name') ?? '').trim();
    const password = String(formData.get('password') ?? '');
    const confirm = String(formData.get('confirm') ?? '');

    if (!isValidPassword(password)) {
      return fail(400, { message: PASSWORD_RULE_MESSAGE, fullName });
    }
    if (password !== confirm) {
      return fail(400, { message: 'Passwords do not match.', fullName });
    }

    let response: Response;
    try {
      response = await locals.backendFetch(`/auth/invite/${params.token}/accept`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ password, full_name: fullName || null })
      });
    } catch {
      return fail(502, { message: 'The invite service is unreachable. Try again shortly.', fullName });
    }

    if (!response.ok) {
      return fail(response.status, {
        message: await readError(response, `Could not accept the invite (status ${response.status}).`),
        fullName
      });
    }

    return { accepted: true };
  }
};

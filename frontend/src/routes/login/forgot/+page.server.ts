import { fail, type Actions } from '@sveltejs/kit';

export const actions: Actions = {
  default: async ({ locals, request, url }) => {
    const formData = await request.formData();
    const email = String(formData.get('email') ?? '').trim();

    if (!email) {
      return fail(400, { message: 'Email is required.', values: { email } });
    }

    let response: Response;
    try {
      // reset_base_url is this server's own origin — never client input —
      // so the emailed link can only ever point back at this site.
      response = await locals.backendFetch('/auth/password/forgot', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ email, reset_base_url: url.origin })
      });
    } catch {
      return fail(502, {
        message: 'Unable to reach the authentication service. Please try again shortly.',
        values: { email }
      });
    }

    if (!response.ok) {
      let detail = 'Could not request a reset link. Please try again.';
      try {
        const body = (await response.json()) as { detail?: unknown };
        if (typeof body.detail === 'string') detail = body.detail;
      } catch {
        // ignore
      }
      return fail(response.status, { message: detail, values: { email } });
    }

    return { sent: true, values: { email } };
  }
};

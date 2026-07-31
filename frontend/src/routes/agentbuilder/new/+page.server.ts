import { fail, redirect, type Actions } from '@sveltejs/kit';

function slugify(raw: string): string {
  return raw
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 64);
}

export const actions: Actions = {
  create: async ({ locals, request }) => {
    const formData = await request.formData();
    const name = String(formData.get('name') ?? '').trim();
    const slugRaw = String(formData.get('slug') ?? '').trim();
    const description = String(formData.get('description') ?? '').trim();

    if (!name) {
      return fail(400, {
        message: 'Name is required.',
        values: { name, slug: slugRaw, description }
      });
    }

    // Fall back to deriving the slug from the name when the user leaves the
    // slug field blank. The backend rejects empty slugs.
    const slug = slugRaw || slugify(name);
    if (!slug) {
      return fail(400, {
        message:
          'Could not derive a slug from the name. Provide one explicitly.',
        values: { name, slug: slugRaw, description }
      });
    }

    let response: Response;
    try {
      response = await locals.backendFetch('/workspaces', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          name,
          slug,
          description: description || null
        })
      });
    } catch {
      return fail(502, {
        message: 'Unable to reach the workspaces API.',
        values: { name, slug, description }
      });
    }

    if (response.status === 401 || response.status === 403) {
      redirect(307, '/login/admin');
    }

    if (!response.ok) {
      let detail = `Backend error (status ${response.status})`;
      try {
        const body = (await response.json()) as { detail?: string };
        if (body.detail) detail = body.detail;
      } catch {
        // ignore parse errors — fall back to the status-code message above
      }
      return fail(response.status, {
        message: detail,
        values: { name, slug, description }
      });
    }

    // Drop the user straight into the builder canvas for the new workspace.
    let newId: string | null = null;
    try {
      const created = (await response.json()) as { id?: string };
      if (created && typeof created.id === 'string') newId = created.id;
    } catch {
      // ignore — fall back to the listing
    }

    redirect(303, newId ? `/agentbuilder/${newId}` : '/agentbuilder');
  }
};

<script lang="ts">
  import ConsoleShell from '$lib/components/console/ConsoleShell.svelte';
  import type { PageData, ActionData } from './$types';

  let { data, form }: { data: PageData; form: ActionData } = $props();

  const role = $derived(data.role);
  const navitems = $derived(role?.navitems ?? []);

  // Capture the action's echoed values once at mount so we restore the form
  // on a validation-error re-render. The form prop changes per render; the
  // page rerenders on `fail()`, so the initial capture is correct.
  // svelte-ignore state_referenced_locally
  const initialValues =
    (form as { values?: { name?: string; slug?: string; description?: string } } | null)
      ?.values ?? null;

  let name = $state(initialValues?.name ?? '');
  let slug = $state(initialValues?.slug ?? '');
  let description = $state(initialValues?.description ?? '');
  /** True until the user types in the slug field — auto-derives from name. */
  let slugAuto = $state(!initialValues?.slug);

  function deriveSlug(raw: string): string {
    return raw
      .toLowerCase()
      .trim()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '')
      .slice(0, 64);
  }

  function onNameInput(event: Event) {
    const next = (event.currentTarget as HTMLInputElement).value;
    name = next;
    if (slugAuto) slug = deriveSlug(next);
  }

  function onSlugInput(event: Event) {
    slug = (event.currentTarget as HTMLInputElement).value;
    slugAuto = false;
  }
</script>

<svelte:head>
  <title>New workspace · Agent Builder · Vantage</title>
</svelte:head>

<ConsoleShell {navitems} activeId="agentbuilder">
  <header class="page-header">
    <p class="eyebrow">
      <a class="breadcrumb-link" href="/agentbuilder">Agent Builder</a>
      <span aria-hidden="true">→ New workspace</span>
    </p>
    <h1 class="page-title">New workspace</h1>
    <p class="page-lead muted">
      Give the workspace a name and a slug. You'll wire up providers, skills, data sources, and
      prompts in the builder canvas after it's created.
    </p>
  </header>

  <div class="canvas-divider"></div>

  <form class="form card" method="POST" action="?/create">
    {#if form?.message}
      <p class="form-error">{form.message}</p>
    {/if}

    <label class="field-block">
      <span class="field-label">Name</span>
      <input
        class="field"
        type="text"
        name="name"
        value={name}
        oninput={onNameInput}
        placeholder="e.g. Customer Support Agent"
        required
        autocomplete="off"
      />
    </label>

    <label class="field-block">
      <span class="field-label">Slug</span>
      <input
        class="field mono"
        type="text"
        name="slug"
        value={slug}
        oninput={onSlugInput}
        placeholder="customer-support"
        pattern="[a-z0-9][a-z0-9-]*"
        autocomplete="off"
      />
      <span class="muted">
        Lowercase letters, digits, and hyphens. Auto-derived from the name until you type here.
      </span>
    </label>

    <label class="field-block">
      <span class="field-label">Description <span class="optional">(optional)</span></span>
      <textarea
        class="field"
        name="description"
        rows="3"
        value={description}
        oninput={(e) => (description = (e.currentTarget as HTMLTextAreaElement).value)}
        placeholder="What does this agent do?"
      ></textarea>
    </label>

    <div class="actions">
      <a class="ghost-button" href="/agentbuilder">Cancel</a>
      <button class="primary-button accent" type="submit" disabled={!name.trim()}>
        Create workspace
      </button>
    </div>
  </form>
</ConsoleShell>

<style>
  .page-header {
    display: grid;
    gap: var(--space-2);
    max-width: var(--content-max-width);
  }

  .breadcrumb-link {
    color: var(--color-text-secondary);
    text-decoration: none;
  }

  .breadcrumb-link:hover {
    color: var(--color-text-primary);
  }

  .page-lead {
    margin: 0;
    font-size: 15px;
  }

  .canvas-divider {
    height: 1px;
    margin: var(--space-6) 0 var(--space-8);
    background: var(--color-border);
  }

  .form {
    display: grid;
    gap: var(--space-4);
    padding: var(--space-6);
    max-width: 640px;
  }

  .form-error {
    margin: 0;
    padding: var(--space-3) var(--space-4);
    background: color-mix(in srgb, var(--color-danger) 14%, transparent);
    color: var(--color-danger);
    border-radius: var(--radius-sm);
    font-size: 13px;
  }

  .field-block {
    display: grid;
    gap: 6px;
  }

  .field-label {
    font-size: 13px;
    font-weight: 600;
  }

  .field-label .optional {
    color: var(--color-text-secondary);
    font-weight: 400;
  }

  .field.mono {
    font-family: var(--font-mono, ui-monospace, SFMono-Regular, Menlo, monospace);
  }

  .actions {
    display: flex;
    justify-content: flex-end;
    gap: var(--space-3);
    padding-top: var(--space-2);
  }

  .ghost-button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    padding: 8px 14px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
    color: var(--color-text-primary);
    font-weight: 600;
    text-decoration: none;
    font-size: 13px;
  }

  .ghost-button:hover {
    background: var(--color-surface-hover);
  }
</style>

<script lang="ts">
  import { providersForType } from '$lib/mock/llm-catalogue';

  let {
    providerType = 'completion'
  }: {
    providerType?: 'completion' | 'embedding';
  } = $props();

  let selectedKey = $state('');

  const availableProviders = $derived(providersForType(providerType));
  const selectedProvider = $derived(
    availableProviders.find((provider) => provider.key === selectedKey) ?? availableProviders[0]
  );

  $effect(() => {
    if (!availableProviders.some((provider) => provider.key === selectedKey)) {
      selectedKey = availableProviders[0]?.key ?? '';
    }
  });
</script>

<section class="card journey-card stack-6">
  <div>
    <p class="eyebrow">{providerType} setup</p>
    <h2 class="page-title">Configure AI providers with registry-driven forms.</h2>
    <p class="muted">
      This draft mirrors the onboarding rule in `FrontEndDesign.md`: pick a provider,
      show its branded icon, and render fields from the provider catalogue.
    </p>
  </div>

  <div class="grid-2">
    <div class="stack-4">
      <label class="stack-2">
        <span class="section-title">Provider</span>
        <select class="select" bind:value={selectedKey}>
          {#each availableProviders as provider}
            <option value={provider.key}>{provider.label}</option>
          {/each}
        </select>
      </label>

      {#if selectedProvider}
        <article class="subtle-card provider-card">
          <div class="provider-row">
            <img class="provider-logo" src={selectedProvider.icon} alt={selectedProvider.label} />
            <div class="stack-2">
              <strong>{selectedProvider.label}</strong>
              <span class="muted">{selectedProvider.description}</span>
            </div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <span class="pill active">{providerType}</span>
            {#if selectedProvider.supports_model_listing}
              <span class="pill">Model listing</span>
            {/if}
          </div>
        </article>
      {/if}
    </div>

    <div class="stack-4">
      {#if selectedProvider}
        <div class="stack-2">
          <h3 class="section-title">Required fields</h3>
          {#each selectedProvider.required_config_fields as field}
            <label class="stack-2">
              <span>{field.display_label}</span>
              <input
                class="field"
                type={field.field_type === 'password' ? 'password' : 'text'}
                placeholder={field.key}
              />
              <span class="muted">{field.description}</span>
            </label>
          {/each}
        </div>

        {#if selectedProvider.optional_config_fields.length > 0}
          <div class="stack-2">
            <h3 class="section-title">Optional fields</h3>
            {#each selectedProvider.optional_config_fields as field}
              <label class="stack-2">
                <span>{field.display_label}</span>
                <input class="field" type="text" placeholder={field.key} />
              </label>
            {/each}
          </div>
        {/if}
      {/if}
    </div>
  </div>
</section>

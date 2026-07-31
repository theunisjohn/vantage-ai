<script lang="ts">
  import '../app.css';
  import ThemeProvider from '$lib/components/theme/ThemeProvider.svelte';
  import type { LayoutData } from './$types';

  let { data, children }: { data: LayoutData; children: import('svelte').Snippet } = $props();
</script>

<ThemeProvider theme={data.preferences.theme} mode={data.preferences.mode}>
  {@render children()}
</ThemeProvider>

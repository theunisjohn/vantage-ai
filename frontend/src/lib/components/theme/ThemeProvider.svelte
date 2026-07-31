<script lang="ts">
  import { untrack, type Snippet } from 'svelte';
  import { themePreferences } from '$lib/stores/preferences.svelte';
  import type { ModeName, ThemeName } from '$lib/theme/themes';

  type Props = {
    theme: ThemeName;
    mode: ModeName;
    children: Snippet;
  };

  let { theme, mode, children }: Props = $props();

  // Re-hydrate only when the *server-provided* look changes (navigation, or
  // the redirect after login). `hydrate` re-reads the store's own theme/mode
  // when it re-applies the document attributes, so tracking those reads would
  // make every setTheme/setMode call re-run this effect and immediately snap
  // the store back to the SSR value — dark mode could never stick. Read the
  // props here, then run the hydrate untracked.
  $effect(() => {
    const initial = { theme, mode };
    untrack(() => themePreferences.hydrate(initial));
  });
</script>

{@render children()}

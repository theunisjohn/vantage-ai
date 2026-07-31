import adapter from '@sveltejs/adapter-node';
import { vitePreprocess } from '@sveltejs/vite-plugin-svelte';

/** @type {import('@sveltejs/kit').Config} */
const config = {
  preprocess: vitePreprocess(),
  kit: {
    // adapter-node builds a self-hostable server (`node build`) served in the
    // app container. The SvelteKit server is the browser-facing tier and
    // proxies to FastAPI server-side (see src/hooks.server.ts). HOST/PORT are
    // read from the environment at runtime.
    adapter: adapter(),
    // LAN POC/demo: served over plain http from an arbitrary host/IP, so the
    // built-in origin-based CSRF check (which assumes a single known https
    // origin) would reject every form POST. Disabled here; cookies remain
    // SameSite=Lax. Re-enable (and serve https behind a proxy) for production.
    csrf: { checkOrigin: false }
  }
};

export default config;

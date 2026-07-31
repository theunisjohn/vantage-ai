declare global {
  namespace App {
    interface Locals {
      /**
       * Server-side fetch to the Vantage backend. Automatically attaches the
       * caller's `access_token` cookie, and on a 401 response transparently
       * tries `POST /auth/refresh` once (using the `refresh_token` cookie),
       * stores the rotated cookies on the SvelteKit response, and retries
       * the original request once with the new access token.
       *
       * `path` is a backend-relative path (e.g. `/data/connectors`).
       */
      backendFetch: (path: string, init?: RequestInit) => Promise<Response>;
    }
  }
}

export {};

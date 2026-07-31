# Vantage Frontend

SvelteKit 5 draft implementing the admin user journey up to and including the
Admin Dashboard.

## Included journey

- `/` Journey overview
- `/setup/admin` First-run root admin creation
- `/setup/providers/completion` Completion provider setup
- `/setup/providers/embedding` Embedding provider setup
- `/login/admin` Admin login
- `/admin/dashboard` Admin dashboard shell

## Notes

- Uses Svelte 5 runes for local state in interactive screens.
- Styled to follow the warm, flat, two-pane language described in `styleguide.md`.
- Provider setup uses a local catalogue derived from the backend LLM registry and frontend assets.

import { redirect } from '@sveltejs/kit';

export const load = async () => {
  // Optimizer is a parent nav item; default to the Observability child.
  redirect(307, '/experiments/observability');
};

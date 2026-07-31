import { env } from '$env/dynamic/private';

/** Whether auth/session cookies get the `Secure` attribute.
 *
 *  Defaults to `false` so the app works over plain http on a LAN (the intended
 *  POC/demo deployment): browsers drop `Secure` cookies on http, which would
 *  otherwise silently break login/session persistence. Set `COOKIE_SECURE=true`
 *  only when serving over https (e.g. behind a TLS-terminating reverse proxy).
 */
export function cookieSecure(): boolean {
  return env.COOKIE_SECURE === 'true';
}

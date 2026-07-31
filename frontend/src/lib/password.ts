/** Shared account-password policy, enforced everywhere a password is set:
 *  root admin setup, invite acceptance, password reset, profile edit, and
 *  the admin user editor. The backend mirrors this rule in its schemas. */
export const PASSWORD_RULE_MESSAGE =
  'Password must be at least 8 characters and include an uppercase letter and a number.';

export function isValidPassword(password: string): boolean {
  return password.length >= 8 && /[A-Z]/.test(password) && /[0-9]/.test(password);
}

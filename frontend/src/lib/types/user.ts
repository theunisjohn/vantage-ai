export type CurrentUser = {
  sub: string;
  email: string;
  full_name: string | null;
  groups: string[];
  roles: string[];
  clearance_level: number | null;
  is_root: boolean;
};

export type UserGroupBadge = {
  id: string;
  name: string;
  classification_level: string;
};

/** Account lifecycle: invited → accepted (password set, awaiting admin
 *  activation) → active (may log in); blocked locks the account. */
export type UserStatus = 'invited' | 'accepted' | 'active' | 'blocked';

export const USER_STATUSES: UserStatus[] = ['invited', 'accepted', 'active', 'blocked'];

export const USER_STATUS_LABELS: Record<UserStatus, string> = {
  invited: 'Invited',
  accepted: 'Accepted',
  active: 'Active',
  blocked: 'Blocked'
};

export type AdminUser = {
  id: string;
  email: string;
  full_name: string | null;
  status: UserStatus;
  groups: UserGroupBadge[];
};

export type AdminUserDetail = {
  id: string;
  email: string;
  full_name: string | null;
  status: UserStatus;
  groups: string[];
  allow_api: boolean;
  /** Non-secret display label for the user's API key, or null if none set. */
  api_key_prefix: string | null;
};

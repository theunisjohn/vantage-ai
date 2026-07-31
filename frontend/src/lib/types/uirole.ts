export type UiNavLink = {
  type?: 'navitem';
  name: string;
  id: string;
  path: string;
  icon?: string;
  parent_id: string | null;
};

export type UiNavDivider = {
  type: 'divider';
  name: string;
};

export type UiNavItem = UiNavLink | UiNavDivider;

export function isNavLink(item: UiNavItem): item is UiNavLink {
  return item.type !== 'divider';
}

export type UiRole = {
  name: string;
  clearance_level?: number;
  dashboard_route?: string;
  navitems: UiNavItem[];
  api_permissions: Array<Record<string, string>>;
};

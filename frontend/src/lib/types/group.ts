export type GroupWorkspaceBadge = {
  id: string;
  name: string;
  slug: string;
};

export type GroupRoleBadge = {
  id: string;
  name: string;
  clearance_level: number;
};

export type GroupDocumentCollectionBadge = {
  id: string;
  name: string;
};

export type SecurityGroup = {
  id: string;
  name: string;
  description: string;
  classification_level: string;
  parent_group_id: string | null;
  parent_group_name: string | null;
  is_fixed: boolean;
  user_count: number;
  workspaces: GroupWorkspaceBadge[];
  roles: GroupRoleBadge[];
  document_collections: GroupDocumentCollectionBadge[];
};

export type SecurityGroupDetail = {
  id: string;
  name: string;
  description: string;
  classification_level: string;
  parent_group_id: string | null;
  is_fixed: boolean;
  workspaces: string[];
  roles: string[];
  document_collections: string[];
};

export type SecurityRole = {
  id: string;
  name: string;
  description: string | null;
  clearance_level: number;
};

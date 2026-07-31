export type SkillFieldType =
  | 'text'
  | 'textarea'
  | 'numeric'
  | 'dropdown'
  | 'password'
  | 'boolean';

export type SkillRegistryFieldOption = {
  key: string;
  display_label: string;
};

export type SkillRegistryField = {
  key: string;
  display_label?: string | null;
  description?: string | null;
  field_type?: SkillFieldType | null;
  options?: SkillRegistryFieldOption[];
  /** Conditional render: only show this field when sibling fields hold
   *  one of the listed values. e.g. `{ service_type: ['tavily'] }` keeps
   *  the field visible only while the operator has picked Tavily. Absent
   *  or empty ⇒ always visible. */
  visible_when?: Record<string, string[]>;
};

export type SkillRegistryEntry = {
  key: string;
  icon?: string | null;
  required_config_keys: SkillRegistryField[];
  optional_config_keys: SkillRegistryField[];
};

export type Skill = {
  id: string;
  name: string;
  identifier: string;
  description: string | null;
  config: Record<string, unknown> | null;
  is_fixed: boolean;
  created_at: string;
  updated_at: string;
};

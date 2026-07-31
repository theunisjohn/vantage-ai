export type LlmProviderFieldType = 'password' | 'url' | 'lookup' | null;

export type LlmProviderConfigField = {
  key: string;
  display_label?: string | null;
  description?: string | null;
  field_type?: LlmProviderFieldType;
  lookup_function?: string | null;
  /** Optional prefill for the create form when the operator hasn't typed a
   *  value (e.g. a provider's default OpenAI-compatible base_url). */
  default_value?: string | null;
};

export type LlmProviderCatalogueEntry = {
  key: string;
  label: string;
  description?: string | null;
  icon?: string | null;
  required_config_fields: LlmProviderConfigField[];
  optional_config_fields: LlmProviderConfigField[];
  supported_model_types: string[];
  supports_model_listing: boolean;
};

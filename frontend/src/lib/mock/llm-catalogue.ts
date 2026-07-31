import anthropicLogo from '$lib/assets/llmprovider/anthropic.png';
import azureOpenAiLogo from '$lib/assets/llmprovider/azure_openai.png';
import cohereLogo from '$lib/assets/llmprovider/cohere.png';
import deepseekLogo from '$lib/assets/llmprovider/deepseek.png';
import geminiLogo from '$lib/assets/llmprovider/gemini.png';
import grokLogo from '$lib/assets/llmprovider/grok.png';
import mistralLogo from '$lib/assets/llmprovider/mistral.png';
import openAiLogo from '$lib/assets/llmprovider/openai.png';

export type ProviderField = {
  key: string;
  display_label: string;
  description: string;
  field_type?: string;
};

export type ProviderCatalogueItem = {
  key: string;
  label: string;
  description: string;
  icon: string;
  required_config_fields: ProviderField[];
  optional_config_fields: ProviderField[];
  supported_model_types: ('completion' | 'embedding')[];
  supports_model_listing: boolean;
};

export const providerCatalogue: ProviderCatalogueItem[] = [
  {
    key: 'openai',
    label: 'OpenAI',
    description: 'Hosted OpenAI models for chat completions and embeddings.',
    icon: openAiLogo,
    required_config_fields: [
      { key: 'model_name', display_label: 'Model', description: 'Model identifier to use for this provider.' },
      { key: 'api_key', display_label: 'API Key', description: 'OpenAI API key used for authenticated requests.', field_type: 'password' }
    ],
    optional_config_fields: [
      { key: 'base_url', display_label: 'Base URL', description: 'Optional custom API base URL for compatible gateways.', field_type: 'url' },
      { key: 'organization', display_label: 'Organization', description: 'Optional OpenAI organization identifier.' },
      { key: 'project', display_label: 'Project', description: 'Optional OpenAI project identifier.' }
    ],
    supported_model_types: ['completion', 'embedding'],
    supports_model_listing: true
  },
  {
    key: 'azure_openai',
    label: 'Azure AI Foundry',
    description:
      'Model deployments on an Azure AI Foundry resource, via its OpenAI-compatible v1 API.',
    icon: azureOpenAiLogo,
    required_config_fields: [
      {
        key: 'model_name',
        display_label: 'Deployment',
        description: "Deployment name as it appears in the Foundry portal (e.g. 'gpt-4.1')."
      },
      {
        key: 'base_url',
        display_label: 'Endpoint',
        description:
          'Foundry resource endpoint (e.g. https://my-resource.services.ai.azure.com).',
        field_type: 'url'
      },
      {
        key: 'api_key',
        display_label: 'API Key',
        description: 'Foundry resource API key.',
        field_type: 'password'
      }
    ],
    optional_config_fields: [
      {
        key: 'api_version',
        display_label: 'API Version',
        description: "Defaults to 'preview'. Leave blank to use the GA surface."
      }
    ],
    supported_model_types: ['completion', 'embedding'],
    supports_model_listing: true
  },
  {
    key: 'anthropic',
    label: 'Anthropic',
    description: 'Anthropic Claude models for completion-style chat workflows.',
    icon: anthropicLogo,
    required_config_fields: [
      { key: 'model_name', display_label: 'Model', description: 'Model identifier to use for this provider.' },
      { key: 'api_key', display_label: 'API Key', description: 'Anthropic API key.', field_type: 'password' }
    ],
    optional_config_fields: [
      { key: 'base_url', display_label: 'Base URL', description: 'Optional custom Anthropic-compatible API URL.', field_type: 'url' }
    ],
    supported_model_types: ['completion'],
    supports_model_listing: false
  },
  {
    key: 'gemini',
    label: 'Google Gemini',
    description: 'Google Gemini APIs for generation and embedding workloads.',
    icon: geminiLogo,
    required_config_fields: [
      { key: 'model_name', display_label: 'Model', description: 'Model identifier to use for this provider.' },
      { key: 'api_key', display_label: 'API Key', description: 'Google AI Studio or Gemini API key.', field_type: 'password' }
    ],
    optional_config_fields: [
      { key: 'base_url', display_label: 'Base URL', description: 'Optional Gemini-compatible API base URL.', field_type: 'url' },
      { key: 'project_id', display_label: 'Project ID', description: 'Optional Google Cloud project for managed setups.' }
    ],
    supported_model_types: ['completion', 'embedding'],
    supports_model_listing: true
  },
  {
    key: 'deepseek',
    label: 'DeepSeek',
    description: 'DeepSeek hosted models exposed through an OpenAI-style API surface.',
    icon: deepseekLogo,
    required_config_fields: [
      { key: 'model_name', display_label: 'Model', description: 'Model identifier to use for this provider.' },
      { key: 'api_key', display_label: 'API Key', description: 'DeepSeek API key.', field_type: 'password' }
    ],
    optional_config_fields: [
      { key: 'base_url', display_label: 'Base URL', description: 'Optional DeepSeek-compatible API base URL.', field_type: 'url' }
    ],
    supported_model_types: ['completion'],
    supports_model_listing: true
  },
  {
    key: 'cohere',
    label: 'Cohere',
    description: 'Cohere models for generation, reranking, and embeddings.',
    icon: cohereLogo,
    required_config_fields: [
      { key: 'model_name', display_label: 'Model', description: 'Model identifier to use for this provider.' },
      { key: 'api_key', display_label: 'API Key', description: 'Cohere API key.', field_type: 'password' }
    ],
    optional_config_fields: [
      { key: 'base_url', display_label: 'Base URL', description: 'Optional regional or proxy API base URL.', field_type: 'url' }
    ],
    supported_model_types: ['completion', 'embedding'],
    supports_model_listing: false
  },
  {
    key: 'grok',
    label: 'Grok',
    description: 'xAI Grok models for completion workloads.',
    icon: grokLogo,
    required_config_fields: [
      { key: 'model_name', display_label: 'Model', description: 'Model identifier to use for this provider.' },
      { key: 'api_key', display_label: 'API Key', description: 'xAI API key.', field_type: 'password' }
    ],
    optional_config_fields: [
      { key: 'base_url', display_label: 'Base URL', description: 'Optional xAI-compatible API base URL.', field_type: 'url' }
    ],
    supported_model_types: ['completion'],
    supports_model_listing: true
  },
  {
    key: 'mistral',
    label: 'Mistral',
    description: 'Mistral-hosted models for completions and embeddings.',
    icon: mistralLogo,
    required_config_fields: [
      { key: 'model_name', display_label: 'Model', description: 'Model identifier to use for this provider.' },
      { key: 'api_key', display_label: 'API Key', description: 'Mistral API key.', field_type: 'password' }
    ],
    optional_config_fields: [
      { key: 'base_url', display_label: 'Base URL', description: 'Optional Mistral-compatible API base URL.', field_type: 'url' }
    ],
    supported_model_types: ['completion', 'embedding'],
    supports_model_listing: false
  }
];

export function providersForType(type: 'completion' | 'embedding') {
  return providerCatalogue.filter((provider) => provider.supported_model_types.includes(type));
}

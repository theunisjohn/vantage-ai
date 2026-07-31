import anthropicIcon from '$lib/assets/llmprovider/anthropic.png';
import azureOpenaiIcon from '$lib/assets/llmprovider/azure_openai.png';
import cohereIcon from '$lib/assets/llmprovider/cohere.png';
import deepseekIcon from '$lib/assets/llmprovider/deepseek.png';
import geminiIcon from '$lib/assets/llmprovider/gemini.png';
import grokIcon from '$lib/assets/llmprovider/grok.png';
import huggingfaceIcon from '$lib/assets/llmprovider/huggingface.png';
import mistralIcon from '$lib/assets/llmprovider/mistral.png';
import ollamaIcon from '$lib/assets/llmprovider/ollama.png';
import openaiIcon from '$lib/assets/llmprovider/openai.png';
import localIcon from '$lib/assets/vantage_logo2.png';
import type { LlmProviderCatalogueEntry } from '$lib/types/llmprovider';

const byBasename: Record<string, string> = {
  'anthropic.png': anthropicIcon,
  'azure_openai.png': azureOpenaiIcon,
  'cohere.png': cohereIcon,
  'deepseek.png': deepseekIcon,
  'gemini.png': geminiIcon,
  'grok.png': grokIcon,
  'huggingface.png': huggingfaceIcon,
  'mistral.png': mistralIcon,
  'ollama.png': ollamaIcon,
  'openai.png': openaiIcon,
  'local.png': localIcon
};

const byKey: Record<string, string> = {
  anthropic: anthropicIcon,
  azure_openai: azureOpenaiIcon,
  cohere: cohereIcon,
  deepseek: deepseekIcon,
  gemini: geminiIcon,
  grok: grokIcon,
  huggingface: huggingfaceIcon,
  mistral: mistralIcon,
  ollama: ollamaIcon,
  openai: openaiIcon,
  local: localIcon
};

export function resolveLlmProviderIcon(
  entry: LlmProviderCatalogueEntry | undefined | null
): string | null {
  if (!entry) return null;
  if (entry.icon) {
    const basename = entry.icon.split('/').pop() ?? '';
    if (byBasename[basename]) return byBasename[basename];
  }
  return byKey[entry.key] ?? null;
}

export function resolveLlmProviderIconByKey(
  providerKey: string,
  catalogue: LlmProviderCatalogueEntry[]
): string | null {
  return resolveLlmProviderIcon(catalogue.find((entry) => entry.key === providerKey));
}

/** Lookup a brand icon directly from a provider key, no catalogue needed. */
export function lookupLlmProviderIcon(providerKey: string | null | undefined): string | null {
  if (!providerKey) return null;
  return byKey[providerKey] ?? null;
}

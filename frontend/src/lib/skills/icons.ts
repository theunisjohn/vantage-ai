import memoryIcon from '$lib/assets/skillsicons/memory.png';
import sqlIcon from '$lib/assets/skillsicons/sql.png';
import mcpIcon from '$lib/assets/skillsicons/mcp.png';
import webIcon from '$lib/assets/skillsicons/web.png';
import type { SkillRegistryEntry } from '$lib/types/skill';

const byBasename: Record<string, string> = {
  'memory.png': memoryIcon,
  'sql.png': sqlIcon,
  'mcp.png': mcpIcon,
  'web.png': webIcon
};

const byKey: Record<string, string> = {
  memory: memoryIcon,
  sql: sqlIcon,
  mcp: mcpIcon,
  web: webIcon
};

export function resolveSkillIcon(
  entry: SkillRegistryEntry | undefined | null
): string | null {
  if (!entry) return null;
  if (entry.icon) {
    const basename = entry.icon.split('/').pop() ?? '';
    if (byBasename[basename]) return byBasename[basename];
  }
  return byKey[entry.key] ?? null;
}

export function resolveSkillIconByIdentifier(
  identifier: string,
  registry: SkillRegistryEntry[]
): string | null {
  return resolveSkillIcon(registry.find((entry) => entry.key === identifier));
}

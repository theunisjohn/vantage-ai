/**
 * Supported data-type (file type) metadata for the data sources overview.
 *
 * The list is derived from the connector catalogue's
 * `data_source.supported_file_types`, de-duplicated across connectors, so it
 * auto-updates if the registry changes. Each type gets a small inline SVG file
 * icon (no image assets, no deps) coloured per family, plus a readable label.
 */

import type { DataConnectorCatalogueEntry } from '$lib/types/dataconnector';

type FileTypeMeta = { label: string; color: string };

// Known types get a friendly label + accent colour; unknown types fall back to
// an uppercased extension and a neutral grey.
const META: Record<string, FileTypeMeta> = {
  pdf: { label: 'PDF', color: '#d93025' },
  docx: { label: 'DOCX', color: '#2b579a' },
  xlsx: { label: 'XLSX', color: '#1d6f42' },
  csv: { label: 'CSV', color: '#1d6f42' },
  parquet: { label: 'Parquet', color: '#7a4dbd' },
  txt: { label: 'TXT', color: '#5f6368' },
  md: { label: 'Markdown', color: '#3b6fb6' },
  html: { label: 'HTML', color: '#e06c2b' }
};

export type SupportedFileType = {
  key: string;
  label: string;
  /** Inline SVG markup for the icon. Static + in-repo, safe for {@html}. */
  icon: string;
};

function metaFor(key: string): FileTypeMeta {
  return META[key] ?? { label: key.toUpperCase(), color: 'var(--color-text-secondary)' };
}

/** A document-shaped SVG with a folded corner and the extension on a coloured
 *  tab, so each file type reads at a glance without external assets. */
function fileIcon(label: string, color: string): string {
  // Keep the tab text short so it fits inside the document body.
  const tab = label.length > 4 ? label.slice(0, 4) : label;
  return `<svg viewBox="0 0 24 24" width="24" height="24" role="img" aria-hidden="true">
    <path d="M6 2h8l4 4v15a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V3a1 1 0 0 1 1-1Z"
      fill="var(--color-surface)" stroke="${color}" stroke-width="1.4" stroke-linejoin="round"/>
    <path d="M14 2v4h4" fill="none" stroke="${color}" stroke-width="1.4" stroke-linejoin="round"/>
    <rect x="4.5" y="12.5" width="15" height="7" rx="1.5" fill="${color}"/>
    <text x="12" y="17.4" text-anchor="middle" font-size="5.2" font-weight="700"
      fill="#fff" font-family="var(--font-mono, monospace)">${tab}</text>
  </svg>`;
}

/** De-duplicated, sorted list of supported file types across the catalogue. */
export function supportedFileTypes(
  catalogue: DataConnectorCatalogueEntry[]
): SupportedFileType[] {
  const keys = new Set<string>();
  for (const entry of catalogue) {
    for (const t of entry.data_source?.supported_file_types ?? []) {
      if (t) keys.add(t.toLowerCase());
    }
  }
  return Array.from(keys)
    .sort((a, b) => a.localeCompare(b))
    .map((key) => {
      const m = metaFor(key);
      return { key, label: m.label, icon: fileIcon(m.label, m.color) };
    });
}

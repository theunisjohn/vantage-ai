// Typed access to the documentation outline. The content itself lives in
// `chapters.json` — a single source of truth shared with the standalone HTML
// export (see scripts/build-docs.mjs), so the in-app modal and the generated
// docs/html site never drift.
import raw from './chapters.json';

/** A screenshot slot. `id` is the stable image name — the author drops
 *  `imgs/<id>.png` in beside this file and the shot renders; until then it
 *  falls back to a placeholder frame. `caption` sits under the image, `alt`
 *  describes it for screen readers. */
export type DocScreenshot = {
  id: string;
  caption: string;
  alt?: string;
};

export type DocSection = {
  id: string;
  title: string;
  summary: string;
  /** Narrative paragraphs shown after the summary, before the points list. */
  body?: string[];
  points: string[];
  /** Named screenshot placeholders rendered at the end of the section. */
  screenshots?: DocScreenshot[];
  /** App `activeId`s (nav ids) that should deep-link to this section. */
  activeIds?: string[];
};

export type DocChapter = {
  id: string;
  title: string;
  group: string;
  summary: string;
  sections: DocSection[];
  /** `"complete"` suppresses the "this chapter is an outline" note. */
  status?: 'outline' | 'complete';
  /** App `activeId`s (nav ids) that should deep-link to this chapter. */
  activeIds?: string[];
};

export type DocsData = {
  title: string;
  tagline: string;
  groups: string[];
  chapters: DocChapter[];
};

export const docs = raw as DocsData;
export const chapters = docs.chapters;

// Screenshots are bundled as assets rather than served from `static/`, so Vite
// resolves them to hashed URLs that are correct under any base path — and the
// glob doubles as the existence check: an id with no matching file simply is
// not in the map, and the modal renders its placeholder frame instead.
const screenshotUrls = import.meta.glob('./imgs/*.png', {
  eager: true,
  query: '?url',
  import: 'default'
}) as Record<string, string>;

/** Resolve a screenshot id to its bundled URL, or null when no asset exists. */
export function screenshotUrl(id: string): string | null {
  return screenshotUrls[`./imgs/${id}.png`] ?? null;
}

/** A resolved deep-link target: which chapter to open and, optionally, which
 *  section to scroll to. */
export type DocTarget = { chapterId: string; sectionId?: string };

// Precompute activeId -> target. Section mappings win over chapter mappings
// when both exist, so e.g. `datasources` lands on its section rather than the
// parent "Knowledge" chapter top.
const targetByActiveId = new Map<string, DocTarget>();
for (const chapter of chapters) {
  for (const activeId of chapter.activeIds ?? []) {
    if (!targetByActiveId.has(activeId)) targetByActiveId.set(activeId, { chapterId: chapter.id });
  }
  for (const section of chapter.sections) {
    for (const activeId of section.activeIds ?? []) {
      targetByActiveId.set(activeId, { chapterId: chapter.id, sectionId: section.id });
    }
  }
}

/** Map an app `activeId` (the value ConsoleShell passes for the active page) to
 *  the doc chapter/section it documents, or null if nothing matches. */
export function resolveActiveId(activeId: string | undefined | null): DocTarget | null {
  if (!activeId) return null;
  return targetByActiveId.get(activeId) ?? null;
}

export type DocSearchHit = {
  chapterId: string;
  chapterTitle: string;
  sectionId: string;
  sectionTitle: string;
  summary: string;
};

// Flat, lowercased haystack per section for cheap substring search.
type IndexedSection = DocSearchHit & { haystack: string };
const searchIndex: IndexedSection[] = chapters.flatMap((chapter) =>
  chapter.sections.map((section) => ({
    chapterId: chapter.id,
    chapterTitle: chapter.title,
    sectionId: section.id,
    sectionTitle: section.title,
    summary: section.summary,
    haystack: [
      chapter.title,
      chapter.summary,
      section.title,
      section.summary,
      ...(section.body ?? []),
      ...section.points
    ]
      .join(' \n ')
      .toLowerCase()
  }))
);

/** Case-insensitive substring search across chapter and section text. Returns
 *  matching sections; an empty/blank query returns []. */
export function searchDocs(query: string): DocSearchHit[] {
  const q = query.trim().toLowerCase();
  if (!q) return [];
  // Every whitespace-separated term must appear somewhere in the section.
  const terms = q.split(/\s+/);
  return searchIndex
    .filter((s) => terms.every((t) => s.haystack.includes(t)))
    .map(({ haystack: _haystack, ...hit }) => hit);
}

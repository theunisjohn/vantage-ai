#!/usr/bin/env node
// Generate the standalone HTML documentation in docs/html/ from the single
// source of truth shared with the in-app docs modal:
// frontend/src/lib/docs/chapters.json.
//
// Usage:  node scripts/build-docs.mjs
//
// Output: docs/html/index.html  — a page with inline CSS + JS, a table of
// contents, client-side search, and anchored chapters/sections, plus
// docs/html/imgs/ — the screenshots copied from the frontend, so the folder
// travels as a unit. Open it directly in a browser or host it as-is.
import { readFile, writeFile, mkdir, readdir, copyFile, rm } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const here = dirname(fileURLToPath(import.meta.url));
const repoRoot = join(here, '..');
const SRC = join(repoRoot, 'frontend/src/lib/docs/chapters.json');
// Screenshots live with the app (Vite bundles them for the in-app modal); the
// standalone site gets a copy so both render the same shots.
const IMG_SRC_DIR = join(repoRoot, 'frontend/src/lib/docs/imgs');
const OUT_DIR = join(repoRoot, 'docs/html');
const OUT_FILE = join(OUT_DIR, 'index.html');
const IMG_OUT_DIR = join(OUT_DIR, 'imgs');

/** Screenshot ids that have an actual asset; the rest render as placeholders. */
let availableShots = new Set();

const esc = (s) =>
  String(s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');

const chapterAnchor = (c) => `chapter-${c.id}`;
const sectionAnchor = (c, s) => `sec-${c.id}-${s.id}`;

function renderToc(docs) {
  const byGroup = docs.groups
    .map((group) => ({
      group,
      items: docs.chapters.filter((c) => c.group === group)
    }))
    .filter((g) => g.items.length > 0);

  return byGroup
    .map(
      ({ group, items }) => `
        <div class="toc-group">
          <div class="toc-divider">${esc(group)}</div>
          ${items
            .map(
              (c) => `
            <a class="toc-chapter" href="#${chapterAnchor(c)}" data-search="${esc(
                (c.title + ' ' + c.summary).toLowerCase()
              )}">${esc(c.title)}</a>`
            )
            .join('')}
        </div>`
    )
    .join('');
}

function renderContent(docs) {
  return docs.chapters
    .map(
      (c) => `
      <article class="chapter" id="${chapterAnchor(c)}">
        <span class="eyebrow">${esc(c.group)}</span>
        <h2>${esc(c.title)}</h2>
        <p class="summary">${esc(c.summary)}</p>
        ${c.sections
          .map(
            (s) => `
          <section class="doc-section" id="${sectionAnchor(c, s)}" data-search="${esc(
              [c.title, s.title, s.summary, ...(s.body || []), ...(s.points || [])]
                .join(' ')
                .toLowerCase()
            )}">
            <h3>${esc(s.title)}</h3>
            <p class="section-summary">${esc(s.summary)}</p>
            ${(s.body || []).map((p) => `<p class="section-body">${esc(p)}</p>`).join('')}
            <ul>
              ${(s.points || []).map((p) => `<li>${esc(p)}</li>`).join('')}
            </ul>
            ${(s.screenshots || [])
              .map(
                (shot) => `
            <figure class="doc-shot">
              ${
                availableShots.has(shot.id)
                  ? `<img class="doc-shot-img" src="imgs/${esc(shot.id)}.png" loading="lazy"
                alt="${esc(shot.alt || shot.caption)}" />`
                  : `<div class="doc-shot-frame">
                <div class="doc-shot-inner">
                  <svg width="26" height="26" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                    <rect x="3" y="5" width="18" height="14" rx="2.5" stroke="currentColor" stroke-width="1.5" />
                    <circle cx="8.5" cy="10" r="1.6" fill="currentColor" />
                    <path d="m4 17 5-5 4 3 2-2 4 4" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" />
                  </svg>
                  <span class="doc-shot-label">Screenshot placeholder</span>
                  <code class="doc-shot-name">${esc(shot.id)}</code>
                </div>
              </div>`
              }
              <figcaption>${esc(shot.caption)}</figcaption>
            </figure>`
              )
              .join('')}
          </section>`
          )
          .join('')}
        ${
          c.status === 'complete'
            ? ''
            : '<p class="outline-note">This chapter is an outline — content will be expanded over time.</p>'
        }
      </article>`
    )
    .join('');
}

function renderPage(docs) {
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>${esc(docs.title)}</title>
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet" />
<style>
  /* Vantage light (default) — mirrors the app theme contract. */
  :root {
    --bg: #ffffff; --surface: #f5f5f4; --surface-hover: #ececea; --border: rgb(204, 205, 224);
    --text: #0f0f0f; --muted: #6f6f6b; --accent: #d15247; --accent-soft: #fbe9dd;
    --focus: rgba(229, 90, 31, 0.3);
    --mono: "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace;
  }
  /* Vantage dark — the console look: mint accent on near-black blue-grey. */
  @media (prefers-color-scheme: dark) {
    :root {
      --bg: #13161c; --surface: #171b22; --surface-hover: #1c212a; --border: #252b35;
      --text: #e6e9ef; --muted: #8b94a3; --accent: #5eead4; --accent-soft: #123b36;
      --focus: rgba(94, 234, 212, 0.4);
    }
  }
  * { box-sizing: border-box; }
  html { scroll-behavior: smooth; }
  body {
    margin: 0; background: var(--bg); color: var(--text);
    font-family: "Inter", system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    line-height: 1.5; -webkit-font-smoothing: antialiased; text-rendering: optimizeLegibility;
  }
  .layout { display: grid; grid-template-columns: 300px minmax(0, 1fr); min-height: 100vh; }
  .sidebar {
    position: sticky; top: 0; align-self: start; height: 100vh; overflow-y: auto;
    border-right: 1px solid var(--border); background: var(--surface); padding: 24px 14px;
    scrollbar-width: thin; scrollbar-color: var(--border) transparent;
  }
  .brand { padding: 0 12px 16px; }
  .brand h1 { margin: 0; font-size: 19px; font-weight: 700; letter-spacing: -0.01em; }
  .brand p { margin: 5px 0 0; font-size: 12.5px; color: var(--muted); }
  .search { display: flex; align-items: center; gap: 8px; margin: 14px 4px 18px; padding: 0 12px;
    border: 1px solid var(--border); border-radius: 8px; background: var(--bg);
    transition: border-color .18s ease, box-shadow .18s ease; }
  .search:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--focus); }
  .search input { flex: 1; border: none; background: transparent; color: var(--text);
    padding: 10px 0; font: inherit; font-size: 13px; outline: none; }
  .toc-group { margin-bottom: 16px; }
  .toc-divider { padding: 10px 12px 6px; font-size: 10.5px; font-weight: 700; letter-spacing: .1em;
    text-transform: uppercase; color: var(--muted); }
  .toc-chapter { position: relative; display: block; padding: 8px 12px; border-radius: 8px; text-decoration: none;
    color: var(--muted); font-size: 13px; transition: background .16s ease, color .16s ease; }
  .toc-chapter:hover { background: var(--surface-hover); color: var(--text); }
  .toc-chapter.active { background: var(--accent-soft); color: var(--text); font-weight: 600; }
  .toc-chapter.active::before { content: ""; position: absolute; left: 3px; top: 50%;
    transform: translateY(-50%); width: 3px; height: 16px; border-radius: 999px; background: var(--accent); }
  .toc-chapter:focus-visible { outline: none; box-shadow: 0 0 0 2px var(--focus); }
  .no-results { padding: 12px 12px; font-size: 12px; color: var(--muted); display: none; }
  .content { padding: 56px 64px; max-width: 900px; }
  .chapter { padding-bottom: 48px; margin-bottom: 48px; border-bottom: 1px solid var(--border); scroll-margin-top: 24px; }
  .chapter:last-child { border-bottom: none; }
  .eyebrow { display: inline-block; padding: 4px 10px; border-radius: 999px; background: var(--accent-soft);
    font-size: 10.5px; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; color: var(--accent); }
  .chapter h2 { margin: 14px 0 10px; font-size: 32px; line-height: 1.12; font-weight: 700; letter-spacing: -0.02em; }
  .summary { margin: 0; color: var(--muted); font-size: 16px; line-height: 1.55; }
  .doc-section { padding-top: 32px; margin-top: 32px; border-top: 1px solid var(--border); scroll-margin-top: 24px; }
  .doc-section h3 { margin: 0 0 6px; font-size: 20px; font-weight: 600; letter-spacing: -0.01em; }
  .section-summary { margin: 0 0 16px; color: var(--muted); font-size: 14px; line-height: 1.5; }
  .section-body { margin: 0 0 12px; font-size: 15px; line-height: 1.7; }
  .doc-section ul { margin: 16px 0 0; padding: 0; list-style: none; display: grid; gap: 10px; }
  .doc-section li { position: relative; padding-left: 22px; font-size: 14.5px; line-height: 1.6; }
  .doc-section li::before { content: ""; position: absolute; left: 4px; top: 9px; width: 6px; height: 6px;
    border-radius: 50%; background: var(--accent); }
  .doc-shot { margin: 20px 0 0; }
  .doc-shot-frame { display: grid; place-items: center; min-height: 200px; padding: 24px;
    border: 1.5px dashed color-mix(in srgb, var(--border) 80%, var(--muted)); border-radius: 12px;
    background:
      repeating-linear-gradient(-45deg, transparent, transparent 9px,
        color-mix(in srgb, var(--surface) 60%, transparent) 9px,
        color-mix(in srgb, var(--surface) 60%, transparent) 18px),
      var(--surface);
    color: var(--muted); transition: border-color .2s ease, color .2s ease; }
  .doc-shot-frame:hover { border-color: var(--accent); color: var(--accent); }
  .doc-shot-inner { display: grid; justify-items: center; gap: 8px; text-align: center; }
  .doc-shot-label { font-size: 11px; font-weight: 600; letter-spacing: .06em; text-transform: uppercase; }
  .doc-shot-name { padding: 3px 10px; border-radius: 999px; background: var(--bg); border: 1px solid var(--border);
    font-family: var(--mono); font-size: 12px; color: var(--text); }
  .doc-shot-img { display: block; width: 100%; height: auto; border: 1px solid var(--border);
    border-radius: 12px; background: var(--surface); }
  .doc-shot figcaption { margin-top: 10px; font-size: 13px; line-height: 1.5; color: var(--muted); }
  .outline-note { margin-top: 32px; padding: 16px 20px; border: 1px solid var(--border); border-radius: 8px;
    background: var(--surface); font-size: 12.5px; font-style: italic; color: var(--muted); }
  mark { background: color-mix(in srgb, var(--accent) 28%, transparent); color: inherit; border-radius: 3px; padding: 0 2px; }
  @media (prefers-reduced-motion: reduce) { html { scroll-behavior: auto; } }
  @media (max-width: 760px) {
    .layout { grid-template-columns: 1fr; }
    .sidebar { position: static; height: auto; border-right: none; border-bottom: 1px solid var(--border); }
    .content { padding: 28px 20px; }
    .chapter h2 { font-size: 26px; }
  }
</style>
</head>
<body>
  <div class="layout">
    <aside class="sidebar">
      <div class="brand">
        <h1>${esc(docs.title)}</h1>
        <p>${esc(docs.tagline)}</p>
      </div>
      <div class="search">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <circle cx="11" cy="11" r="6.5" stroke="currentColor" stroke-width="1.6" style="color:var(--muted)" />
          <path d="m16 16 4 4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" style="color:var(--muted)" />
        </svg>
        <input id="q" type="search" placeholder="Search documentation…" aria-label="Search documentation" />
      </div>
      <nav id="toc" aria-label="Contents">${renderToc(docs)}</nav>
      <p class="no-results" id="noResults">No matches.</p>
    </aside>
    <main class="content" id="content">${renderContent(docs)}</main>
  </div>

<script>
  (function () {
    var q = document.getElementById('q');
    var toc = document.getElementById('toc');
    var noResults = document.getElementById('noResults');
    var chapters = Array.prototype.slice.call(document.querySelectorAll('.chapter'));
    var sections = Array.prototype.slice.call(document.querySelectorAll('.doc-section'));
    var tocLinks = Array.prototype.slice.call(document.querySelectorAll('.toc-chapter'));

    function clearMarks(root) {
      root.querySelectorAll('mark').forEach(function (m) {
        var t = document.createTextNode(m.textContent);
        m.parentNode.replaceChild(t, m);
        t.parentNode.normalize();
      });
    }

    function filter() {
      var term = q.value.trim().toLowerCase();
      var terms = term ? term.split(/\\s+/) : [];
      var anyChapter = false;

      sections.forEach(function (sec) {
        var hay = sec.getAttribute('data-search') || '';
        var match = terms.every(function (t) { return hay.indexOf(t) !== -1; });
        sec.style.display = match ? '' : 'none';
      });

      chapters.forEach(function (ch) {
        var visible = ch.querySelectorAll('.doc-section:not([style*="display: none"])').length > 0;
        var shown = !term || visible;
        ch.style.display = shown ? '' : 'none';
        if (shown && term) anyChapter = true;
      });

      tocLinks.forEach(function (a) {
        var hay = a.getAttribute('data-search') || '';
        var selfMatch = terms.every(function (t) { return hay.indexOf(t) !== -1; });
        var target = document.getElementById(a.getAttribute('href').slice(1));
        var targetShown = target && target.style.display !== 'none';
        a.style.display = (!term || selfMatch || targetShown) ? '' : 'none';
      });

      noResults.style.display = term && !anyChapter ? 'block' : 'none';
    }

    q.addEventListener('input', filter);

    // Scroll-spy: highlight the TOC entry for the chapter currently in view.
    var linkById = {};
    tocLinks.forEach(function (a) { linkById[a.getAttribute('href').slice(1)] = a; });
    if ('IntersectionObserver' in window) {
      var visible = {};
      var spy = new IntersectionObserver(function (entries) {
        entries.forEach(function (e) { visible[e.target.id] = e.isIntersecting; });
        var current = chapters.filter(function (c) { return visible[c.id]; })[0];
        tocLinks.forEach(function (a) { a.classList.remove('active'); });
        if (current && linkById[current.id]) linkById[current.id].classList.add('active');
      }, { rootMargin: '-20% 0px -70% 0px' });
      chapters.forEach(function (c) { spy.observe(c); });
    }
  })();
</script>
</body>
</html>
`;
}

/** Mirror the frontend's screenshots into docs/html/imgs/, replacing whatever
 *  was there, and report which ids now have an asset. */
async function copyScreenshots() {
  let files = [];
  try {
    files = (await readdir(IMG_SRC_DIR)).filter((f) => f.endsWith('.png'));
  } catch (err) {
    if (err.code !== 'ENOENT') throw err;
    return new Set();
  }
  await rm(IMG_OUT_DIR, { recursive: true, force: true });
  await mkdir(IMG_OUT_DIR, { recursive: true });
  for (const file of files) {
    await copyFile(join(IMG_SRC_DIR, file), join(IMG_OUT_DIR, file));
  }
  return new Set(files.map((f) => f.slice(0, -'.png'.length)));
}

async function main() {
  const docs = JSON.parse(await readFile(SRC, 'utf8'));
  await mkdir(OUT_DIR, { recursive: true });
  availableShots = await copyScreenshots();
  await writeFile(OUT_FILE, renderPage(docs), 'utf8');
  const sectionCount = docs.chapters.reduce((n, c) => n + c.sections.length, 0);
  console.log(
    `Wrote ${OUT_FILE} — ${docs.chapters.length} chapters, ${sectionCount} sections, ` +
      `${availableShots.size} screenshots.`
  );
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});

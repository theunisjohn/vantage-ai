/**
 * Tiny, dependency-free Markdown to HTML renderer for chat bubbles.
 *
 * Security model: the input (assistant text) can be influenced by retrieved
 * documents, so it is treated as untrusted. We **escape all HTML first**, then
 * layer on a conservative Markdown subset by emitting only a fixed set of safe
 * tags. No raw HTML from the source is ever passed through, and the only
 * attribute we generate is `href` on links (restricted to http(s)/mailto). The
 * result is safe to use with Svelte's `{@html}`.
 *
 * Supported: headings (#..######), bold, italic, inline `code`, fenced code
 * blocks, unordered/ordered lists, blockquotes, links, paragraphs, line breaks.
 *
 * One deliberate deviation from Markdown: a *loose* ordered list (items
 * separated by blank lines) renders as bullets rather than numbers. See
 * `looseOrderedItems` for why.
 */

function escapeHtml(s: string): string {
  return s
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

/** Inline formatting applied to already-HTML-escaped text. */
function renderInline(escaped: string): string {
  let out = escaped;

  // Emit code spans and links into a placeholder list FIRST so the emphasis
  // rules below cannot reach inside the generated HTML (e.g. the `_` in
  // `target="_blank"` must not become an <em>). The sentinel is a private-use
  // char that cannot appear in HTML-escaped input.
  const tokens: string[] = [];
  const SENTINEL = '';
  const stash = (html: string): string => {
    tokens.push(html);
    return `${SENTINEL}${tokens.length - 1}${SENTINEL}`;
  };

  // Inline code.
  out = out.replace(/`([^`]+)`/g, (_m, code) => stash(`<code>${code}</code>`));

  // Links: [text](url). Only http(s)/mailto schemes are allowed; the link text
  // keeps inline formatting via a recursive pass.
  out = out.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_m, text, url) => {
    const safe = /^(https?:\/\/|mailto:)/i.test(url) ? url : '#';
    return stash(
      `<a href="${safe}" target="_blank" rel="noopener noreferrer nofollow">${renderInline(text)}</a>`,
    );
  });

  // Bold then italic. Bold uses ** or __; italic uses single * or _.
  out = out.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  out = out.replace(/__([^_]+)__/g, '<strong>$1</strong>');
  out = out.replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>');
  out = out.replace(/(^|[^_])_([^_\n]+)_/g, '$1<em>$2</em>');

  // Restore protected tokens.
  out = out.replace(
    new RegExp(`${SENTINEL}(\\d+)${SENTINEL}`, 'g'),
    (_m, i) => tokens[Number(i)],
  );

  return out;
}

const ORDERED_ITEM = /^\d+[.)]\s+/;

/**
 * Collect the line indices of ordered-list items that belong to a *loose* list
 * — one whose items are separated by blank lines.
 *
 * Assistant answers very often come back in that shape, and the numbering there
 * is noise: the items are separate blocks of prose, not a sequence. Those items
 * are rendered as bullets instead. A tight ordered list (no blank lines between
 * items) keeps its numbering.
 *
 * A run extends across blank lines and indented continuation lines; any other
 * non-item line ends it.
 */
function looseOrderedItems(lines: string[]): Set<number> {
  const loose = new Set<number>();

  for (let i = 0; i < lines.length; i++) {
    if (!ORDERED_ITEM.test(lines[i])) continue;

    const run = [i];
    let isLoose = false;
    let blank = false;
    let j = i + 1;
    for (; j < lines.length; j++) {
      const line = lines[j];
      if (line.trim() === '') {
        blank = true;
        continue;
      }
      if (ORDERED_ITEM.test(line)) {
        // A blank line since the previous item means the list is loose.
        if (blank) isLoose = true;
        blank = false;
        run.push(j);
        continue;
      }
      // Indented text continues the item above it; anything else ends the run.
      if (/^\s+\S/.test(line)) continue;
      break;
    }

    if (isLoose) for (const k of run) loose.add(k);
    i = j - 1;
  }

  return loose;
}

/**
 * Render a Markdown string to sanitized HTML. Safe for `{@html}`.
 */
export function renderMarkdown(src: string | null | undefined): string {
  if (!src) return '';

  // Pull fenced code blocks out first so their contents are escaped verbatim
  // and never interpreted as markdown.
  const blocks: string[] = [];
  const text = src.replace(/```[ \t]*([\w-]*)\n?([\s\S]*?)```/g, (_m, _lang, body) => {
    blocks.push(`<pre><code>${escapeHtml(body.replace(/\n$/, ''))}</code></pre>`);
    return ` BLOCK${blocks.length - 1} `;
  });

  const lines = text.split(/\r?\n/);
  const loose = looseOrderedItems(lines);
  const html: string[] = [];
  let para: string[] = [];
  let listType: 'ul' | 'ol' | null = null;

  const flushPara = () => {
    if (para.length) {
      html.push(`<p>${renderInline(escapeHtml(para.join(' ')))}</p>`);
      para = [];
    }
  };
  const closeList = () => {
    if (listType) {
      html.push(`</${listType}>`);
      listType = null;
    }
  };

  for (let index = 0; index < lines.length; index++) {
    const line = lines[index].trimEnd();

    // Restore a code block placeholder that occupies its own line.
    const blockMatch = line.match(/^ BLOCK(\d+) $/);
    if (blockMatch) {
      flushPara();
      closeList();
      html.push(blocks[Number(blockMatch[1])]);
      continue;
    }

    if (line.trim() === '') {
      flushPara();
      // An open list stays open: a blank line between items makes the list
      // loose, not two lists (which would restart ordered numbering at 1).
      // Every non-list branch below closes it.
      continue;
    }

    // Headings
    const heading = line.match(/^(#{1,6})\s+(.*)$/);
    if (heading) {
      flushPara();
      closeList();
      const level = heading[1].length;
      html.push(`<h${level}>${renderInline(escapeHtml(heading[2]))}</h${level}>`);
      continue;
    }

    // Blockquote
    const quote = line.match(/^>\s?(.*)$/);
    if (quote) {
      flushPara();
      closeList();
      html.push(`<blockquote>${renderInline(escapeHtml(quote[1]))}</blockquote>`);
      continue;
    }

    // Unordered list item
    const ul = line.match(/^[-*+]\s+(.*)$/);
    if (ul) {
      flushPara();
      if (listType !== 'ul') {
        closeList();
        html.push('<ul>');
        listType = 'ul';
      }
      html.push(`<li>${renderInline(escapeHtml(ul[1]))}</li>`);
      continue;
    }

    // Ordered list item. Loose lists drop their numbering and use bullets.
    const ol = line.match(/^\d+[.)]\s+(.*)$/);
    if (ol) {
      flushPara();
      const tag = loose.has(index) ? 'ul' : 'ol';
      if (listType !== tag) {
        closeList();
        html.push(`<${tag}>`);
        listType = tag;
      }
      html.push(`<li>${renderInline(escapeHtml(ol[1]))}</li>`);
      continue;
    }

    // Plain text: accumulate into the current paragraph.
    closeList();
    para.push(line.trim());
  }

  flushPara();
  closeList();

  return html.join('\n');
}

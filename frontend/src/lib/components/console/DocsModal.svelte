<script lang="ts">
  import { tick } from 'svelte';
  import {
    docs,
    chapters,
    resolveActiveId,
    screenshotUrl,
    searchDocs,
    type DocChapter
  } from '$lib/docs';

  type Props = {
    open: boolean;
    onClose: () => void;
    /** The active page's nav id, used to deep-link into the matching chapter. */
    activeId?: string;
  };

  let { open, onClose, activeId }: Props = $props();

  let dialogEl: HTMLDivElement | undefined = $state();
  let searchEl: HTMLInputElement | undefined = $state();
  let contentEl: HTMLDivElement | undefined = $state();

  let query = $state('');
  let selectedChapterId = $state(chapters[0]?.id ?? '');

  const selectedChapter = $derived<DocChapter | undefined>(
    chapters.find((c) => c.id === selectedChapterId)
  );
  const results = $derived(searchDocs(query));

  // Group chapters under their divider for the table of contents, preserving
  // the order declared in chapters.json.
  const toc = $derived(
    docs.groups
      .map((group) => ({ group, items: chapters.filter((c) => c.group === group) }))
      .filter((g) => g.items.length > 0)
  );

  async function goTo(chapterId: string, sectionId?: string) {
    selectedChapterId = chapterId;
    await tick();
    if (!contentEl) return;
    const anchor = sectionId
      ? contentEl.querySelector<HTMLElement>(`#doc-sec-${cssEscape(sectionId)}`)
      : contentEl;
    if (sectionId && anchor) {
      anchor.scrollIntoView({ block: 'start' });
    } else {
      contentEl.scrollTop = 0;
    }
  }

  // Section ids are simple slugs, but guard against anything odd.
  function cssEscape(value: string): string {
    return typeof CSS !== 'undefined' && CSS.escape ? CSS.escape(value) : value;
  }

  function handleBackdropClick(event: MouseEvent) {
    if (event.target === event.currentTarget) onClose();
  }

  function handleKeydown(event: KeyboardEvent) {
    if (event.key === 'Escape') onClose();
  }

  // On open, jump to the chapter/section that documents the active page (if
  // any), otherwise land on the first chapter. Focus the search box.
  $effect(() => {
    if (!open) return;
    document.addEventListener('keydown', handleKeydown);
    const target = resolveActiveId(activeId);
    query = '';
    void goTo(target?.chapterId ?? chapters[0]?.id ?? '', target?.sectionId);
    dialogEl?.focus();
    // Focus search after the dialog has mounted/laid out.
    void tick().then(() => searchEl?.focus());
    return () => document.removeEventListener('keydown', handleKeydown);
  });
</script>

{#if open}
  <div
    class="backdrop"
    role="presentation"
    onclick={handleBackdropClick}
    onkeydown={(e) => {
      if (e.key === 'Escape') onClose();
    }}
  >
    <div
      class="modal"
      role="dialog"
      aria-modal="true"
      aria-labelledby="docs-modal-title"
      tabindex="-1"
      bind:this={dialogEl}
    >
      <header class="modal-header">
        <div class="header-titles">
          <h2 id="docs-modal-title">{docs.title}</h2>
          <span class="tagline">{docs.tagline}</span>
        </div>
        <button class="close-button" type="button" aria-label="Close" onclick={onClose}>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <path
              d="M6 6l12 12M18 6 6 18"
              stroke="currentColor"
              stroke-width="1.5"
              stroke-linecap="round"
            />
          </svg>
        </button>
      </header>

      <div class="body">
        <aside class="sidebar">
          <div class="search">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <circle cx="11" cy="11" r="6.5" stroke="currentColor" stroke-width="1.6" />
              <path d="m16 16 4 4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" />
            </svg>
            <input
              bind:this={searchEl}
              bind:value={query}
              type="search"
              placeholder="Search documentation…"
              aria-label="Search documentation"
            />
          </div>

          <nav class="toc" aria-label="Documentation contents">
            {#if query.trim()}
              {#if results.length === 0}
                <p class="no-results">No matches for “{query}”.</p>
              {:else}
                <p class="results-count">
                  {results.length} result{results.length === 1 ? '' : 's'}
                </p>
                {#each results as hit (hit.chapterId + '/' + hit.sectionId)}
                  <button
                    class="toc-result"
                    type="button"
                    onclick={() => goTo(hit.chapterId, hit.sectionId)}
                  >
                    <span class="result-section">{hit.sectionTitle}</span>
                    <span class="result-chapter">{hit.chapterTitle}</span>
                  </button>
                {/each}
              {/if}
            {:else}
              {#each toc as { group, items } (group)}
                <div class="toc-group">
                  <div class="toc-divider">{group}</div>
                  {#each items as chapter (chapter.id)}
                    <button
                      class="toc-chapter"
                      class:active={chapter.id === selectedChapterId}
                      type="button"
                      onclick={() => goTo(chapter.id)}
                    >
                      {chapter.title}
                    </button>
                    {#if chapter.id === selectedChapterId && chapter.sections.length > 1}
                      <div class="toc-sections">
                        {#each chapter.sections as section (section.id)}
                          <button
                            class="toc-section"
                            type="button"
                            onclick={() => goTo(chapter.id, section.id)}
                          >
                            {section.title}
                          </button>
                        {/each}
                      </div>
                    {/if}
                  {/each}
                </div>
              {/each}
            {/if}
          </nav>
        </aside>

        <div class="content" bind:this={contentEl}>
          {#if selectedChapter}
            <article>
              <span class="content-eyebrow">{selectedChapter.group}</span>
              <h3 class="content-title">{selectedChapter.title}</h3>
              <p class="content-summary">{selectedChapter.summary}</p>

              {#each selectedChapter.sections as section (section.id)}
                <section class="doc-section" id={`doc-sec-${section.id}`}>
                  <h4>{section.title}</h4>
                  <p class="section-summary">{section.summary}</p>
                  {#if section.body}
                    {#each section.body as para (para)}
                      <p class="section-body">{para}</p>
                    {/each}
                  {/if}
                  <ul>
                    {#each section.points as point (point)}
                      <li>{point}</li>
                    {/each}
                  </ul>
                  {#if section.screenshots}
                    {#each section.screenshots as shot (shot.id)}
                      {@const src = screenshotUrl(shot.id)}
                      <figure class="doc-shot">
                        {#if src}
                          <img class="doc-shot-img" {src} loading="lazy" alt={shot.alt ?? shot.caption} />
                        {:else}
                          <div class="doc-shot-frame">
                            <div class="doc-shot-inner">
                              <svg width="26" height="26" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                                <rect x="3" y="5" width="18" height="14" rx="2.5" stroke="currentColor" stroke-width="1.5" />
                                <circle cx="8.5" cy="10" r="1.6" fill="currentColor" />
                                <path d="m4 17 5-5 4 3 2-2 4 4" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" />
                              </svg>
                              <span class="doc-shot-label">Screenshot placeholder</span>
                              <code class="doc-shot-name">{shot.id}</code>
                            </div>
                          </div>
                        {/if}
                        <figcaption>{shot.caption}</figcaption>
                      </figure>
                    {/each}
                  {/if}
                </section>
              {/each}

              {#if selectedChapter.status !== 'complete'}
                <p class="outline-note">
                  This chapter is an outline — content will be expanded over time.
                </p>
              {/if}
            </article>
          {/if}
        </div>
      </div>
    </div>
  </div>
{/if}

<style>
  .backdrop {
    position: fixed;
    inset: 0;
    background: rgba(8, 10, 14, 0.5);
    backdrop-filter: blur(3px);
    display: grid;
    place-items: center;
    padding: var(--space-4);
    z-index: 70;
    animation: backdrop-in 160ms ease-out;
  }

  .modal {
    display: flex;
    flex-direction: column;
    width: min(1080px, 100%);
    height: min(760px, 94vh);
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-lg);
    box-shadow:
      0 1px 1px rgba(0, 0, 0, 0.04),
      0 24px 70px rgba(0, 0, 0, 0.28);
    outline: none;
    overflow: hidden;
    animation: modal-in 200ms cubic-bezier(0.16, 1, 0.3, 1);
  }

  @keyframes backdrop-in {
    from {
      opacity: 0;
    }
  }

  @keyframes modal-in {
    from {
      opacity: 0;
      transform: translateY(8px) scale(0.99);
    }
  }

  .modal-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-4);
    padding: var(--space-4) var(--space-6);
    border-bottom: 1px solid var(--color-border);
    background: var(--color-surface-alt);
    flex: none;
  }

  .header-titles {
    display: grid;
    gap: 3px;
    min-width: 0;
  }

  .modal-header h2 {
    margin: 0;
    font-family: var(--font-display);
    font-size: 17px;
    font-weight: 700;
    letter-spacing: -0.01em;
  }

  .tagline {
    font-size: 12.5px;
    color: var(--color-text-secondary);
  }

  .close-button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 36px;
    height: 36px;
    flex: none;
    border: 1px solid transparent;
    border-radius: var(--radius-pill);
    background: transparent;
    color: var(--color-text-secondary);
    cursor: pointer;
    transition:
      background 180ms ease,
      color 180ms ease,
      border-color 180ms ease;
  }

  .close-button:hover {
    background: var(--color-surface-hover);
    border-color: var(--color-border);
    color: var(--color-text-primary);
  }

  .close-button:focus-visible {
    outline: none;
    box-shadow: 0 0 0 3px var(--color-focus-ring);
  }

  .body {
    display: grid;
    grid-template-columns: 288px minmax(0, 1fr);
    flex: 1;
    min-height: 0;
  }

  .sidebar {
    display: flex;
    flex-direction: column;
    min-height: 0;
    border-right: 1px solid var(--color-border);
    background: var(--color-surface-alt);
  }

  .search {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    margin: var(--space-4) var(--space-4) var(--space-3);
    padding: 0 12px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
    color: var(--color-text-secondary);
    transition:
      border-color 180ms ease,
      box-shadow 180ms ease;
  }

  .search:focus-within {
    border-color: var(--color-accent);
    box-shadow: 0 0 0 3px var(--color-focus-ring);
  }

  .search input {
    flex: 1;
    min-width: 0;
    padding: 9px 0;
    border: none;
    background: transparent;
    color: var(--color-text-primary);
    font: inherit;
    font-size: 13px;
    outline: none;
  }

  .toc {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    padding: 0 var(--space-3) var(--space-4);
    scrollbar-width: thin;
    scrollbar-color: var(--color-border) transparent;
  }

  .toc-group {
    margin-bottom: var(--space-4);
  }

  .toc-divider {
    padding: var(--space-3) 12px 6px;
    color: var(--color-text-secondary);
    font-size: 10.5px;
    font-weight: 700;
    letter-spacing: 0.1em;
    text-transform: uppercase;
  }

  .toc-chapter,
  .toc-section,
  .toc-result {
    position: relative;
    display: block;
    width: 100%;
    text-align: left;
    border: none;
    background: transparent;
    color: var(--color-text-primary);
    border-radius: var(--radius-md);
    cursor: pointer;
    font: inherit;
    transition:
      background 160ms ease,
      color 160ms ease;
  }

  .toc-chapter:focus-visible,
  .toc-section:focus-visible,
  .toc-result:focus-visible {
    outline: none;
    box-shadow: 0 0 0 2px var(--color-focus-ring);
  }

  .toc-chapter {
    padding: 8px 12px;
    font-size: 13px;
    color: var(--color-text-secondary);
  }

  .toc-chapter:hover {
    background: var(--color-surface-hover);
    color: var(--color-text-primary);
  }

  .toc-chapter.active {
    background: var(--color-accent-soft);
    color: var(--color-text-primary);
    font-weight: 600;
  }

  .toc-chapter.active::before {
    content: '';
    position: absolute;
    left: 3px;
    top: 50%;
    transform: translateY(-50%);
    width: 3px;
    height: 16px;
    border-radius: var(--radius-pill);
    background: var(--color-accent);
  }

  .toc-sections {
    display: grid;
    gap: 1px;
    margin: 3px 0 4px;
    padding-left: 12px;
    border-left: 1px solid var(--color-border);
    margin-left: 16px;
  }

  .toc-section {
    padding: 6px 10px;
    font-size: 12.5px;
    color: var(--color-text-secondary);
  }

  .toc-section:hover {
    color: var(--color-text-primary);
    background: var(--color-surface-hover);
  }

  .results-count,
  .no-results {
    margin: 0;
    padding: var(--space-3) 12px;
    font-size: 11px;
    color: var(--color-text-secondary);
  }

  .toc-result {
    display: grid;
    gap: 2px;
    padding: 8px 12px;
  }

  .toc-result:hover {
    background: var(--color-surface-hover);
  }

  .result-section {
    font-size: 13px;
    font-weight: 500;
  }

  .result-chapter {
    font-size: 11px;
    color: var(--color-text-secondary);
  }

  .content {
    min-height: 0;
    overflow-y: auto;
    padding: var(--space-8) var(--space-12);
    scroll-behavior: smooth;
    scrollbar-width: thin;
    scrollbar-color: var(--color-border) transparent;
  }

  article {
    max-width: 68ch;
  }

  .content-eyebrow {
    display: inline-block;
    padding: 4px 10px;
    border-radius: var(--radius-pill);
    background: var(--color-accent-soft);
    color: var(--color-accent);
    font-size: 10.5px;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
  }

  .content-title {
    margin: 14px 0 10px;
    font-family: var(--font-display);
    font-size: 30px;
    line-height: 1.15;
    font-weight: 700;
    letter-spacing: -0.02em;
  }

  .content-summary {
    margin: 0;
    color: var(--color-text-secondary);
    font-size: 16px;
    line-height: 1.55;
  }

  .doc-section {
    margin-top: var(--space-8);
    padding-top: var(--space-8);
    border-top: 1px solid var(--color-border);
    scroll-margin-top: var(--space-6);
  }

  .doc-section h4 {
    margin: 0 0 6px;
    font-family: var(--font-display);
    font-size: 19px;
    font-weight: 600;
    letter-spacing: -0.01em;
  }

  .section-summary {
    margin: 0 0 var(--space-4);
    color: var(--color-text-secondary);
    font-size: 14px;
    line-height: 1.5;
  }

  .section-body {
    margin: 0 0 var(--space-3);
    font-size: 15px;
    line-height: 1.7;
    color: var(--color-text-primary);
  }

  .doc-section ul {
    margin: var(--space-4) 0 0;
    padding: 0;
    list-style: none;
    display: grid;
    gap: 10px;
  }

  .doc-section li {
    position: relative;
    padding-left: 22px;
    font-size: 14.5px;
    line-height: 1.6;
  }

  .doc-section li::before {
    content: '';
    position: absolute;
    left: 4px;
    top: 9px;
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: var(--color-accent);
  }

  .doc-shot {
    margin: var(--space-5) 0 0;
  }

  .doc-shot-frame {
    display: grid;
    place-items: center;
    min-height: 176px;
    padding: var(--space-6);
    border: 1.5px dashed color-mix(in srgb, var(--color-border) 80%, var(--color-text-secondary));
    border-radius: var(--radius-lg);
    background:
      repeating-linear-gradient(
        -45deg,
        transparent,
        transparent 9px,
        color-mix(in srgb, var(--color-surface-alt) 60%, transparent) 9px,
        color-mix(in srgb, var(--color-surface-alt) 60%, transparent) 18px
      ),
      var(--color-surface-alt);
    color: var(--color-text-secondary);
    transition:
      border-color 200ms ease,
      color 200ms ease;
  }

  .doc-shot-frame:hover {
    border-color: var(--color-accent);
    color: var(--color-accent);
  }

  .doc-shot-inner {
    display: grid;
    justify-items: center;
    gap: 8px;
    text-align: center;
  }

  .doc-shot-label {
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.06em;
    text-transform: uppercase;
  }

  .doc-shot-name {
    padding: 3px 10px;
    border-radius: var(--radius-pill);
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    font-family: var(--font-mono);
    font-size: 12px;
    color: var(--color-text-primary);
  }

  .doc-shot-img {
    display: block;
    width: 100%;
    height: auto;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-lg);
    background: var(--color-surface-alt);
  }

  .doc-shot figcaption {
    margin-top: 10px;
    font-size: 13px;
    line-height: 1.5;
    color: var(--color-text-secondary);
  }

  .outline-note {
    margin: var(--space-8) 0 0;
    padding: var(--space-4) var(--space-5);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface-alt);
    font-size: 12.5px;
    font-style: italic;
    color: var(--color-text-secondary);
  }

  @media (prefers-reduced-motion: reduce) {
    .backdrop,
    .modal {
      animation: none;
    }
    .content {
      scroll-behavior: auto;
    }
  }

  @media (max-width: 720px) {
    .modal {
      height: min(760px, 96vh);
    }

    .body {
      grid-template-columns: 1fr;
    }

    .sidebar {
      border-right: none;
      border-bottom: 1px solid var(--color-border);
      max-height: 38%;
    }

    .content {
      padding: var(--space-5) var(--space-5);
    }

    .content-title {
      font-size: 24px;
    }
  }
</style>

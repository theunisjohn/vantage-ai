/** A prompt in the unified prompt store (formerly split into a browseable
 *  "prompt library" of templates and the workspace-linked prompt store —
 *  now one table). `domain` groups prompts for browsing; `title` is the
 *  display label used across the builder. Prompts are typeless: the role is
 *  chosen per workspace→prompt link, not on the prompt itself. */
export type PromptLibraryEntry = {
  id: string;
  domain: string;
  title: string;
  prompt_text: string;
  /** Workspaces this prompt is linked to. Present on list/get/update
   *  responses; used by the builder to link a prompt without clobbering its
   *  other links. */
  workspaces?: string[];
};

/** Role a prompt plays for a workspace, stored on the workspace→prompt link
 *  (not on the prompt) and chosen per node on the builder canvas:
 *  - `system`     — appended to the static workspace system block.
 *  - `preamble`   — prepended to the per-turn system block (LLM directives).
 *  - `classifier` — overrides the hard-coded query-router prompt used by
 *    `app.agent.classifier.classify_query`. Only the first linked prompt
 *    is consumed; extras are ignored. */
export type PromptType = 'system' | 'preamble' | 'classifier';

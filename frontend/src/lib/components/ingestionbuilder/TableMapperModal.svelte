<script lang="ts">
  export type FkRow = {
    column: string;
    target: string;
    edge: string;
    direction: 'out' | 'in';
    extras: Record<string, unknown>;
  };
  export type TableRow = {
    file: string;
    label: string;
    primaryKey: string;
    nodePropertiesText: string;
    foreignKeys: FkRow[];
    fkOpen: boolean;
  };

  type Props = {
    open: boolean;
    rows: TableRow[];
    onClose: () => void;
    onChange: (next: TableRow[]) => void;
  };

  let { open, rows, onClose, onChange }: Props = $props();

  let local = $state<TableRow[]>([]);
  $effect(() => {
    local = rows.map((r) => ({ ...r, foreignKeys: r.foreignKeys.map((fk) => ({ ...fk })) }));
  });

  function emit() {
    onChange(local.map((r) => ({ ...r, foreignKeys: r.foreignKeys.map((fk) => ({ ...fk })) })));
  }

  function emptyRow(): TableRow {
    return {
      file: '',
      label: '',
      primaryKey: '',
      nodePropertiesText: '',
      foreignKeys: [],
      fkOpen: false
    };
  }
  function emptyFk(): FkRow {
    return { column: '', target: '', edge: '', direction: 'out', extras: {} };
  }

  function addRow() {
    local = [...local, emptyRow()];
    emit();
  }
  function removeRow(i: number) {
    local = local.filter((_, idx) => idx !== i);
    emit();
  }
  function toggleFk(i: number) {
    local = local.map((r, idx) => (idx === i ? { ...r, fkOpen: !r.fkOpen } : r));
    emit();
  }
  function addFk(i: number) {
    local = local.map((r, idx) =>
      idx === i ? { ...r, foreignKeys: [...r.foreignKeys, emptyFk()], fkOpen: true } : r
    );
    emit();
  }
  function removeFk(i: number, j: number) {
    local = local.map((r, idx) =>
      idx === i ? { ...r, foreignKeys: r.foreignKeys.filter((_, jj) => jj !== j) } : r
    );
    emit();
  }
  function bumpRow<K extends keyof TableRow>(i: number, key: K, v: TableRow[K]) {
    local = local.map((r, idx) => (idx === i ? { ...r, [key]: v } : r));
    emit();
  }
  function bumpFk<K extends keyof FkRow>(i: number, j: number, key: K, v: FkRow[K]) {
    local = local.map((r, idx) =>
      idx === i
        ? {
            ...r,
            foreignKeys: r.foreignKeys.map((fk, jj) =>
              jj === j ? { ...fk, [key]: v } : fk
            )
          }
        : r
    );
    emit();
  }
</script>

{#if open}
  <div class="modal-backdrop" role="presentation" onclick={onClose} onkeydown={(e) => {
    if (e.key === 'Escape') onClose();
  }}>
    <div class="modal" role="dialog" tabindex="-1" aria-modal="true" aria-label="Table mapper" onclick={(e) => e.stopPropagation()} onkeydown={(e) => e.stopPropagation()}>
      <header class="modal-header">
        <h2>Table mapper</h2>
        <button class="close" type="button" aria-label="Close" onclick={onClose}>×</button>
      </header>
      <div class="modal-body">
        <p class="muted">
          One mapping per source file (CSV / XLSX sheet). Each row becomes a typed
          node in the graph; the primary-key column is encoded into the node id.
          Foreign keys produce graph edges.
        </p>

        <div class="tables-editor">
          {#each local as row, i (i)}
            <div class="tables-row">
              <div class="tables-row-top">
                <div class="tables-row-grid">
                  <label class="field-block">
                    <span class="field-label">File</span>
                    <input
                      class="field"
                      type="text"
                      placeholder="customers.csv"
                      value={row.file}
                      oninput={(e) => bumpRow(i, 'file', (e.currentTarget as HTMLInputElement).value)}
                    />
                  </label>
                  <label class="field-block">
                    <span class="field-label">Label</span>
                    <input
                      class="field"
                      type="text"
                      placeholder="Customer"
                      value={row.label}
                      oninput={(e) => bumpRow(i, 'label', (e.currentTarget as HTMLInputElement).value)}
                    />
                  </label>
                  <label class="field-block">
                    <span class="field-label">Primary key</span>
                    <input
                      class="field"
                      type="text"
                      placeholder="customer_id"
                      value={row.primaryKey}
                      oninput={(e) => bumpRow(i, 'primaryKey', (e.currentTarget as HTMLInputElement).value)}
                    />
                  </label>
                  <label class="field-block">
                    <span class="field-label">Node properties</span>
                    <input
                      class="field"
                      type="text"
                      placeholder="name, segment, country"
                      value={row.nodePropertiesText}
                      oninput={(e) => bumpRow(i, 'nodePropertiesText', (e.currentTarget as HTMLInputElement).value)}
                    />
                  </label>
                </div>
                <button
                  class="ghost-button"
                  type="button"
                  onclick={() => removeRow(i)}
                  aria-label="Remove table row"
                >Remove</button>
              </div>

              <div class="fk-section">
                <button
                  class="fk-toggle"
                  type="button"
                  aria-expanded={row.fkOpen}
                  onclick={() => toggleFk(i)}
                >
                  <span class="fk-chevron" class:open={row.fkOpen} aria-hidden="true">▶</span>
                  Foreign keys ({row.foreignKeys.length})
                </button>

                {#if row.fkOpen}
                  <div class="fk-body">
                    {#if row.foreignKeys.length === 0}
                      <p class="muted fk-empty">
                        No foreign keys. Add one to create a graph edge from a column
                        of this table to another table's nodes.
                      </p>
                    {:else}
                      <div class="fk-list">
                        {#each row.foreignKeys as fk, j (j)}
                          <div class="fk-row">
                            <label class="field-block">
                              <span class="field-label">Column</span>
                              <input
                                class="field"
                                type="text"
                                placeholder="customer_id"
                                value={fk.column}
                                oninput={(e) => bumpFk(i, j, 'column', (e.currentTarget as HTMLInputElement).value)}
                              />
                            </label>
                            <label class="field-block">
                              <span class="field-label">Target label</span>
                              <input
                                class="field"
                                type="text"
                                placeholder="Customer"
                                value={fk.target}
                                oninput={(e) => bumpFk(i, j, 'target', (e.currentTarget as HTMLInputElement).value)}
                              />
                            </label>
                            <label class="field-block">
                              <span class="field-label">Edge name</span>
                              <input
                                class="field"
                                type="text"
                                placeholder="HAS_ADDRESS"
                                value={fk.edge}
                                oninput={(e) => bumpFk(i, j, 'edge', (e.currentTarget as HTMLInputElement).value)}
                              />
                            </label>
                            <label class="field-block">
                              <span class="field-label">Direction</span>
                              <select
                                class="field"
                                value={fk.direction}
                                onchange={(e) => bumpFk(i, j, 'direction', (e.currentTarget as HTMLSelectElement).value as 'in' | 'out')}
                              >
                                <option value="out">out — this → target</option>
                                <option value="in">in — target → this</option>
                              </select>
                            </label>
                            <button
                              class="ghost-button"
                              type="button"
                              onclick={() => removeFk(i, j)}
                              aria-label="Remove foreign key"
                            >Remove</button>
                          </div>
                        {/each}
                      </div>
                    {/if}
                    <button class="ghost-button" type="button" onclick={() => addFk(i)}>
                      + Add foreign key
                    </button>
                  </div>
                {/if}
              </div>
            </div>
          {/each}
        </div>

        <button class="ghost-button add-table" type="button" onclick={addRow}>
          + Add table
        </button>
      </div>
      <footer class="modal-footer">
        <button class="primary-button accent" type="button" onclick={onClose}>Done</button>
      </footer>
    </div>
  </div>
{/if}

<style>
  .modal-backdrop {
    position: fixed; inset: 0;
    background: rgba(15, 23, 42, 0.45);
    display: flex; align-items: center; justify-content: center;
    z-index: 50;
    padding: var(--space-6);
  }
  .modal {
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    width: min(900px, 100%);
    max-height: 86vh;
    overflow: hidden;
    display: flex; flex-direction: column;
  }
  .modal-header {
    display: flex; align-items: center; justify-content: space-between;
    padding: var(--space-3);
    border-bottom: 1px solid var(--color-border);
  }
  .modal-header h2 { margin: 0; font-size: 16px; font-weight: 700; }
  .close {
    border: none; background: transparent; font-size: 22px; line-height: 1;
    cursor: pointer; color: var(--color-text-secondary);
    padding: 4px 10px; border-radius: var(--radius-sm);
  }
  .close:hover { background: var(--color-surface-hover); color: var(--color-text-primary); }
  .modal-body { padding: var(--space-4) var(--space-6); overflow-y: auto; display: grid; gap: var(--space-3); }
  .modal-footer {
    display: flex; justify-content: flex-end;
    padding: var(--space-3) var(--space-6);
    border-top: 1px solid var(--color-border);
  }
  .tables-editor { display: grid; gap: var(--space-3); }
  .tables-row {
    display: grid; gap: var(--space-3);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    padding: var(--space-3) var(--space-4);
    background: var(--color-surface-alt);
  }
  .tables-row-top {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    gap: var(--space-3);
    align-items: end;
  }
  .tables-row-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: var(--space-3);
  }
  .field-block { display: grid; gap: 6px; }
  .field-label { font-size: 13px; font-weight: 600; }
  .fk-section {
    border-top: 1px dashed var(--color-border);
    padding-top: var(--space-2);
  }
  .fk-toggle {
    display: inline-flex; align-items: center; gap: 6px;
    border: none; background: transparent;
    color: var(--color-text-secondary);
    cursor: pointer; font: inherit;
    font-size: 12px; font-weight: 600;
    padding: 4px 6px; border-radius: var(--radius-sm);
  }
  .fk-toggle:hover { background: var(--color-surface-hover); color: var(--color-text-primary); }
  .fk-chevron { display: inline-block; transition: transform 0.15s ease; }
  .fk-chevron.open { transform: rotate(90deg); }
  .fk-body { display: grid; gap: var(--space-2); padding: var(--space-2) 0 0; }
  .fk-empty { margin: 0; font-size: 12px; }
  .fk-list { display: grid; gap: var(--space-2); }
  .fk-row {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr)) auto;
    gap: var(--space-2);
    align-items: end;
    padding: var(--space-2);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-sm);
    background: var(--color-surface);
  }
  .add-table { justify-self: start; }
  @media (max-width: 720px) {
    .tables-row-top { grid-template-columns: 1fr; }
    .tables-row-grid { grid-template-columns: 1fr 1fr; }
    .fk-row { grid-template-columns: 1fr 1fr; }
  }
</style>

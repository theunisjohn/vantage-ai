/** DTO mirroring the backend's ArtifactResponse (app/orm/pydantic/artifact.py). */
export type ArtifactDto = {
  id: string;
  workspace_id: string;
  thread_id: string | null;
  source: string;
  filename: string;
  mime: string;
  size_bytes: number;
  created_at: string;
};

export const ARTIFACT_SOURCE_LABELS: Record<string, string> = {
  humanizer: 'Humanizer',
  visualizer: 'Visualizer',
  summarizer: 'Summarizer',
  formatter: 'Formatter',
  attachment: 'Attachment'
};

/** Headless "My Artifacts" state shared by every consumer-dashboard style.
 *
 *  Backed by the MinIO-stored files the toy box and attachment extraction
 *  produce. The server returns newest-first, so the grid renders latest on
 *  top with no client-side sorting. */
export class Artifacts {
  items = $state<ArtifactDto[]>([]);
  loading = $state(false);
  error = $state<string | null>(null);
  downloadingId = $state<string | null>(null);
  deletingId = $state<string | null>(null);

  async refresh() {
    this.loading = true;
    this.error = null;
    try {
      const resp = await fetch('/api/chat/artifacts');
      if (!resp.ok) {
        this.error = `Couldn't load artifacts (status ${resp.status}).`;
        return;
      }
      this.items = (await resp.json()) as ArtifactDto[];
    } catch (err) {
      this.error = `Couldn't load artifacts: ${err instanceof Error ? err.message : String(err)}`;
    } finally {
      this.loading = false;
    }
  }

  /** Double-clicking a tile saves the file through the browser. */
  async download(artifact: ArtifactDto) {
    if (this.downloadingId) return;
    this.downloadingId = artifact.id;
    this.error = null;
    try {
      const resp = await fetch(`/api/chat/artifacts/${artifact.id}/download`);
      if (!resp.ok) {
        this.error = `Download of '${artifact.filename}' failed (status ${resp.status}).`;
        return;
      }
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = artifact.filename;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      this.error = `Download failed: ${err instanceof Error ? err.message : String(err)}`;
    } finally {
      this.downloadingId = null;
    }
  }

  async remove(artifact: ArtifactDto) {
    if (this.deletingId) return;
    this.deletingId = artifact.id;
    this.error = null;
    try {
      const resp = await fetch(`/api/chat/artifacts/${artifact.id}`, { method: 'DELETE' });
      if (!resp.ok && resp.status !== 404) {
        this.error = `Couldn't delete '${artifact.filename}' (status ${resp.status}).`;
        return;
      }
      // 404 means it's already gone — dropping the tile is right either way.
      this.items = this.items.filter((a) => a.id !== artifact.id);
    } catch (err) {
      this.error = `Couldn't delete: ${err instanceof Error ? err.message : String(err)}`;
    } finally {
      this.deletingId = null;
    }
  }
}

// Opening an artifact: what a click means, and what the viewer needs from the server.
import type { OutputChip } from "../tracker/views";
import type { OutputGroup } from "../tracker/model";

export interface ArtifactTarget { id: string; version: number | null } // null: the newest version

/** An output chip or a card opens the newest version of its artifact. */
export const targetOfChip = (c: OutputChip): ArtifactTarget => ({ id: c.id, version: c.version });
export const targetOfCard = (g: OutputGroup): ArtifactTarget => ({ id: g.id, version: g.latest.version });
/** A "made from" chip opens the exact version the artifact was made from. */
export const targetOfInput = (r: { id: string; version: number }): ArtifactTarget => ({ id: r.id, version: r.version });

export interface ArtifactDetail {
  artifact_id: string; version: number; kind: string; name: string; detail: string; status: string;
  stale_reason: string | null; made_from: { id: string; version: number; name: string }[];
  field_counts: { complete: number; missing: number; needs_counsel: number } | null; content: string; versions: number[];
}

/** The versions to offer: only when there is more than one. */
export const switchableVersions = (d: ArtifactDetail): number[] => (d.versions.length > 1 ? d.versions : []);

export const versionTarget = (d: ArtifactDetail, version: number): ArtifactTarget => ({ id: d.artifact_id, version });

/** A stale artifact says why; a current one has no note. */
export const staleNote = (d: ArtifactDetail): string | null => (d.status === "stale" ? `Stale: ${d.stale_reason ?? "Unknown reason"}` : null);

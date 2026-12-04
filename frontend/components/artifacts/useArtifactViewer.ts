"use client";
import { useCallback, useRef, useState } from "react";
import type { ArtifactDetail, ArtifactTarget } from "./open";

export interface ViewerState { detail: ArtifactDetail | null; error: string | null; loading: boolean }

/** Opens artifacts through `load`; the newest request wins, so a slow answer never replaces a later click. */
export function useArtifactViewer(load: (t: ArtifactTarget) => Promise<ArtifactDetail>) {
  const [state, setState] = useState<ViewerState | null>(null);
  const latest = useRef(0);
  const open = useCallback((t: ArtifactTarget) => {
    const mine = ++latest.current;
    setState((s) => ({ detail: s?.detail ?? null, error: null, loading: true }));
    load(t).then(
      (detail) => { if (latest.current === mine) setState({ detail, error: null, loading: false }); },
      (e: unknown) => { if (latest.current === mine) setState((s) => ({ detail: s?.detail ?? null, error: e instanceof Error ? e.message : "The artifact could not be opened.", loading: false })); },
    );
  }, [load]);
  const close = useCallback(() => { latest.current++; setState(null); }, []);
  return { state, open, close };
}

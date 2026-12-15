import { create } from "zustand";

type RtspStatusEntry = {
  status: "applying" | "applied" | "error";
  appliedAt: number;
  error?: string;
};

type State = {
  /** keyed by camera name (e.g. "demo-street-live") */
  byCamera: Record<string, RtspStatusEntry>;
  setStatus: (camera: string, entry: RtspStatusEntry) => void;
  clear: (camera: string) => void;
};

export const useRtspStatusStore = create<State>((set) => ({
  byCamera: {},
  setStatus: (camera, entry) =>
    set((s) => ({ byCamera: { ...s.byCamera, [camera]: entry } })),
  clear: (camera) =>
    set((s) => {
      const next = { ...s.byCamera };
      delete next[camera];
      return { byCamera: next };
    }),
}));

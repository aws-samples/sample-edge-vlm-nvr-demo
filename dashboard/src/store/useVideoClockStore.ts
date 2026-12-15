import { create } from "zustand";

type VideoClockMode = "synced" | "live";

type State = {
  wallclockMs: number | null;
  delaySec: number | null;
  mode: VideoClockMode;
  setFromFrag: (
    programDateTime: number,
    fragStart: number,
    currentTime: number,
  ) => void;
  setLive: () => void;
  reset: () => void;
};

export const useVideoClockStore = create<State>((set) => ({
  wallclockMs: null,
  delaySec: null,
  mode: "live",
  setFromFrag: (pdt, fragStart, currentTime) => {
    if (!Number.isFinite(pdt)) return;
    const wallclockMs = pdt + (currentTime - fragStart) * 1000;
    const delaySec = (Date.now() - wallclockMs) / 1000;
    set({ wallclockMs, delaySec, mode: "synced" });
  },
  setLive: () => set({ wallclockMs: null, delaySec: null, mode: "live" }),
  reset: () => set({ wallclockMs: null, delaySec: null, mode: "live" }),
}));

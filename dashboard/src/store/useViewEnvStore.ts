import { create } from "zustand";

/**
 * Tracks the env scope of the current dashboard route so the global booth
 * toast/modal surfaces filter cycles to the matching env.
 *
 *   /live/*      → "live"
 *   /recorded/*  → "recorded"
 *   /admin       → null   (show both)
 *   anything else→ null
 *
 * Set by App.tsx via a useLocation effect.
 */
export type ViewEnv = "live" | "recorded" | null;

type ViewEnvState = {
  viewEnv: ViewEnv;
  setViewEnv: (v: ViewEnv) => void;
};

export const useViewEnvStore = create<ViewEnvState>((set) => ({
  viewEnv: null,
  setViewEnv: (v) => set({ viewEnv: v }),
}));

/** Returns true if the booth cycle's env should surface in the active view. */
export function shouldSurfaceEnv(
  cycleEnv: "live" | "recorded",
  viewEnv: ViewEnv,
): boolean {
  if (viewEnv === null) return true; // admin / unknown → show all
  return viewEnv === cycleEnv;
}

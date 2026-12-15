import { create } from "zustand";

type ZonePolygon = [number, number][];
export type ZoneSet = {
  zone_aware:    { polygon: ZonePolygon };
  zone_approach: { polygon: ZonePolygon };
  zone_engage:   { polygon: ZonePolygon };
};
export type LinePass = { y: number; direction: "horizontal" | "vertical" };

export type SuggestResponse = {
  zones: ZoneSet;
  line_pass: LinePass;
  model: string;
  model_latency_ms: number;
};

type ApplyState = "idle" | "applying" | "done" | "error";

type State = {
  thing: "nvr-live" | "nvr-recorded";
  frameDataUrl: string | null;
  userPrompt: string;
  suggestedZones: ZoneSet | null;
  suggestedLinePass: LinePass | null;
  suggestLatencyMs: number | null;
  applyState: ApplyState;
  applyError: string | null;
  applyDeploymentId: string | null;
  setThing: (t: State["thing"]) => void;
  captureFrame: (dataUrl: string) => void;
  setUserPrompt: (prompt: string) => void;
  setSuggestion: (resp: SuggestResponse) => void;
  beginApply: () => void;
  applyDone: (deploymentId: string) => void;
  setApplyError: (msg: string) => void;
  reset: () => void;
};

const initial = {
  thing: "nvr-live" as const,
  frameDataUrl: null,
  userPrompt: "",
  suggestedZones: null as ZoneSet | null,
  suggestedLinePass: null as LinePass | null,
  suggestLatencyMs: null as number | null,
  applyState: "idle" as ApplyState,
  applyError: null as string | null,
  applyDeploymentId: null as string | null,
};

export const useZoneCalibrate = create<State>((set) => ({
  ...initial,
  setThing: (thing) => set({ thing }),
  captureFrame: (dataUrl) => set({ frameDataUrl: dataUrl }),
  setUserPrompt: (userPrompt) => set({ userPrompt }),
  setSuggestion: (resp) =>
    set({
      suggestedZones: resp.zones,
      suggestedLinePass: resp.line_pass,
      suggestLatencyMs: resp.model_latency_ms,
    }),
  beginApply: () => set({ applyState: "applying", applyError: null }),
  applyDone: (deploymentId) => set({ applyState: "done", applyDeploymentId: deploymentId }),
  setApplyError: (msg) => set({ applyState: "error", applyError: msg }),
  reset: () => set(initial),
}));

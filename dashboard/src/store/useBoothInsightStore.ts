import { create } from "zustand";

export type SceneLabel =
  | "idle"
  | "passing"
  | "browsing"
  | "queueing"
  | "engaged"
  | "crowded"
  | "unknown";

export type EngagementLevel = "none" | "low" | "medium" | "high";
export type ServiceState = "staffed" | "gap" | "busy" | "unknown";
export type Severity = "info" | "warn" | "danger";

export type InsightSnapshot = {
  scene_label: SceneLabel;
  engagement_level: EngagementLevel;
  service_state: ServiceState;
  visitor_count_est: number;
  staff_visible: boolean;
  summary: string;
  recommendation: string;
  highlight: string[];
  evidence: string[];
  anomaly: { label: string; severity: Severity } | null;
  capturedAt: string;
  latencyMs: number;
  lastTrigger: "periodic" | "dwell" | "burst";
};

type BoothInsightState = {
  scene_label: SceneLabel | null;
  engagement_level: EngagementLevel;
  service_state: ServiceState;
  visitor_count_est: number;
  staff_visible: boolean;
  summary: string;
  recommendation: string;
  highlight: string[];
  evidence: string[];
  anomaly: { label: string; severity: Severity } | null;
  capturedAt: string;
  latencyMs: number;
  lastTrigger: "periodic" | "dwell" | "burst";
  history: InsightSnapshot[];
  applyResponse: (snap: InsightSnapshot) => void;
  reset: () => void;
};

const HISTORY_CAP = 20;

const initial = {
  scene_label: null as SceneLabel | null,
  engagement_level: "none" as EngagementLevel,
  service_state: "unknown" as ServiceState,
  visitor_count_est: 0,
  staff_visible: false,
  summary: "",
  recommendation: "",
  highlight: [] as string[],
  evidence: [] as string[],
  anomaly: null as BoothInsightState["anomaly"],
  capturedAt: "",
  latencyMs: 0,
  lastTrigger: "periodic" as const,
  history: [] as InsightSnapshot[],
};

export const useBoothInsightStore = create<BoothInsightState>((set) => ({
  ...initial,
  applyResponse: (snap) =>
    set((s) => ({
      ...snap,
      history: [snap, ...s.history].slice(0, HISTORY_CAP),
    })),
  reset: () => set(initial),
}));

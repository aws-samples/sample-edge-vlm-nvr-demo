import { create } from "zustand";
import type {
  AgentTimelineEvent,
  BoothViewMode,
  ClipSession,
  GuideCardPayload,
  StaffNotification,
  WineDetectEvent,
  WineDetectionFrame,
  WineHeartbeat,
} from "../types/booth";

const IDLE_TIMEOUT_MS = 30_000;
/** Rolling detection-frame window (ms). Frames older than this are pruned
 *  from `detectionBuffer`. 30s gives the Pegasus clip path enough lookback
 *  to align bbox motion with the [T-5, T+5] clip without unbounded growth. */
const DETECTION_WINDOW_MS = 30_000;

export type PanelMode = "reasoning" | "staff";

/**
 * Active wine.select cycle (spec §3 Cycle Lifecycle).
 * - `id`           : cycle_id from wine.select
 * - `openedAt`     : epoch ms (Date.now() at openCycle)
 * - `ticks`        : number of heartbeats received with matching cycle_id
 * - `lastMoveAt`   : epoch ms of the last heartbeat where moved_in_last_1s=true
 *                    (null until the first such heartbeat)
 */
export type ActiveCycle = {
  id: string;
  openedAt: number;
  ticks: number;
  lastMoveAt: number | null;
};

type BoothState = {
  /** null = idle (no active interaction) */
  guideCard: GuideCardPayload | null;
  /** cumulative tool calls for the currently active interaction */
  timeline: AgentTimelineEvent[];
  /** epoch ms of last guide card receipt, used by the panel to auto-reset */
  guideCardAt: number | null;
  /** which right-pane view is shown */
  panelMode: PanelMode;
  /** newest first */
  staffNotifications: StaffNotification[];
  /** env of the active BoothPage ("live" or "recorded"), used for MQTT routing */
  boothEnv: "live" | "recorded" | null;
  /** wine.select cycle currently in progress on the active env (or null) */
  currentCycle: ActiveCycle | null;
  /** Rolling 30s window of edge YOLO detection frames, oldest → newest.
   *  Replaces the prior single-frame `detectionFrame`: the booth clip path
   *  needs lookback for bbox alignment with the analysed window. */
  detectionBuffer: WineDetectionFrame[];
  /** Bounded HLS clip session issued after a guide_card with clip_start/end
   *  arrives. While set, the camera tile swaps from live → clip playback. */
  clipSession: ClipSession | null;

  setTimeline: (events: AgentTimelineEvent[]) => void;
  setGuideCard: (payload: GuideCardPayload) => void;
  setStaffNotification: (n: StaffNotification) => void;
  setPanelMode: (m: PanelMode) => void;
  setBoothEnv: (env: "live" | "recorded" | null) => void;
  /** open (or replace) the active cycle — ticks reset to 0, lastMoveAt=null */
  openCycle: (detect: WineDetectEvent) => void;
  /** apply a heartbeat — ignored unless cycle_id matches the active cycle */
  tickHeartbeat: (hb: WineHeartbeat) => void;
  /** close cycle — only when cycle_id matches the active cycle */
  closeCycle: (cycleId: string) => void;
  /** Append a wine detection frame from edge YOLO inference and prune the
   *  buffer to the last DETECTION_WINDOW_MS. */
  pushDetection: (frame: WineDetectionFrame) => void;
  /** Set or clear the active clip playback session. */
  setClipSession: (session: ClipSession | null) => void;
  clear: () => void;
};

export const useBoothStore = create<BoothState>((set) => ({
  guideCard: null,
  timeline: [],
  guideCardAt: null,
  panelMode: "reasoning",
  staffNotifications: [],
  boothEnv: null,
  currentCycle: null,
  detectionBuffer: [],
  clipSession: null,

  setTimeline: (events) => set({ timeline: events }),

  setGuideCard: (payload) =>
    set({
      guideCard: payload,
      guideCardAt: Date.now(),
    }),

  setStaffNotification: (n) =>
    set((s) => ({
      staffNotifications: [n, ...s.staffNotifications].slice(0, 20),
      panelMode: "staff", // auto-switch
    })),

  setPanelMode: (m) => set({ panelMode: m }),

  setBoothEnv: (env) => set({ boothEnv: env }),

  openCycle: (detect) =>
    set({
      currentCycle: {
        id: detect.cycle_id,
        openedAt: Date.now(),
        ticks: 0,
        lastMoveAt: null,
      },
    }),

  tickHeartbeat: (hb) =>
    set((s) => {
      const c = s.currentCycle;
      if (!c || c.id !== hb.cycle_id) return {};
      return {
        currentCycle: {
          ...c,
          ticks: c.ticks + 1,
          lastMoveAt: hb.moved_in_last_1s ? Date.now() : c.lastMoveAt,
        },
      };
    }),

  closeCycle: (cycleId) =>
    set((s) => {
      const c = s.currentCycle;
      if (!c || c.id !== cycleId) return {};
      return { currentCycle: null };
    }),

  pushDetection: (frame) =>
    set((s) => {
      const cutoff = Date.now() - DETECTION_WINDOW_MS;
      const next = [...s.detectionBuffer, frame].filter((f) => {
        const t = Date.parse(f.captured_at);
        // Frames whose captured_at fails to parse are kept (treated as "now")
        // — better to render an unstamped frame than to silently drop it.
        return Number.isFinite(t) ? t >= cutoff : true;
      });
      return { detectionBuffer: next };
    }),

  setClipSession: (session) => set({ clipSession: session }),

  clear: () =>
    set({
      guideCard: null,
      timeline: [],
      guideCardAt: null,
      panelMode: "reasoning",
      staffNotifications: [],
      currentCycle: null,
      detectionBuffer: [],
      clipSession: null,
      // boothEnv is structural — do NOT reset
    }),
}));

export const BOOTH_IDLE_TIMEOUT_MS = IDLE_TIMEOUT_MS;

/**
 * Derive the camera tile's display mode from current store state.
 * Priority order:
 *   1. clip       — a bounded HLS clip session is active
 *   2. low_engagement — guide card landed but with low confidence and no
 *                       fallback flag (cycle ended without meaningful insight)
 *   3. analyzing  — cycle is open and we have not yet received a guide card
 *   4. idle       — nothing active
 */
export const selectBoothViewMode = (s: BoothState): BoothViewMode => {
  if (s.clipSession) return "clip";
  if (
    s.guideCard &&
    s.guideCard.urgency === "low" &&
    s.guideCard.fallback === false &&
    s.guideCard.confidence < 0.3
  ) {
    return "low_engagement";
  }
  if (s.currentCycle && !s.guideCard) return "analyzing";
  return "idle";
};

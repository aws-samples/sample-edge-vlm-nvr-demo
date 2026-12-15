/**
 * Payloads published by the cloud booth_wine_agent Lambda (Plan 2)
 * and the edge wine.select.{live,test} 1.1.5 component instances (Plan 1).
 *
 * Kept in sync with:
 *   - cloud/lambdas/booth_wine_agent/handler.py
 *     (parse_pegasus_output / build_guide_card / build_staff_notification / emit_timeline)
 *   - greengrass/components/com.demo.wine.select.{live,test}/artifacts/1.1.5/wine_select.py
 *     (cycle_id, heartbeat snapshot, cycle_end)
 */

export type Urgency = "high" | "medium" | "low";

/** SKU on the booth wine table (AWS Summit Seoul 2026 booth).
 *  See cloud/lambdas/booth_wine_agent/prompts.py:WINE_CATALOG. */
export type WineSku = "A" | "B" | "C" | "D" | "none" | "unknown";

/** Engagement phase Pegasus VLM judged from the 10-second clip.
 *  See prompts.py:ALLOWED_ENGAGEMENT for the canonical list. */
export type WineEngagement =
  | "approach"
  | "inspect"
  | "compare"
  | "hesitate"
  | "decide"
  | "leave";

/** Catalogue entry for a recognised wine, attached to guide_card +
 *  staff_notification when picked_wine ∈ {A,B,C,D}. Mirrors the dict in
 *  prompts.py:WINE_CATALOG so the dashboard can render a "Voerzio Barolo
 *  2021 (빨강색 실링)" chip without duplicating constants. */
export type WineCatalogEntry = {
  code: "A" | "B" | "C" | "D";
  name: string;
  /** Korean transliteration for human display. */
  name_ko?: string;
  seal_color: string;
  label_color: string;

  // Rich metadata (added 2026-05-19 for wine detail panel).
  region?: string;
  varietal?: string[];
  vintage_year?: number;
  abv?: number;
  body?: number;
  sweetness?: number;
  acidity?: number;
  tannin?: number;
  oak?: number;
  tasting_notes?: string;
  pairings?: string[];
  serving_temp_c?: string;
  decant_minutes?: number;
  /** Static lowest verified retail in KRW (no live API call — see prompts.py). */
  price_low_krw?: number;
  awards?: string[];
  producer_url?: string;
};

export type WineAnalysis = {
  situation: string;
  behavior: string;
  /** Which of A/B/C/D Pegasus thinks the customer picked up (or none/
   *  unknown). Optional on the type for backward compat with pre-2026-05
   *  payloads. */
  picked_wine?: WineSku;
  engagement?: WineEngagement;
  estimate: string;
  action: string;
  urgency: Urgency;
  confidence: number; // 0.0 - 1.0
  fallback: boolean;
};

/**
 * Final payload on `demo/{env}/booth/guide_card`.
 * When `fallback` is true, the agent failed but we still render something
 * so the booth never blanks out.
 */
export type GuideCardPayload = WineAnalysis & {
  display_id: string;
  captured_at: string;
  /** Edge-side engagement signal carried through from wine.select.
   * false ⇒ visitor moved a wine bottle once but did not stay engaged
   * during the 5-tick window. Dashboard renders this with a muted tone
   * and a "저관여" hint. Optional: pre-1.1.5 payloads omit this field. */
  still_moving?: boolean;
  /** ISO timestamps of the clip window analysed by Pegasus. Currently
   *  the wine.select edge produces a [T+0, T+10] window (10 s after
   *  detection), but the field semantics are "the slice Pegasus saw"
   *  regardless of where it sits relative to T. Pre-1.2.0 agents omit
   *  these. When present, the dashboard fetches a bounded HLS clip
   *  session and swaps the camera to clip playback. */
  clip_start?: string;
  clip_end?: string;
  /** Catalogue metadata for picked_wine when ∈ {A,B,C,D}. Omitted when
   *  Pegasus returned "none" or "unknown" (modal degrades to a generic
   *  card without the wine chip). */
  picked_wine_meta?: WineCatalogEntry;
};

/**
 * Bounded HLS playback session for a Pegasus-analysed clip window.
 * Issued by the dashboard after a guide card with clip_start/clip_end
 * arrives; the camera tile swaps from live → clip → live.
 */
export type ClipSession = {
  url: string;
  start: string;
  end: string;
  /** epoch ms when this session was issued by the dashboard — used to
   *  decide when to drop back to live mode if the video element never
   *  finishes (network failure, etc.). */
  requestedAt: number;
};

/**
 * Booth camera display mode driven by current store state.
 * - idle           : nothing active, show plain live feed
 * - analyzing      : cycle open, no guide card yet
 * - clip           : Pegasus clip session active, swap to bounded HLS
 * - low_engagement : cycle ended without a meaningful guide card (fallback)
 */
export type BoothViewMode = "idle" | "analyzing" | "clip" | "low_engagement";

/**
 * Final payload on `demo/{env}/booth/staff_notification`.
 * Omitted by the agent when urgency === "low" (still_engaged=false 분기 포함).
 */
export type StaffNotification = {
  alert_id: string;
  captured_at: string;
  location: string;
  summary: string;
  ai_recommendation: string;
  urgency: Urgency;
  actions_offered: ("respond_now" | "snooze" | "ignore")[];
  /** Wine SKU + engagement breadcrumbs threaded through from the
   *  guide_card pipeline. Optional for backward compat; pre-2026-05
   *  Lambdas don't ship these. */
  picked_wine?: WineSku;
  picked_wine_meta?: WineCatalogEntry;
  engagement?: WineEngagement;
};

/**
 * Streaming payload on `demo/{env}/booth/agent_timeline`. Each publish is
 * the full running list of tool calls seen so far; the dashboard replaces
 * (not appends).
 *
 * 5-step flow (spec §3 Cycle Lifecycle):
 *   detect → observe → fetch_clip → analyze → notify
 *
 * low_engagement branch terminates after observe with a single notify event
 * whose result is `{ status: "low_engagement" }`.
 */
export type AgentTimelineTool =
  | "detect"
  | "observe"
  | "fetch_clip"
  | "analyze"
  | "notify";

export type AgentTimelineEvent = {
  tool: AgentTimelineTool;
  at_ms: number;
  result: Record<string, unknown>;
};

export type AgentTimelinePayload = {
  /** 1.2.x 부터 Lambda가 events[0].result.cycle_id 를 자동으로 envelope 에
   *  넣어 준다. dashboard 는 우선 이 값으로 cycle 을 매핑하고, 없을 때만
   *  activeCycleId 로 폴백한다. (옛 버전 호환) */
  cycle_id?: string;
  events: AgentTimelineEvent[];
};

// ── wine.select edge payloads ───────────────────────────────────

/**
 * `demo/wine/booth-bar-{env}/event` — fired at T+0 the moment 2 consecutive
 * frames see ≥30px wine bottle movement. Dashboard uses this to open a cycle.
 */
export type WineDetectEvent = {
  cycle_id: string;
  camera_id: string;
  detected_at: string;
  wine_count: number;
  move_details: Array<{
    prev_center: [number, number];
    curr_center: [number, number];
    distance_px: number;
  }>;
};

/**
 * `demo/wine/booth-bar-{env}/heartbeat` — 1 Hz snapshot for 5 ticks.
 * Dashboard uses cycle_id to match the active cycle (mismatch → drop).
 */
export type WineHeartbeat = {
  cycle_id: string;
  tick: number;
  moved_in_last_1s: boolean;
  total_moves_in_window: number;
};

/**
 * `demo/wine/booth-bar-{env}/cycle_end` — fired when wine.select detects
 * 5s of idle inside the cycle (or simply terminates). Dashboard resets
 * currentCycle if (and only if) cycle_id matches.
 */
export type WineCycleEnd = {
  cycle_id: string;
};

/**
 * `demo/wine/booth-bar-{env}/detection` — published every YOLO inference
 * (capture_fps=2, so ~2 Hz). Carries the full set of wine/bottle bboxes
 * for the current frame so the dashboard can draw an overlay on top of
 * the HLS preview. Coordinates are pixel-space in the source frame
 * (frame_width × frame_height), letterboxed by the dashboard at draw
 * time using the canvas dimensions.
 */
export type WineDetection = {
  label: string;
  confidence: number;
  bbox: [number, number, number, number]; // [x1, y1, x2, y2]
};

export type WineDetectionFrame = {
  camera_id: string;
  captured_at: string;
  frame_width: number;
  frame_height: number;
  detections: WineDetection[];
};

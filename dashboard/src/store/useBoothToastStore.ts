import { create } from "zustand";
import { toast } from "sonner";
import { getHlsClipSession } from "../api/cameras";
import { useViewEnvStore, shouldSurfaceEnv } from "./useViewEnvStore";
import type {
  AgentTimelineEvent,
  ClipSession,
  GuideCardPayload,
  WineCycleEnd,
  WineDetectEvent,
  WineDetectionFrame,
  WineHeartbeat,
} from "../types/booth";

export type CycleEnv = "live" | "recorded";
/**
 * Cycle phases mapped to the actual edge → cloud pipeline (see
 * wine_select.py + booth_wine_agent/handler.py):
 *
 *   detected   T+0   edge YOLO saw 30px bottle motion (booth/event)
 *   observing  T+1..T+9 (1Hz heartbeats) edge tracks engagement;
 *                       Cloud has not been touched yet
 *   uploading  T+10  edge slices ringbuffer + lambda.invoke (clip_b64);
 *                       between cycle_end edge signal and Lambda's first
 *                       agent_timeline event
 *   fetching   Lambda step 3 (`fetch_clip` step published)
 *   analyzing  Lambda step 4 (`analyze` step running, Pegasus VLM)
 *   ready      `guide_card` published — modal available
 *   skipped    cycle dedupe (`detect.result.status=duplicate`) or
 *                fallback path (analyze.error / fetch_clip.error)
 *   dismissed  user opened+closed the modal
 */
type CycleState =
  | "detected"
  | "observing"
  | "uploading"
  | "fetching"
  | "analyzing"
  | "ready"
  | "skipped"
  | "dismissed";

export type BoothToastEntry = {
  cycle_id: string;
  env: CycleEnv;
  state: CycleState;
  openedAt: number;
  cycleEndAt: number | null;
  guide_card: GuideCardPayload | null;
  agent_timeline: AgentTimelineEvent[];
  /** Last seen heartbeat snapshot — surfaced inside the observing toast
   *  description so the user sees motion ticks accumulate live. */
  last_heartbeat: WineHeartbeat | null;
  detection_window: WineDetectionFrame[];
  clip_session: ClipSession | null;
  clip_error: string | null;
  clip_retry_count: number;
  toast_sonner_id: string | null;
  /** True when notify result indicates analysis fell back (Pegasus parse
   *  failure / fetch error / low confidence). Drives the warning copy. */
  fallback: boolean;
};

type RingFrame = WineDetectionFrame & { __env: CycleEnv; __t: number };

type BoothToastState = {
  cycles: Record<string, BoothToastEntry>;
  activeCycleId: string | null;
  modalCycleId: string | null;
  detectionRing: RingFrame[];

  applyEvent: (env: CycleEnv, ev: WineDetectEvent) => void;
  applyHeartbeat: (env: CycleEnv, hb: WineHeartbeat) => void;
  applyCycleEnd: (env: CycleEnv, ce: WineCycleEnd) => void;
  applyGuideCard: (env: CycleEnv, card: GuideCardPayload) => void;
  applyAgentTimelineStep: (
    env: CycleEnv,
    cycle_id: string,
    step: AgentTimelineEvent,
  ) => void;
  pushDetection: (env: CycleEnv, frame: WineDetectionFrame) => void;
  setClipSession: (cycle_id: string, s: ClipSession | null) => void;
  setClipError: (cycle_id: string, msg: string | null) => void;
  retryClip: (cycle_id: string) => void;
  openModal: (cycle_id: string) => void;
  closeModal: () => void;
  gcCycles: () => void;
};

const CYCLE_GC_AGE_MS = 5 * 60_000;
const CYCLE_CAP = 32;
const RING_WINDOW_MS = 30_000;
const CLIP_RETRY_CAP = 2;

const sonnerId = (cycle_id: string) => `booth-cycle-${cycle_id}`;

const blank = (
  cycle_id: string,
  env: CycleEnv,
  openedAt: number,
): BoothToastEntry => ({
  cycle_id,
  env,
  state: "detected",
  openedAt,
  cycleEndAt: null,
  guide_card: null,
  agent_timeline: [],
  last_heartbeat: null,
  detection_window: [],
  clip_session: null,
  clip_error: null,
  clip_retry_count: 0,
  toast_sonner_id: sonnerId(cycle_id),
  fallback: false,
});

function envBadge(env: CycleEnv): string {
  return env === "live" ? "LIVE" : "REC";
}

function describe(entry: BoothToastEntry, extra?: string): string {
  const head = `${envBadge(entry.env)} · cycle ${entry.cycle_id.slice(-6)}`;
  return extra ? `${head} · ${extra}` : head;
}

/** Skip the sonner emit when the active route's viewEnv excludes this env.
 *  The cycle still lives in the store (so /admin can see it later); only the
 *  visible toast is suppressed for cross-env routes. */
function shouldEmit(entry: BoothToastEntry): boolean {
  const viewEnv = useViewEnvStore.getState().viewEnv;
  return shouldSurfaceEnv(entry.env, viewEnv);
}

function safeEmit(fn: () => void) {
  try {
    fn();
  } catch (err) {
    if (import.meta.env.DEV) console.warn("[booth-toast] sonner emit failed", err);
  }
}

/** T+0 — edge fired booth/event. Cloud has not been touched yet. */
function emitDetectedToast(entry: BoothToastEntry) {
  if (!shouldEmit(entry)) return;
  safeEmit(() =>
    toast.info("🍷 와인 움직임 감지 — 10초간 행동 관찰", {
      id: entry.toast_sonner_id ?? sonnerId(entry.cycle_id),
      duration: 4000,
      description: describe(entry),
    }),
  );
}

// loading 토스트는 lambda 가 silently 죽거나 publish 가 누락되어도
// 영원히 살아남지 않게 finite duration 으로 둔다. 정상 흐름은 다음 step
// 토스트가 같은 id 로 덮어써서 timer 가 reset 되므로 문제 없음.
const OBSERVING_DURATION_MS = 12_000; // edge cycle 최대 ~10s
const UPLOADING_DURATION_MS = 30_000;
const FETCHING_DURATION_MS = 30_000;
const ANALYZING_DURATION_MS = 45_000; // Pegasus 평균 7-15s + 안전 마진

/** T+1..T+9 — heartbeats from edge. Live engagement counter. */
function emitObservingToast(entry: BoothToastEntry) {
  if (!shouldEmit(entry)) return;
  const moves = entry.last_heartbeat?.total_moves_in_window ?? 0;
  const tick = entry.last_heartbeat?.tick ?? 0;
  safeEmit(() =>
    toast.loading("👀 엣지에서 행동 추적 중", {
      id: entry.toast_sonner_id ?? sonnerId(entry.cycle_id),
      duration: OBSERVING_DURATION_MS,
      description: describe(entry, `${tick}s · ${moves} moves`),
    }),
  );
}

/** Edge cycle_end + Lambda not yet started — clip is being uploaded. */
function emitUploadingToast(entry: BoothToastEntry) {
  if (!shouldEmit(entry)) return;
  safeEmit(() =>
    toast.loading("📤 10초 클립 업로드 중", {
      id: entry.toast_sonner_id ?? sonnerId(entry.cycle_id),
      duration: UPLOADING_DURATION_MS,
      description: describe(entry),
    }),
  );
}

/** agent_timeline.fetch_clip — Lambda decoded the clip, normalising mp4. */
function emitFetchingToast(entry: BoothToastEntry) {
  if (!shouldEmit(entry)) return;
  const last = entry.agent_timeline[entry.agent_timeline.length - 1];
  const sizeKb =
    typeof last?.result?.size_bytes === "number"
      ? Math.round((last.result.size_bytes as number) / 1024)
      : null;
  safeEmit(() =>
    toast.loading("📼 클립 준비 완료 · Pegasus 호출 중", {
      id: entry.toast_sonner_id ?? sonnerId(entry.cycle_id),
      duration: FETCHING_DURATION_MS,
      description: describe(entry, sizeKb ? `${sizeKb} KB` : undefined),
    }),
  );
}

/** agent_timeline.analyze — Pegasus VLM is generating the analysis JSON. */
function emitAnalyzingToast(entry: BoothToastEntry) {
  if (!shouldEmit(entry)) return;
  safeEmit(() =>
    toast.loading("🤖 Pegasus VLM 분석 중", {
      id: entry.toast_sonner_id ?? sonnerId(entry.cycle_id),
      duration: ANALYZING_DURATION_MS,
      description: describe(entry),
    }),
  );
}

/** guide_card published — analysis card available. Fallback path uses
 *  toast.warning copy so the user knows the result is degraded. */
function emitReadyToast(entry: BoothToastEntry, onOpen: (id: string) => void) {
  if (!shouldEmit(entry)) return;
  const id = entry.toast_sonner_id ?? sonnerId(entry.cycle_id);
  if (entry.fallback) {
    safeEmit(() =>
      toast.warning("⚠️ 분석 신뢰도 낮음 — 결과 보기", {
        id,
        duration: 12000,
        description: describe(entry, "fallback card"),
        action: { label: "보기", onClick: () => onOpen(entry.cycle_id) },
      }),
    );
    return;
  }
  const urgency = entry.guide_card?.urgency;
  const tag =
    urgency === "high" ? "긴급" :
    urgency === "medium" ? "응대 권장" :
    urgency === "low" ? "관망" : undefined;
  safeEmit(() =>
    toast.success("✅ 분석 완료 — 클릭하여 결과 보기", {
      id,
      duration: 10000,
      description: describe(entry, tag),
      action: { label: "보기", onClick: () => onOpen(entry.cycle_id) },
    }),
  );
}

/** Skipped — duplicate cycle, low engagement, or unrecoverable error.
 *  Short-lived toast so the operator sees the system rejected the cycle. */
function emitSkippedToast(entry: BoothToastEntry, reason: string) {
  if (!shouldEmit(entry)) return;
  safeEmit(() =>
    toast.warning("⏭ Cycle 스킵됨", {
      id: entry.toast_sonner_id ?? sonnerId(entry.cycle_id),
      duration: 4000,
      description: describe(entry, reason),
    }),
  );
}

function dismissToast(entry: BoothToastEntry) {
  safeEmit(() =>
    toast.dismiss(entry.toast_sonner_id ?? sonnerId(entry.cycle_id)),
  );
}

async function requestClip(cycle_id: string, env: CycleEnv, card: GuideCardPayload) {
  if (!card.clip_start || !card.clip_end) return;
  const stream = `demo-booth-bar-${env}`;
  try {
    const s = await getHlsClipSession(stream, card.clip_start, card.clip_end);
    useBoothToastStore.getState().setClipSession(cycle_id, {
      url: s.url, start: card.clip_start, end: card.clip_end, requestedAt: Date.now(),
    });
  } catch (err) {
    useBoothToastStore.getState().setClipError(
      cycle_id, err instanceof Error ? err.message : String(err),
    );
  }
}

export const useBoothToastStore = create<BoothToastState>((set, get) => ({
  cycles: {},
  activeCycleId: null,
  modalCycleId: null,
  detectionRing: [],

  applyEvent: (env, ev) =>
    set((s) => {
      const cycle_id = ev.cycle_id;
      if (!cycle_id) return {};
      const now = Date.now();
      const existing = s.cycles[cycle_id];
      const base = existing ?? blank(cycle_id, env, now);

      const cutoff = now - RING_WINDOW_MS;
      const drained = s.detectionRing.filter(
        (f) => f.__env === env && f.__t >= cutoff,
      );
      const next: BoothToastEntry = {
        ...base,
        state: "detected",
        detection_window: drained,
      };

      // Single-toast invariant: edge cooldown (30 s) is shorter than the
      // worst-case Pegasus round-trip (~30-40 s), so multiple cycles can be
      // in-flight on Cloud at once. The actual inference still runs in
      // parallel, but the UX surfaces ONE active toast at a time — superseded
      // in-flight cycles get their toast dismissed and state marked "skipped"
      // (they remain in the store, available via /admin if the user wants
      // to inspect them). `ready` cycles are preserved so the user can still
      // open the modal for the most recent completed analysis.
      const cyclesPatch: Record<string, BoothToastEntry> = {};
      for (const [id, c] of Object.entries(s.cycles)) {
        if (id === cycle_id) continue;
        if (
          c.state === "detected" ||
          c.state === "observing" ||
          c.state === "uploading" ||
          c.state === "fetching" ||
          c.state === "analyzing"
        ) {
          dismissToast(c);
          cyclesPatch[id] = { ...c, state: "skipped" };
        }
      }

      emitDetectedToast(next);
      return {
        cycles: { ...s.cycles, ...cyclesPatch, [cycle_id]: next },
        activeCycleId: cycle_id,
        detectionRing: s.detectionRing.filter((f) => f.__env !== env),
      };
    }),

  applyHeartbeat: (env, hb) =>
    set((s) => {
      const c = s.cycles[hb.cycle_id];
      if (!c || c.env !== env) return {};
      // Once Cloud-side phases (uploading/fetching/analyzing/ready) take
      // over, late-arriving heartbeats from edge must not regress the
      // toast back to "observing".
      if (
        c.state === "ready" ||
        c.state === "dismissed" ||
        c.state === "skipped" ||
        c.state === "uploading" ||
        c.state === "fetching" ||
        c.state === "analyzing"
      ) {
        return {
          cycles: { ...s.cycles, [c.cycle_id]: { ...c, last_heartbeat: hb } },
        };
      }
      const next: BoothToastEntry = {
        ...c, state: "observing", last_heartbeat: hb,
      };
      emitObservingToast(next);
      return { cycles: { ...s.cycles, [c.cycle_id]: next } };
    }),

  applyCycleEnd: (env, ce) =>
    set((s) => {
      const c = s.cycles[ce.cycle_id];
      if (!c || c.env !== env) return {};
      if (
        c.state === "ready" ||
        c.state === "dismissed" ||
        c.state === "skipped" ||
        c.state === "fetching" ||
        c.state === "analyzing"
      ) {
        // Lambda already advanced us past uploading; cycle_end is just a
        // late edge signal. Record cycleEndAt but don't regress copy.
        return {
          cycles: {
            ...s.cycles,
            [c.cycle_id]: { ...c, cycleEndAt: c.cycleEndAt ?? Date.now() },
          },
        };
      }
      const next: BoothToastEntry = {
        ...c, state: "uploading", cycleEndAt: Date.now(),
      };
      emitUploadingToast(next);
      return { cycles: { ...s.cycles, [c.cycle_id]: next } };
    }),

  applyGuideCard: (env, card) =>
    set((s) => {
      const cycle_id = card.display_id;
      const now = Date.now();
      const existing = s.cycles[cycle_id];
      const entry: BoothToastEntry = existing
        ? {
            ...existing,
            state: "ready",
            guide_card: card,
            fallback: existing.fallback || Boolean(card.fallback),
          }
        : {
            ...blank(cycle_id, env, now),
            state: "ready",
            guide_card: card,
            fallback: Boolean(card.fallback),
          };
      emitReadyToast(entry, (id) => useBoothToastStore.getState().openModal(id));
      void requestClip(cycle_id, env, card);
      return { cycles: { ...s.cycles, [cycle_id]: entry } };
    }),

  applyAgentTimelineStep: (env, cycle_id, step) =>
    set((s) => {
      const c = s.cycles[cycle_id];
      if (!c || c.env !== env) return {};
      const timeline = [...c.agent_timeline, step];
      let next: BoothToastEntry = { ...c, agent_timeline: timeline };
      const result = (step.result || {}) as Record<string, unknown>;
      const isError = Boolean(result.error) || result.fallback === true;
      const isDuplicate = result.status === "duplicate";
      const isLowEngagement = result.status === "low_engagement";

      // Drive toast state from the actual Lambda step transitions so the
      // copy never lies about which model is doing what.
      if (
        next.state !== "ready" &&
        next.state !== "dismissed" &&
        next.state !== "skipped"
      ) {
        if (step.tool === "detect" && isDuplicate) {
          next = { ...next, state: "skipped" };
          emitSkippedToast(next, "duplicate");
        } else if (step.tool === "fetch_clip" && !isError) {
          next = { ...next, state: "fetching" };
          emitFetchingToast(next);
        } else if (step.tool === "analyze" && !isError) {
          next = { ...next, state: "analyzing" };
          emitAnalyzingToast(next);
        } else if (step.tool === "fetch_clip" && isError) {
          next = { ...next, state: "analyzing", fallback: true };
          emitAnalyzingToast(next);
        } else if (step.tool === "analyze" && isError) {
          next = { ...next, state: "analyzing", fallback: true };
          emitAnalyzingToast(next);
        } else if (step.tool === "notify" && isLowEngagement) {
          next = { ...next, state: "skipped" };
          emitSkippedToast(next, "low engagement");
        }
      }

      return { cycles: { ...s.cycles, [cycle_id]: next } };
    }),

  pushDetection: (env, frame) =>
    set((s) => {
      const active = s.activeCycleId ? s.cycles[s.activeCycleId] : null;
      if (active && active.env === env && active.state !== "dismissed") {
        return {
          cycles: {
            ...s.cycles,
            [active.cycle_id]: {
              ...active,
              detection_window: [...active.detection_window, frame].slice(-120),
            },
          },
        };
      }
      const cutoff = Date.now() - RING_WINDOW_MS;
      const ring = [
        ...s.detectionRing.filter((f) => f.__t >= cutoff),
        { ...frame, __env: env, __t: Date.now() },
      ];
      return { detectionRing: ring };
    }),

  setClipSession: (cycle_id, session) =>
    set((s) => {
      const c = s.cycles[cycle_id];
      if (!c) return {};
      return {
        cycles: {
          ...s.cycles,
          [cycle_id]: { ...c, clip_session: session, clip_error: null },
        },
      };
    }),

  setClipError: (cycle_id, msg) =>
    set((s) => {
      const c = s.cycles[cycle_id];
      if (!c) return {};
      return {
        cycles: { ...s.cycles, [cycle_id]: { ...c, clip_error: msg } },
      };
    }),

  retryClip: (cycle_id) => {
    const before = get().cycles[cycle_id];
    if (!before || !before.guide_card) return;
    let card: GuideCardPayload | null = null;
    set((s) => {
      const c = s.cycles[cycle_id];
      if (!c || !c.guide_card) return {};
      if (c.clip_retry_count >= CLIP_RETRY_CAP) return {};
      card = c.guide_card;
      return {
        cycles: {
          ...s.cycles,
          [cycle_id]: {
            ...c, clip_retry_count: c.clip_retry_count + 1, clip_error: null,
          },
        },
      };
    });
    if (card) void requestClip(cycle_id, before.env, card);
  },

  openModal: (cycle_id) =>
    set((s) => {
      const c = s.cycles[cycle_id];
      if (!c) return { modalCycleId: cycle_id };
      dismissToast(c);
      return { modalCycleId: cycle_id };
    }),

  closeModal: () =>
    set((s) => {
      const id = s.modalCycleId;
      if (!id) return { modalCycleId: null };
      const c = s.cycles[id];
      if (!c) return { modalCycleId: null };
      const cleared = s.activeCycleId === id ? null : s.activeCycleId;
      return {
        modalCycleId: null,
        activeCycleId: cleared,
        cycles: { ...s.cycles, [id]: { ...c, state: "dismissed" } },
      };
    }),

  gcCycles: () =>
    set((s) => {
      const now = Date.now();
      const fresh: Record<string, BoothToastEntry> = {};
      for (const [id, c] of Object.entries(s.cycles)) {
        if (now - c.openedAt < CYCLE_GC_AGE_MS) fresh[id] = c;
      }
      const ids = Object.keys(fresh).sort(
        (a, b) => fresh[a].openedAt - fresh[b].openedAt,
      );
      while (ids.length > CYCLE_CAP) {
        delete fresh[ids.shift() as string];
      }
      return { cycles: fresh };
    }),
}));

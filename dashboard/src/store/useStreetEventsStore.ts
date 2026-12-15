import { create } from "zustand";
import { applyPending, resolveTs } from "./videoSyncHelpers";

export type FeedKind = "event" | "alert" | "result";

export type FeedItem = {
  id: string;
  ts: number; // epoch ms
  ts_ms: number; // alias for applyPending (= ts)
  kind: FeedKind;
  label: string;
  detail: string;
};

const MAX_APPLIED = 100;
const MAX_PENDING = 500;
const RESULT_DEBOUNCE_MS = 1000;

type Push = {
  kind: FeedKind;
  label: string;
  detail: string;
  ts?: number;
  capturedAt?: string;
};

type State = {
  pending: FeedItem[];
  applied: FeedItem[]; // 최신이 index 0
  lastResultAt: number;
  clock: number | null;
  mode: "synced" | "live";
  push: (p: Push) => void;
  tick: (clockMs: number | null, mode: "synced" | "live") => void;
  reset: () => void;
};

let seq = 0;
function nextId(ts: number): string {
  seq = (seq + 1) % 1_000_000;
  return `${ts}-${seq}`;
}

let pendingOverflowWarned = false;

function insertAppliedSorted(applied: FeedItem[], item: FeedItem): FeedItem[] {
  // applied: 최신 index 0. ts 내림차순 유지.
  const out = [...applied];
  let i = 0;
  while (i < out.length && out[i].ts > item.ts) i++;
  out.splice(i, 0, item);
  return out.slice(0, MAX_APPLIED);
}

export const useStreetEventsStore = create<State>((set, get) => ({
  pending: [],
  applied: [],
  lastResultAt: 0,
  clock: null,
  mode: "live",

  push: (p) => {
    const nowMs = Date.now();
    // capturedAt(ISO8601) 이 있으면 resolveTs 로 skew-guard 해석.
    // 없으면 p.ts 를 그대로 신뢰(테스트에서 wall-clock 과 video-clock 이 크게 벌어진
    // 케이스를 시뮬레이트할 수 있도록) — fallback 은 nowMs.
    const ts = p.capturedAt
      ? resolveTs(p.capturedAt, p.ts, nowMs)
      : (typeof p.ts === "number" ? p.ts : nowMs);
    if (p.kind === "result") {
      if (ts - get().lastResultAt < RESULT_DEBOUNCE_MS) return;
      set({ lastResultAt: ts });
    }
    const detail = (p.detail ?? "").slice(0, 80);
    const label = (p.label ?? "").slice(0, 32);
    const item: FeedItem = {
      id: nextId(ts),
      ts,
      ts_ms: ts,
      kind: p.kind,
      label,
      detail,
    };
    const { mode, clock } = get();
    if (mode === "live" || clock === null) {
      set((s) => ({ applied: insertAppliedSorted(s.applied, item) }));
      return;
    }
    if (ts <= clock) {
      set((s) => ({ applied: insertAppliedSorted(s.applied, item) }));
      return;
    }
    // pending
    set((s) => {
      let nextPending = [...s.pending, item];
      if (nextPending.length > MAX_PENDING) {
        if (!pendingOverflowWarned) {
          console.warn("[useStreetEventsStore] pending cap 500 reached — dropping oldest");
          pendingOverflowWarned = true;
        }
        nextPending = nextPending.slice(nextPending.length - MAX_PENDING);
      }
      return { pending: nextPending };
    });
  },

  tick: (clockMs, mode) => {
    const { pending } = get();
    const { nextPending, drained } = applyPending(pending, clockMs, mode);
    if (drained.length === 0) {
      set({ pending: nextPending, clock: clockMs, mode });
      return;
    }
    set((s) => {
      let applied = s.applied;
      for (const item of drained) applied = insertAppliedSorted(applied, item);
      return { pending: nextPending, applied, clock: clockMs, mode };
    });
  },

  reset: () => set({
    pending: [],
    applied: [],
    lastResultAt: 0,
    clock: null,
    mode: "live",
  }),
}));
